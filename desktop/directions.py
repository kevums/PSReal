"""Explicit player directions that preserve the resident's job and the party's contract."""
import json
import math
import re
import time

import actions
import journeys

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_guide(c TEXT,id TEXT,leader TEXT,site TEXT,token TEXT,seen REAL,
 trail TEXT,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_aside(c TEXT,id TEXT,requested REAL,cell TEXT,origin TEXT,
 target TEXT,attempt INTEGER,sent REAL,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_pace(c TEXT,leader TEXT,running INTEGER,offers TEXT,seen REAL,
 PRIMARY KEY(c,leader));
CREATE TABLE IF NOT EXISTS fa_passenger(c TEXT,id TEXT,leader TEXT,token TEXT,step INTEGER,
 ticket TEXT,expires REAL,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_mission(c TEXT,id TEXT,serial INTEGER,kind TEXT,seen REAL,
 state TEXT,active INTEGER,PRIMARY KEY(c,id));
"""

ASIDE = re.compile(r"\b(?:(?:move|step|stand|scoot|get|shift|slide|go|back) (?:over|aside|to (?:one|the) side|out (?:of )?(?:my |the )?way|out of (?:the |this )?(?:doorway|door|passage))|"
                   r"out of my way|let (?:me|us) (?:pass|through|by|past)|make (?:some )?(?:room|way)|clear the (?:way|doorway|path)|"
                   r"you(?:'re| are) (?:in (?:my|the) way|blocking (?:me|(?:my|the) (?:path|way|door|doorway))))\b")
LEAD = re.compile(r"\b(?:follow (?:me|my lead|my steps)|let me (?:lead|guide|show you)|i(?:'ll| will| can) (?:lead|guide you|show you the way)|"
                  r"you(?:'re| are| look| seem| seem to be| got) (?:a bit |still )?(?:stuck|trapped|blocked)|are you stuck|come (?:this way|with me))\b")
RESUME = re.compile(r"\b(?:you (?:can |should )?(?:take the lead|lead(?: the way)?(?: again)?)|resume (?:the |your )?(?:route|journey|trip)|"
                    r"stop following(?: me)?|go back to (?:leading|your route)|lead the way)\b")
FASTER = re.compile(r"\b(?:(?:move|go|travel|walk|run) (?:a (?:little|bit) )?(?:faster|quicker)|pick up the pace|speed up|hurry(?: up)?|"
                    r"(?:let's|let us|we (?:can|should)|(?:can|could|shall|would|will) (?:we|you)|please|start) (?:just )?(?:run(?:ning)?|jog(?:ging)?|sprint(?:ing)?))\b(?! (?:a|an|the) (?:store|shop|inn|business|errand))")
SLOWER = re.compile(r"\b(?:slow down|stop running|walk (?:again|instead|please)|(?:can we|let's|please) (?:just )?walk|back to walking|go on foot|cancel the ride)\b")
TRANSIT = re.compile(r"\b(?:take|use|ride|catch|board|go by|travel by|how about|what about|^by) (?:a |the )?(?P<service>silt strider|strider|boat|ship|ferry)\b")


def intent(db, identity, text):
    words = ' '.join(text.casefold().replace('’', "'").split())
    if actions.NEGATED.search(words) or actions.INDIRECT.search(words):
        return
    aside = ASIDE.search(words) or re.fullmatch(r"(?:(?:please|can you|could you|would you|i need you to) )+move(?: please)?[?!.]*", words)
    resume = RESUME.search(words) or re.fullmatch(r"(?:please )?take the lead(?: again)?[.?!]*",words)
    faster = FASTER.search(words) or re.fullmatch(r"(?:run|jog|sprint|faster|move faster)(?: please)?[.?!]*",words)
    slower = SLOWER.search(words) or re.fullmatch(r"walk[.?!]*",words)
    ride = TRANSIT.search(words)
    if not (aside or resume or faster or slower or ride or LEAD.search(words)):
        return
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_guide'").fetchone():
        return
    if not db.execute("SELECT 1 FROM fa_options WHERE k='enabled' AND v=1").fetchone():
        return
    if aside:
        return 'aside'
    # Do not take over a hire, guard order, or ordinary conversation.
    joined=party(db,identity)
    mission=active_mission(db,identity)
    if joined or mission:
        if mission and mission[0]=='follow' and re.search(r"\bstop following",words):
            return  # Keep an existing hire's dismissal order.
        if ride:
            if re.search(r"\bstrider\b",words) and re.search(r"\b(?:boat|ferry|ship)\b",words):
                return 'either'
            return 'strider' if 'strider' in ride['service'] else 'boat'
        if faster:return 'run'
        if slower:return 'walk'
        return 'resume' if resume else 'guide'


def active_mission(db,identity):
    now=time.time()
    return db.execute("SELECT kind,state FROM fa_mission WHERE c=? AND id=? AND active=1 AND seen BETWEEN ? AND ?",
                      (*identity,now-45,now+2)).fetchone()


def party(db, identity):
    c, actor = identity
    return db.execute('''SELECT leader,partner,site,leg,route FROM fa_trip
        WHERE c=? AND (leader=? OR partner=?) AND joined=1 AND earned=0''',(c,actor,actor)).fetchone()


def cancel(db, c, leader):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_guide'").fetchone():
        db.execute("DELETE FROM fa_guide WHERE c=? AND leader=?", (c,leader))
        db.execute("DELETE FROM fa_pace WHERE c=? AND leader=?", (c,leader))
        cancel_passage(db,c,leader)


def cancel_passage(db,c,leader):
    for aid, in db.execute("SELECT id FROM fa_passenger WHERE c=? AND leader=?",(c,leader)):
        journeys.clear(db,c,aid)
    db.execute("DELETE FROM fa_passenger WHERE c=? AND leader=?",(c,leader))


def shortcuts(cat,pos,goal):
    """Single actual ticket from a nearby stop. Count both walks and boarding.
    Check terrain from the far landing asynchronously, including island routes.
    """
    direct=math.dist(pos,goal)
    if direct<2200:return {}
    choices=[]
    for (kind,dest),stops in cat.carriers.items():
        if kind not in ('boat','strider') or not dest.startswith('#'):continue
        for source,operator,landing,master,_ in stops:
            if not source.startswith('#') or source==dest:continue
            approach=math.dist(pos,operator)
            cost=approach+math.dist(landing,goal)+800
            if approach>5500 or cost>direct*.85:continue
            label=journeys.destination_name(cat,dest)
            if label:
                choices.append(dict(kind=kind,cost=cost,dest=dest,landing=landing,master=master,
                                    name=cat.people.get(master.casefold(),{}).get('name'),label=label))
    offers={}
    for ticket in sorted(choices,key=lambda t:t['cost']):
        kind=ticket['kind']
        if kind in offers:continue
        if cat.roads.tiles:
            path=cat.roads.request(ticket['landing'],goal)
            if path is None:continue
            if path is journeys.PENDING:
                offers[kind]={'pending':True}
                continue
            total=sum(math.dist(a,b) for a,b in zip([ticket['landing'],*path],[*path,goal]))
            if total+ticket['cost']-math.dist(ticket['landing'],goal)>=direct:continue
        offers[kind]=ticket
    return offers


def prepare(db,c,cat,witnesses,now):
    for aid, in db.execute("SELECT id FROM fa_passenger WHERE c=? AND expires<?",(c,now)):
        journeys.clear(db,c,aid)
    db.execute("DELETE FROM fa_passenger WHERE c=? AND expires<?",(c,now))
    trip=db.execute("SELECT leader,partner,leg,route FROM fa_trip WHERE c=? AND joined=1 AND earned=0",(c,)).fetchone()
    if not trip:return False
    leader,partner,leg,route=trip
    legs=json.loads(route)
    if leg>=len(legs)-1:return False
    raw=witnesses.get(leader) or witnesses.get(partner)
    if raw and raw['cell'].startswith('#') and leg>0 and all(cell.startswith('#') for cell,_ in legs[leg:-1]):
        offers=shortcuts(cat,raw['pos'],legs[-2][1])
        db.execute("""INSERT INTO fa_pace VALUES(?,?,0,?,?) ON CONFLICT(c,leader)
                      DO UPDATE SET offers=excluded.offers,seen=excluded.seen""",(c,leader,json.dumps(offers),now))
    return bool(db.execute("SELECT 1 FROM fa_pace WHERE c=? AND leader=? AND running=1",(c,leader)).fetchone())


def active_ticket(db,c,leader,now=None):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_passenger'").fetchone():
        row=db.execute("SELECT ticket FROM fa_passenger WHERE c=? AND leader=? AND expires>=?",
                       (c,leader,time.time() if now is None else now)).fetchone()
        if row:return json.loads(row[0])


def select_service(options,kind):
    wanted=[t for k,t in options.items() if k==kind or kind=='either']
    if not wanted:
        return "I don't know a nearby service that shortens this walk. Ask me to run if you're in a hurry."
    ticket=min(wanted,key=lambda t:t.get('cost',math.inf))
    if ticket.get('pending'):
        return "I'm checking the road from the landing. Ask me again in a moment."
    return ticket


def boarding_reply(ticket):
    service='silt strider' if ticket['kind']=='strider' else 'boat'
    master=ticket.get('name') or ('the caravaner' if ticket['kind']=='strider' else 'the shipmaster')
    return f"Let's take the {service} to {ticket['label']}. Once I board, book your own passage with {master}. Meet me at the landing."


def travel(db,c,leader,actors,kind,now):
    row=db.execute("SELECT offers,seen FROM fa_pace WHERE c=? AND leader=?",(c,leader)).fetchone()
    options=json.loads(row[0]) if row and -2<=now-row[1]<45 else {}
    ticket=select_service(options,kind)
    if isinstance(ticket,str):return ticket
    if active_ticket(db,c,leader,now):
        return "We're already taking a ride. Say 'go on foot' to cancel."
    db.execute("DELETE FROM fa_guide WHERE c=? AND leader=?",(c,leader))
    for aid,token,job in actors:
        if job!='trail':continue
        journeys.clear(db,c,aid)
        db.execute("""INSERT OR REPLACE INTO fa_passenger SELECT c,id,?,token,step,?,? FROM fa_actor
                      WHERE c=? AND id=?""",(leader,json.dumps(ticket),now+300,c,aid))
    return boarding_reply(ticket)


def passage(world,db,c,p,raw,minute,now,crowd):
    row=db.execute("SELECT ticket,token,step,expires FROM fa_passenger WHERE c=? AND id=?",(c,p['id'])).fetchone()
    if not row:return
    ticket=json.loads(row[0])
    if p['token']==row[1] and p['step']==row[2] and row[3]>=now and p['activity']=='trail':
        passenger=dict(p,activity=ticket['kind'],location=ticket['dest'],pos=json.dumps(ticket['landing']))
        order=journeys.command(world,db,c,passenger,raw,minute,now,crowd,ticket=ticket)
        if order:
            if order[2]=='ride' and not ticket.get('issued'):
                ticket['issued']=True
                db.execute("UPDATE fa_passenger SET ticket=? WHERE c=? AND id=?",(json.dumps(ticket),c,p['id']))
            return order,ticket
        # Match the existing resident fare, once, only after a confirmed
        # crossing. The player's ticket and promised share stay separate.
        if ticket.get('issued') and raw['cell']==ticket['dest'] and journeys.close(raw['pos'],ticket['landing'],2400,700):
            db.execute("UPDATE fa_actor SET purse=max(0,purse-4) WHERE c=? AND id=?",(c,p['id']))
    db.execute("DELETE FROM fa_passenger WHERE c=? AND id=?",(c,p['id']))
    journeys.clear(db,c,p['id'])


def respond(db, identity, kind):
    c, actor = identity
    now = time.time()
    session = db.execute("SELECT context FROM fa_session WHERE c=?", (c,)).fetchone()
    if not session or not json.loads(session[0]).get('journeys'):
        return "I can't move just now."
    if kind == 'aside':
        if not json.loads(session[0]).get('step_aside'):
            return "I can't step aside just now."
        # Wait for a fresh game report after the dialogue closes. Never use
        # a remote destination or move a different instance of the NPC.
        db.execute("INSERT OR REPLACE INTO fa_aside VALUES(?,?,?,'','[]','[]',0,0)", (c,actor,now))
        return "Of course. Let me step aside."
    mission=active_mission(db,identity)
    if mission:
        import missions
        return missions.respond(db,identity,mission,kind,now)
    trip = party(db, identity)
    if not trip:
        return "We're no longer traveling together."
    leader, partner, site, leg, route = trip
    if kind == 'resume':
        db.execute("DELETE FROM fa_guide WHERE c=? AND leader=?", (c,leader))
        cancel_passage(db,c,leader)
        return f"I'll take the lead again. We're heading for {site}."
    if leg >= len(json.loads(route))-1:
        return f"We've reached {site}. Let's finish the search."
    if kind in ('run','walk'):
        if not json.loads(session[0]).get('expedition_pace'):
            return "I can't change pace just now."
        if kind=='walk':
            cancel_passage(db,c,leader)
        db.execute("""INSERT INTO fa_pace VALUES(?,?,?,'{}',0) ON CONFLICT(c,leader)
                      DO UPDATE SET running=excluded.running""",(c,leader,int(kind=='run')))
        return "Let's run. Say 'slow down' when you need a break." if kind=='run' else "All right. We'll walk."
    if leg == 0:
        return "Let's meet at the departure point first. Ask again once we set out."
    actors = db.execute("""SELECT id,token,activity FROM fa_actor WHERE c=? AND id IN (?,?)
        AND guard=0 AND due!=2147483647""",(c,leader,partner)).fetchall()
    if not any(a==actor and job=='trail' for a,token,job in actors):
        return "We'll finish our stop here before moving on."
    if kind in ('boat','strider','either'):
        return travel(db,c,leader,actors,kind,now)
    cancel_passage(db,c,leader)
    for a, token, job in actors:
        if job == 'trail':
            journeys.clear(db,c,a)
            db.execute("INSERT OR REPLACE INTO fa_guide VALUES(?,?,?,?,?,?,'[]')",(c,a,leader,site,token,now))
    return f"Show me the way to {site}. I'll follow you. Say 'you take the lead' when you're ready."


def guided(db,c,p,raw,crowd,now):
    """Follow observed footsteps, in order. No crossing a gap after fast travel."""
    aid = p['id']
    row = db.execute("SELECT * FROM fa_guide WHERE c=? AND id=?", (c,aid)).fetchone()
    if not row:
        return
    trail = json.loads(row['trail'])
    player = crowd['player']
    pos, cell = raw['pos'],raw['cell']
    trip = party(db,(c,aid))
    def finish():
        db.execute("DELETE FROM fa_guide WHERE c=? AND id=?", (c,aid))
    if (not trip or trip[0]!=row['leader'] or trip[2]!=row['site'] or p['token']!=row['token']
            or p['activity']!='trail' or not cell.startswith('#') or player is None
            or not -1 <= now-row['seen'] <= (45 if trail else 180)):
        finish()
        return
    route = json.loads(trip[4])
    if (trip[3]<=0 or trip[3]>=len(route)-1 or
            (cell==route[-2][0] and journeys.close(pos,route[-2][1],270,145))):
        finish()
        return
    target=footstep(trail,pos,player,route[-2][1])
    if target is None:
        finish()
        return
    db.execute("UPDATE fa_guide SET seen=?,trail=? WHERE c=? AND id=?", (now,json.dumps(trail),c,aid))
    if target is False:
        return cell,pos,'wait',''
    return journeys.exterior(target),target,'walk',''


def footstep(trail,pos,player,goal):
    previous = trail[-1] if trail else pos
    if math.dist(previous,player)>1000 or len(trail)>64:
        return
    if not trail or math.dist(previous,player)>=105:
        trail.append(player)
    while len(trail)>1 and journeys.close(pos,trail[0],115,105):
        trail.pop(0)
    # Hold back from the player, except for the last few steps into camp.
    if len(trail)==1 and journeys.close(pos,player,185,120):
        if not goal or not journeys.close(player,goal,245,150):
            return False
    return trail[0]


def aside(db,c,aid,raw,crowd,now):
    """Try both sides of the player's line of travel, then a diagonal.
    The console also checks proximity, duty, actor state and collision.
    """
    row = db.execute("SELECT * FROM fa_aside WHERE c=? AND id=?", (c,aid)).fetchone()
    if not row:
        return
    def end():
        db.execute("DELETE FROM fa_aside WHERE c=? AND id=?", (c,aid))
    pos, cell, player = raw['pos'],raw['cell'],crowd['player']
    if (player is None or not journeys.close(pos,player,550,150)
            or (row['cell'] and row['cell']!=cell) or raw.get('boarding')
            or raw.get('motion') in ('seated','hunting')):
        end()
        return
    if raw.get('speaking'):
        return 'hold'
    origin = json.loads(row['origin']) or pos
    target = json.loads(row['target'])
    if row['attempt']==-1:
        if now-row['sent']<12:return 'hold'
        end()
        return
    if math.dist(origin,pos)>100 or (target and journeys.close(pos,target,65,90)):
        # Give the player time to pass before the schedule can send the
        # resident back to the exact spot they just left.
        db.execute("UPDATE fa_aside SET attempt=-1,sent=? WHERE c=? AND id=?",(now,c,aid))
        return 'hold'
    if target and now-row['sent']<5:
        return target
    dx,dy = origin[0]-player[0],origin[1]-player[1]
    length = math.hypot(dx,dy)
    if length<1:
        dx,dy,length = 0,1,1
    blocked = list(journeys.neighbors(crowd,cell,pos,aid).values())+crowd['reserved']
    sign = 1 if journeys.slot(aid)%2 else -1
    for i,(side,ahead) in enumerate(((sign,0),(-sign,0),(sign,.65),(-sign,.65))):
        if i<row['attempt']:
            continue
        q = [origin[0]+(dx*ahead-dy*side)*170/length,origin[1]+(dy*ahead+dx*side)*170/length,pos[2]]
        if cell.startswith('#') and journeys.exterior(q)!=cell:
            continue
        if any(journeys.close(q,v,95,135) or journeys.obstructs(pos,q,v) for v in blocked):
            continue
        db.execute("UPDATE fa_aside SET origin=?,cell=?,target=?,attempt=?,sent=? WHERE c=? AND id=?",
                   (json.dumps(origin),cell,json.dumps(q),i+1,now,c,aid))
        return q
    end()

