"""Persistent traveling parties. Positions are TES3 door arrivals and exterior waypoints."""
from collections import deque
import json
import math
import re
import secrets
import local_life
import directions
import journeys
from roads import PENDING


SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_trip(c TEXT,leader TEXT,partner TEXT,site TEXT,meeting TEXT,route TEXT,
 leg INTEGER,due INTEGER,joined INTEGER,wage INTEGER,earned INTEGER,PRIMARY KEY(c,leader));
CREATE INDEX IF NOT EXISTS fa_partner ON fa_trip(c,partner);
CREATE UNIQUE INDEX IF NOT EXISTS fa_player_party ON fa_trip(c) WHERE joined=1;
CREATE TABLE IF NOT EXISTS fa_pay(c TEXT PRIMARY KEY,series TEXT,total INTEGER);
CREATE TABLE IF NOT EXISTS fa_meeting(c TEXT,a TEXT,b TEXT,place TEXT,PRIMARY KEY(c,a,b));
CREATE TABLE IF NOT EXISTS fa_trail_sighting(c TEXT,id TEXT,cell TEXT,misses INTEGER,PRIMARY KEY(c,id));
"""


def active(db,c,actor):
    return db.execute('SELECT * FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',
                      (c,actor,actor)).fetchone()


def stop(db,c,actor):
    trip=db.execute("SELECT leader FROM fa_trip WHERE c=? AND (leader=? OR partner=?)",(c,actor,actor)).fetchone()
    if trip:directions.cancel(db,c,trip[0])
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_halt'").fetchone():
        db.execute('''UPDATE fa_pack SET site='',retrieving=0 WHERE c=? AND EXISTS
            (SELECT 1 FROM fa_trip t WHERE t.c=fa_pack.c AND t.site=fa_pack.site AND fa_pack.actor IN (t.leader,t.partner) AND ? IN (t.leader,t.partner))''',(c,actor))
        db.execute('DELETE FROM fa_departure WHERE c=? AND actor IN (SELECT leader FROM fa_trip WHERE c=? AND (leader=? OR partner=?))',(c,c,actor,actor))
        db.execute('DELETE FROM fa_outreach WHERE c=? AND leader IN (SELECT leader FROM fa_trip WHERE c=? AND (leader=? OR partner=?))',(c,c,actor,actor))
        db.execute('DELETE FROM fa_halt WHERE c=? AND actor IN (SELECT leader FROM fa_trip WHERE c=? AND (leader=? OR partner=?))',(c,c,actor,actor))
    db.execute('DELETE FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',(c,actor,actor))


def bond(affinity,visits):
    if visits>=3 and affinity>=16:return 'love'
    if visits>=3 and affinity<=-12:return 'hate'
    if affinity>=5:return 'friendship'
    if affinity<=-4:return 'dislike'
    return 'acquaintance'


def wealth(coins):
    if coins<15:return 'poor'
    if coins>=200:return 'rich'
    return 'getting by' if coins<65 else 'comfortable'


def terrain(catalog):
    nodes=dict(catalog.trails)
    for outside,point,_,_ in catalog.doors.values():
        nodes.setdefault(outside,point)
    return nodes


def route(world,p,rng,leads=()):
    catalog=world.catalog
    start=p['location']
    exit_door=catalog.doors.get(start.casefold())
    if not start.startswith('#') and not exit_door:return []
    outside=start if start.startswith('#') else exit_door[0]
    parents={outside:None}
    queue=deque([(outside,0)])
    while queue:
        here,distance=queue.popleft()
        if distance>=5:continue
        x,y=map(int,here[1:].split(','))
        for a,b in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            cell=f'#{a},{b}'
            if cell in world.roads and cell not in parents:
                parents[cell]=here
                queue.append((cell,distance+1))
    sites=[d for d in world.sites if d[0] in parents and d[2].casefold()!=start.casefold()]
    if not sites:return []
    mines=[d for d in sites if 'egg mine' in d[2].casefold()]
    revisits={s[2]:s for s in sites}
    lead=next((lead for lead in leads if lead['site'] in revisits),None)
    if lead and rng.random()<min(.8,.45+lead['value']/100):
        end,entry,site,inside=revisits[lead['site']]
    else:
        end,entry,site,inside=rng.choice(mines if mines and rng.random()<0.55 else sites)
    cells=[]
    while end!=outside:
        cells.append(end)
        end=parents[end]
    legs=[]
    if exit_door and not start.startswith('#'):legs.append((outside,exit_door[1]))
    for cell in reversed(cells):legs.append((cell,world.roads[cell]))
    dest=next(d[0] for d in sites if d[2]==site)
    exit_cell,approach=catalog.exits.get(site.casefold(),(None,None))
    if exit_cell==dest:
        # Camp on the approach to the cave, beyond the return spawn and clear of the door mesh.
        dx,dy=approach[0]-entry[0],approach[1]-entry[1]
        length=math.hypot(dx,dy)
        if 1<length<1300:
            ground=(approach[0]+dx*90/length,approach[1]+dy*90/length,approach[2])
            entry=ground if f'#{math.floor(ground[0]/8192)},{math.floor(ground[1]/8192)}'==dest else approach
    legs.extend(((dest,entry),(site,inside)))
    return legs


def place_party(db,c,members,legs,leg,due,story,*,same_step=False):
    cell,pos=legs[leg]
    activity='search' if leg==len(legs)-1 else 'trail'
    for i,actor in enumerate(members):
        if not actor:continue
        point=[pos[0]+i*48,pos[1],pos[2]]
        db.execute('UPDATE fa_actor SET location=?,pos=?,activity=?,story=?,due=?,step=step+? WHERE c=? AND id=?',
                   (cell,json.dumps(point),activity,story,due,0 if same_step else 1,c,actor))


def recover_approach(db,c,witnesses,minute):
    """An older offline simulation could make camp while the real party
    was still climbing. Reconcile from a fresh exterior fix, never a guess.
    Keep the existing camp, supplies and payment nonce.
    """
    trip=db.execute("SELECT * FROM fa_trip WHERE c=? AND joined=1 AND earned=0 AND leg>0",(c,)).fetchone()
    if not trip:return
    legs=json.loads(trip['route'])
    leg=len(legs)-2
    if leg<1 or trip['leg']<leg or legs[-1][0]!=trip['site']:return
    members=trip['leader'],trip['partner']
    cell,point=legs[leg]
    seen=[witnesses[a] for a in members if a and a in witnesses]
    if not cell.startswith('#') or not seen or any(a['cell'].casefold()==trip['site'].casefold() for a in seen):return
    if not any(a['cell']==cell and (math.dist(a['pos'][:2],point[:2])>270 or abs(a['pos'][2]-point[2])>155) for a in seen):return
    if db.execute("SELECT 1 FROM fa_pack WHERE c=? AND actor IN (?,?) AND retrieving=1",(c,*members)).fetchone():return
    expected='rest' if trip['leg']==leg else 'search'
    if not db.execute("SELECT 1 FROM fa_actor WHERE c=? AND id=? AND activity=? AND guard=0 AND due!=2147483647",
                      (c,members[0],expected)).fetchone():return
    due=max(minute+1,trip['due']) if expected=='rest' else minute+1
    db.execute("UPDATE fa_trip SET leg=?,due=? WHERE c=? AND leader=?",(leg,due,c,members[0]))
    place_party(db,c,members,legs,leg,due,trip['meeting']+' Approaching '+trip['site']+'.')
    for aid in members:
        if aid:journeys.clear(db,c,aid)


def guide_party(db,c,catalog,witnesses):
    """Use walking directions to the approach for a party the player joined.

    The coarse simulation uses a representative point for each exterior cell.
    That point may even be a different tomb. Keep departure, camp and entry
    intact, replacing only intermediate outdoor targets after a road is found.
    """
    trip=db.execute('SELECT * FROM fa_trip WHERE c=? AND joined=1 AND leg>0 AND earned=0',(c,)).fetchone()
    if not trip:
        return
    actor=witnesses.get(trip['leader']) or witnesses.get(trip['partner'])
    if not actor:return
    legs=json.loads(trip['route'])
    leg=trip['leg']
    if (leg>=len(legs)-2 or not actor['cell'].startswith('#') or
            legs[-1][0]!=trip['site'] or not all(cell.startswith('#') for cell,_ in legs[leg:-1])):
        return
    if not db.execute("SELECT 1 FROM fa_actor WHERE c=? AND id=? AND activity='trail' AND location=?",
                      (c,trip['leader'],legs[leg][0])).fetchone():
        return
    # Give the background search a fixed starting point across reports while
    # the party is moving. The live walking commands then use the actual fix.
    departure,origin=legs[leg-1]
    if not departure.startswith('#'):
        return
    # A ferry may be the only connection. Keep the original steps until
    # someone actually reaches the far landing, then drop obsolete outdoor
    # waypoints without invalidating the second passenger's boarding nonce.
    ticket=directions.active_ticket(db,c,trip['leader'])
    if ticket:
        if not any(a and a['cell']==ticket['dest'] and math.dist(a['pos'],ticket['landing'])<2300
                   for a in (witnesses.get(trip['leader']),witnesses.get(trip['partner']))):
            return
    elif actor['cell']!=legs[-2][0] or math.dist(actor['pos'],legs[-2][1])>270:
        road=catalog.roads.request(origin,legs[-2][1],watched=True)
        if road is PENDING or road is None:
            return
    route=legs[:leg]+legs[-2:]
    db.execute('UPDATE fa_trip SET route=? WHERE c=? AND leader=?',
               (json.dumps(route),c,trip['leader']))
    place_party(db,c,(trip['leader'],trip['partner']),route,leg,trip['due'],
                trip['meeting']+' Looking for treasure in '+trip['site']+'.',same_step=bool(ticket))


def contact(db,c,actor,cell,point,place,minute):
    db.execute("INSERT OR REPLACE INTO fa_contact VALUES(?,?,?,?,?,?)",(c,actor,cell,json.dumps(point),place,minute))
    db.execute('DELETE FROM fa_contact WHERE rowid IN (SELECT rowid FROM fa_contact WHERE c=? ORDER BY minute DESC,rowid DESC LIMIT -1 OFFSET 96)',(c,))

def nearby(world,origin,destination):
    if origin.casefold()==destination.casefold():return True
    a,b=[world.catalog.places.get(k.casefold(),{}) for k in (origin,destination)]
    return bool(a.get('region') and not a['region'].startswith('#') and a['region']==b.get('region'))

def begin(world,db,c,p,peer,minute,rng):
    if not world.sites:return False
    actor=p['id']
    if peer and (peer['guard'] or active(db,c,peer['id'])):peer=None
    members=(actor,peer['id'] if peer else '')
    kept=db.execute('SELECT max(kept) FROM fa_kept WHERE c=? AND actor IN (?,?)',(c,*members)).fetchone()[0] or 0
    lead_rows=db.execute('SELECT * FROM fa_lead WHERE c=? AND actor IN (?,?) ORDER BY value DESC,minute DESC',(c,*members)).fetchall() if kept else []
    old=db.execute('SELECT v.* FROM fa_contact v JOIN fa_kept k ON k.c=v.c AND k.actor=v.actor WHERE v.c=? AND v.actor IN (?,?) AND v.minute BETWEEN ? AND ? ORDER BY v.minute DESC LIMIT 1',
                   (c,*members,minute-4320,minute)).fetchone() if kept else None
    depart=dict(p)
    place=world.catalog.places.get(p['location'].casefold(),{}).get('name',p['location'])
    if place.startswith('#'):place='the countryside'
    meeting_place=place
    if old and nearby(world,p['location'],old['cell']):
        depart.update(location=old['cell'],pos=old['point']);meeting_place=old['place']
    else:
        old=None
        # Travelers can agree to meet at an actual local shipmaster or caravan stop.
        stops=world.catalog.stops.get(world.catalog.places.get(p['location'].casefold(),{}).get('region',''),())
        if stops and rng.randrange(3)==0:
            cell,point,label=rng.choice(stops)
            depart.update(location=cell,pos=json.dumps(point));meeting_place=label
    legs=route(world,depart,rng,lead_rows)
    if not legs:return False
    meeting='I set out alone from '+place+'.'
    if peer:
        a,b=sorted((actor,peer['id']))
        db.execute('INSERT OR IGNORE INTO fa_meeting VALUES(?,?,?,?)',(c,a,b,place))
        met=db.execute('SELECT place FROM fa_meeting WHERE c=? AND a=? AND b=?',(c,a,b)).fetchone()[0]
        if met.startswith('#'):met='the countryside'
        meeting=f'{p["name"]} and {peer["name"]} first met in {met}.' 
        roots=db.execute('SELECT name,origin FROM fa_actor WHERE c=? AND id IN (?,?) ORDER BY id',(c,a,b)).fetchall()
        for name,origin in roots:
            home=world.catalog.places.get(origin.casefold(),{})
            region=home.get('region','')
            if region and not region.startswith('#') and region not in met.casefold():
                meeting+=f' {name} was visiting from {region.title()}.'
                break
    site=legs[-1][0]
    legs.insert(0,(depart['location'],json.loads(depart['pos'])))
    due=minute+(55 if depart['location']!=p['location'] else 30)
    db.execute('INSERT OR REPLACE INTO fa_departure VALUES(?,?,?,?)',(c,actor,meeting_place,due))
    if old:
        known=next((l['found'] for l in lead_rows if l['site']==site),'')
        db.execute('INSERT OR REPLACE INTO fa_outreach VALUES(?,?,?,?,?)',(c,actor,old['actor'],meeting_place,known))
    for person in filter(None,members):
        local_life.note(db,c,'hunt',person,minute,minute,person,'',f"The party arranged to leave {meeting_place} for {site} in {due-minute} game minutes.")
    wage=rng.randint(12,45)+min(15,kept*5)
    db.execute('INSERT INTO fa_trip VALUES(?,?,?,?,?,?,0,?,0,?,0)',
               (c,*members,site,meeting,json.dumps(legs),due,wage))
    story=meeting+' Hunting for treasure in '+site+'.'
    if old:story='Looking for our previous traveling companion at '+meeting_place+' to offer a new expedition to '+site+'.'
    place_party(db,c,members,legs,0,due,story)
    return True


def advance(db,c,trip,minute,rng,shelter,observed_at=None,observed_cell=None):
    members=(trip['leader'],trip['partner'])
    traveler=db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id IN (?,?) AND (guard=1 OR due=2147483647)',
                        (c,*members)).fetchone()
    if traveler or shelter:
        stop(db,c,trip['leader'])
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id IN (?,?) AND due!=2147483647',(minute,c,*members))
        return False
    if minute<trip['due']:return True
    legs=json.loads(trip['route'])
    def wait_for_waypoint():
        db.execute('UPDATE fa_trip SET due=? WHERE c=? AND leader=?',(minute+1,c,members[0]))
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id IN (?,?)',(minute+1,c,*members))
        return True
    if trip['joined'] and directions.active_ticket(db,c,members[0],observed_at):
        return wait_for_waypoint()
    bag=db.execute('SELECT * FROM fa_pack WHERE c=? AND actor IN (?,?) AND site=? AND retrieving=1',(c,*members,trip['site'])).fetchone()
    if bag:
        cell=bag['cell'];target=json.loads(bag['point'])
        observed=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id=? AND seen>=?',(c,bag['actor'],observed_at-20)).fetchone() if observed_at is not None else None
        if observed and (observed['cell'].casefold()!=cell.casefold() or math.dist(json.loads(observed['pos']),target)>180):
            return wait_for_waypoint()
        if observed_at is not None and not observed and (observed_cell or '').casefold()==cell.casefold():
            return wait_for_waypoint()
        row=db.execute('SELECT goods FROM fa_actor WHERE c=? AND id=?',(c,bag['actor'])).fetchone()
        goods=json.loads(row[0]);goods[bag['item']]=goods.get(bag['item'],0)+1
        db.execute('UPDATE fa_actor SET goods=? WHERE c=? AND id=?',(json.dumps(goods),c,bag['actor']))
        db.execute("UPDATE fa_actor SET activity='rest',story='Fetched the pack left at camp.',due=?,step=step+1 WHERE c=? AND id IN (?,?)",(minute+20,c,*members))
        db.execute('DELETE FROM fa_pack WHERE c=? AND actor=?',(c,bag['actor']))
        stop(db,c,trip['leader'])
        return True
    missed_stop=False
    if observed_at is not None:
        # The simulation may move unseen parties. A recently seen traveler must reach the
        # current waypoint before their companion advances to the next one.
        cell,point=legs[trip['leg']]
        recent=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id IN (?,?) AND seen>=?',
                          (c,*members,observed_at-20)).fetchall()
        def still_traveling(row):
            if row['cell'].casefold()!=cell.casefold():return True
            if not cell.startswith('#') and trip['leg']!=0:return False
            x,y,z=json.loads(row['pos'])
            # A joined party can assemble on a port's first landing. The
            # operator is above the stairs, which may already have a queue.
            if trip['leg']==0 and trip['joined'] and cell.startswith('#') and abs(point[2]-z)<=270:
                if math.hypot(point[0]-x,point[1]-y)<=540:
                    return False
            if trip['joined'] and trip['leg']==len(legs)-2 and trip['leg']>0:
                return abs(point[2]-z)>155 or math.hypot(point[0]-x,point[1]-y)>270
            return (point[0]-x)**2+(point[1]-y)**2>420**2
        if any(still_traveling(row) for row in recent) or (trip['leg']==0 and (observed_cell or '').casefold()==cell.casefold() and len(recent)<sum(bool(m) for m in members)):
            departure=db.execute('SELECT at FROM fa_departure WHERE c=? AND actor=?',(c,trip['leader'])).fetchone()
            if trip['leg']!=0 or not departure or minute<departure[0]+60:return wait_for_waypoint()
            missed_stop=True
    if trip['leg']==0:
        offer=db.execute('SELECT place FROM fa_outreach WHERE c=? AND leader=?',(c,trip['leader'])).fetchone()
        if offer and not trip['joined'] and not missed_stop:
            ctx={} if observed_at is None else dict(observed_at=observed_at,cell=observed_cell or '')
            local_life.leave_word(db,c,trip['leader'],legs[0],'invitation',minute,
                f"We waited at {offer[0]} and have set out for {trip['site']}.",ctx)
    leg=trip['leg']+1
    old_cell,old_point=legs[trip['leg']]
    outside_site=old_cell.startswith('#') and trip['leg']>0 and leg<len(legs) and not legs[leg][0].startswith('#')
    if outside_site:directions.cancel(db,c,trip['leader'])
    arranged=outside_site and db.execute('SELECT 1 FROM fa_departure WHERE c=? AND actor=?',(c,trip['leader'])).fetchone()
    if arranged and db.execute('INSERT OR IGNORE INTO fa_halt VALUES(?,?)',(c,trip['leader'])).rowcount:
        rest_until=minute+20
        db.execute('UPDATE fa_trip SET due=? WHERE c=? AND leader=?',(rest_until,c,trip['leader']))
        db.execute("UPDATE fa_actor SET activity='rest',story=?,due=?,step=step+1 WHERE c=? AND id IN (?,?)",
                   (f"Making camp outside {trip['site']}.",rest_until,c,*members))
        token=secrets.token_hex(8)
        db.execute('INSERT INTO fa_camp VALUES(?,?,?,?,?,?)',(c,token,trip['leader'],old_cell,json.dumps(old_point),minute+360))
        db.execute('DELETE FROM fa_camp WHERE rowid IN (SELECT rowid FROM fa_camp WHERE c=? ORDER BY expires DESC LIMIT -1 OFFSET 12)',(c,))
        for owner in filter(None,members):
            goods=json.loads(db.execute('SELECT goods FROM fa_actor WHERE c=? AND id=?',(c,owner)).fetchone()[0])
            item=next((k for k in ('rations','game meat','salvage','local herbs','heather','kresh fiber','marshmerrow') if goods.get(k,0)>0),None)
            if item and db.execute('INSERT OR IGNORE INTO fa_pack VALUES(?,?,?,?,?,?,?,?,0)',(c,owner,token,old_cell,json.dumps(old_point),trip['site'],minute+720,item)).rowcount:
                goods[item]-=1
                if not goods[item]:del goods[item]
                db.execute('UPDATE fa_actor SET goods=? WHERE c=? AND id=?',(json.dumps(goods),c,owner))
                break
        for actor in filter(None,members):
            local_life.note(db,c,'hunt',actor,minute,minute,actor,'',f"We stopped to rest outside {trip['site']} before the search.")
        return True
    if leg<len(legs):
        due=minute+(120 if leg==len(legs)-1 else 30)
        db.execute('UPDATE fa_trip SET leg=?,due=? WHERE c=? AND leader=?',(leg,due,c,members[0]))
        place_party(db,c,members,legs,leg,due,trip['meeting']+' Looking for treasure in '+trip['site']+'.')
    else:
        for actor in filter(None,members):
            row=db.execute('SELECT goods FROM fa_actor WHERE c=? AND id=?',(c,actor)).fetchone()
            goods=json.loads(row[0])
            find=rng.choice(('kwama egg','uncut garnet','old silver ring') if 'egg mine' in trip['site'].casefold()
                            else ('uncut diamond','old silver ring','Dwemer coin'))
            goods[find]=goods.get(find,0)+1
            value={'uncut diamond':45,'Dwemer coin':22,'uncut garnet':20,'old silver ring':15,'kwama egg':3}[find]
            db.execute('INSERT INTO fa_lead VALUES(?,?,?,?,?,?) ON CONFLICT(c,actor,site) DO UPDATE SET found=excluded.found,value=excluded.value,minute=excluded.minute WHERE excluded.value>=value',
                       (c,actor,trip['site'],find,value,minute))
            db.execute('DELETE FROM fa_lead WHERE rowid IN (SELECT rowid FROM fa_lead WHERE c=? ORDER BY minute DESC,value DESC LIMIT -1 OFFSET 192)',(c,))
            db.execute('UPDATE fa_actor SET goods=?,purse=purse+?,story=?,activity=?,due=?,step=step+1 WHERE c=? AND id=?',
                       (json.dumps(goods),rng.randint(4,26),'Found '+find+' in '+trip['site']+'.','rest',minute+30,c,actor))
        bag=db.execute('SELECT * FROM fa_pack WHERE c=? AND actor IN (?,?) AND site=? AND retrieving=0',(c,*members,trip['site'])).fetchone()
        if bag:
            db.execute('UPDATE fa_pack SET retrieving=1 WHERE c=? AND actor=?',(c,bag['actor']))
            db.execute('UPDATE fa_trip SET due=? WHERE c=? AND leader=?',(minute+20,c,members[0]))
            place_party(db,c,members,[(bag['cell'],json.loads(bag['point'])),(trip['site'],legs[-1][1])],0,minute+20,'Returning for the pack left at camp.')
        else:stop(db,c,members[0])
    return True


def witness(db,c,cell,near):
    trip=db.execute('SELECT * FROM fa_trip WHERE c=? AND joined=1 AND earned=0',(c,)).fetchone()
    if trip and not db.execute('SELECT 1 FROM fa_pack WHERE c=? AND actor IN (?,?) AND retrieving=1',(c,trip['leader'],trip['partner'])).fetchone() and trip['site'].casefold()==cell.casefold() and trip['leg']==len(json.loads(trip['route']))-1:
        if any(near.get(a) for a in (trip['leader'],trip['partner'])):
            db.executemany('INSERT INTO fa_kept VALUES(?,?,1) ON CONFLICT(c,actor) DO UPDATE SET kept=kept+1',
                           [(c,a) for a in (trip['leader'],trip['partner']) if a])
            db.execute('UPDATE fa_trip SET earned=1 WHERE c=? AND leader=?',(c,trip['leader']))
            db.execute('INSERT INTO fa_pay VALUES(?,?,?) ON CONFLICT(c) DO UPDATE SET total=min(100000000,total+excluded.total)',
                       (c,secrets.token_hex(8),trip['wage']))
    pay=db.execute('SELECT series,total FROM fa_pay WHERE c=?',(c,)).fetchone()
    return f'W {pay[0]} {pay[1]}' if pay else ''


def arrival_point(db,c,actor,cell,point,present,catalog):
    if actor in present:
        db.execute('INSERT OR REPLACE INTO fa_trail_sighting VALUES(?,?,?,0)',(c,actor,cell))
        return point
    row=db.execute('SELECT misses FROM fa_trail_sighting WHERE c=? AND id=? AND cell=? COLLATE NOCASE',(c,actor,cell)).fetchone()
    if not row:return point
    misses=row[0]+1
    db.execute('UPDATE fa_trail_sighting SET misses=? WHERE c=? AND id=?',(misses,c,actor))
    if misses<2:return point
    # On reload OpenMW can restore a moved reference at its origin. Its arrival guard
    # avoids popping into view beside the player. Re-enter on a real nearby pathgrid
    # node, then walk to the saved destination on the next positive sighting.
    candidates=[]
    for node in catalog.path_nodes.get(cell.casefold(),()):
        distance=sum((v-w)**2 for v,w in zip(point,node))
        if 680**2<=distance<=1450**2:candidates.append((abs(distance-950**2),node))
    candidates.sort()
    return candidates[((misses-2)//3)%len(candidates)][1] if candidates else point


def intent(text):
    join_target=r"join(?:\s+(?:you(?:\s+(?:two|both))?|your (?:party|expedition|group)|(?:the|this) (?:hunt|party|expedition|group))\b|(?=\s*[?!.]*\s*$))"
    patterns=(
        ('leave',r"\b(?:leave (?:the |your |this )?(?:expedition|party|group)|part ways|i(?:'m| am) leaving (?:the group|your party))\b"),
        ('join',rf"\b(?:(?:can|could|may|shall) i (?:{join_target}|come (?:with you|along)|tag along|help (?:you|out) (?:hunt|search))|i(?:'d| would) like to (?:{join_target}|come along)|take me (?:with you|along)|hire me|need (?:an extra hand|another pair of hands))\b"),
        ('route',r"\b(?:where (?:are (?:you|we) (?:headed|going)|is the (?:mine|party))|what(?:'s| is) (?:the|our|your) destination|how did you (?:two )?meet|what brought you (?:two )?together|what(?:'s| is) my (?:share|pay))\b"))
    return next((kind for kind,pattern in patterns if re.search(pattern,text,re.I)),None)


def converse(db,identity,kind,disposition,*,invited=False):
    c,actor=identity
    row=db.execute('SELECT leader,partner,site,meeting,joined,wage,earned FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',
                   (c,actor,actor)).fetchone()
    if not row:
        if kind=='route':
            import journeys
            progress=journeys.report(db,c,actor)
            if progress:return progress
            import errands
            visit=errands.tell(db,c,actor)
            if visit:return visit
            plan=db.execute('SELECT activity,location FROM fa_actor WHERE c=? AND id=?',identity).fetchone()
            if plan and plan[0] in ('hunt','herbs','explore','visit','boat','strider','passage','shelter','home'):
                from full_access import ACTIONS
                import resident_activity
                line=resident_activity.account(dict(planned_activity=ACTIONS[plan[0]],observed=resident_activity.recent(db,identity)))
                if plan[1] and not plan[1].startswith('#'):line+=f" {plan[1]} is the place I have in mind."
                return line
        return "I'm not on an expedition at the moment."
    leader,partner,site,meeting,joined,wage,earned=row
    stash=db.execute('SELECT 1 FROM fa_pack WHERE c=? AND actor IN (?,?) AND site=? AND retrieving=1',(c,leader,partner,site)).fetchone()
    if stash and kind!='leave':
        return f"We've finished searching {site}. We're on our way back to camp for our pack."
    if kind=='route':
        rendezvous=db.execute('SELECT d.place,t.leg FROM fa_departure d JOIN fa_trip t ON t.c=d.c AND t.leader=d.actor WHERE d.c=? AND d.actor=?',(c,leader)).fetchone()
        if rendezvous and rendezvous[1]==0 and not rendezvous[0].startswith('#'):meeting+=f" We meet at {rendezvous[0]} before setting out."
        return f"{meeting} We plan to look for treasure in {site}. "+(f"Your share is {wage} gold." if joined else "We could use another pair of eyes.")
    if kind=='leave':
        if not joined:return "We haven't set out together."
        directions.cancel(db,c,leader)
        db.execute('UPDATE fa_trip SET joined=0 WHERE c=? AND leader=?',(c,leader))
        return "Safe travels. We'll carry on from here."
    if joined:return f"You're already with us. Meet me in {site}."
    if earned:return "You've earned your share of this hunt already."
    if db.execute('SELECT 1 FROM fa_trip WHERE c=? AND joined=1',(c,)).fetchone():
        return "Finish traveling with your other party first."
    if disposition<25 and not invited:return "I'd rather keep this hunt to myself."
    db.execute('UPDATE fa_trip SET joined=1 WHERE c=? AND leader=?',(c,leader))
    departure=db.execute('SELECT w.clock,d.place,d.at,t.leg FROM fa_departure d JOIN fa_world w USING(c) JOIN fa_trip t ON t.c=d.c AND t.leader=d.actor WHERE d.c=? AND d.actor=?',(c,leader)).fetchone()
    schedule="We're already on the road."
    if departure and departure[3]==0:
        clock,place,at,_=departure
        where="here" if place.startswith('#') else place
        schedule=f"We leave {where} in about {max(1,at-clock)} game minutes."
    return f"Come along. {schedule} Find us inside {site} and help search. Your share will be {wage} gold."
