"""Save-scoped resident incidents. All transitions run in the world's existing SQLite transaction."""
import json
import math
import random
import secrets

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_case(n INTEGER PRIMARY KEY AUTOINCREMENT,c TEXT NOT NULL,kind TEXT,phase TEXT,
 site TEXT,point TEXT,planned INTEGER,due INTEGER,deadline INTEGER,nonce TEXT,issued INTEGER DEFAULT 0,
 amount INTEGER,accused TEXT DEFAULT 'lead',jail TEXT DEFAULT '',jpos TEXT DEFAULT '[]');
CREATE INDEX IF NOT EXISTS fa_case_due ON fa_case(c,phase,due);
CREATE TABLE IF NOT EXISTS fa_cast(n INTEGER,c TEXT,actor TEXT,role TEXT,active INTEGER,PRIMARY KEY(n,role));
CREATE UNIQUE INDEX IF NOT EXISTS fa_cast_active ON fa_cast(c,actor) WHERE active=1;
CREATE INDEX IF NOT EXISTS fa_cast_history ON fa_cast(c,actor,n);
CREATE TABLE IF NOT EXISTS fa_event(n INTEGER,seq INTEGER PRIMARY KEY,minute INTEGER,source TEXT,detail TEXT);
CREATE INDEX IF NOT EXISTS fa_event_case ON fa_event(n,seq);
CREATE TABLE IF NOT EXISTS fa_tie(c TEXT,actor TEXT,other TEXT,trust INTEGER,fear INTEGER,grudge INTEGER,memory TEXT,
 PRIMARY KEY(c,actor,other));
CREATE TABLE IF NOT EXISTS fa_custody(c TEXT,actor TEXT,n INTEGER,until_minute INTEGER,jail TEXT,return_cell TEXT,
 return_pos TEXT,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_return(c TEXT,actor TEXT,jail TEXT,PRIMARY KEY(c,actor));
"""
TABLES=('fa_event','fa_cast','fa_case','fa_tie','fa_custody','fa_return')
BUSY="""a.activity NOT IN ('delivery','supper','forage','inquiry') AND NOT EXISTS(SELECT 1 FROM fa_cast l WHERE l.c=a.c AND l.actor=a.id AND l.active=1)
 AND NOT EXISTS(SELECT 1 FROM fa_trip t WHERE t.c=a.c AND (t.leader=a.id OR t.partner=a.id))
 AND NOT EXISTS(SELECT 1 FROM fa_custody j WHERE j.c=a.c AND j.actor=a.id)
 AND NOT EXISTS(SELECT 1 FROM fa_errand v WHERE v.c=a.c AND v.id=a.id)
 AND NOT EXISTS(SELECT 1 FROM fa_journey r WHERE r.c=a.c AND r.id=a.id AND r.step=a.step AND r.phase!='done')"""
SOCIAL=("social","drink","gossip","visit","break","laugh","roam")

def cast(db,n):
    return {r['role']:r for r in db.execute('SELECT a.*,m.role FROM fa_cast m JOIN fa_actor a ON a.c=m.c AND a.id=m.actor WHERE m.n=?',(n,))}

def log(db,n,minute,source,detail):
    db.execute('INSERT INTO fa_event(n,minute,source,detail) VALUES(?,?,?,?)',(n,minute,source,detail))
    db.execute('UPDATE fa_actor SET story=? WHERE (c,id) IN (SELECT c,actor FROM fa_cast WHERE n=? AND active=1)',(detail,n))

def close(db,n,minute,source,detail):
    log(db,n,minute,source,detail)
    db.execute('UPDATE fa_actor SET due=?,activity=CASE WHEN activity IN (\'scheme\',\'accused\',\'argument\') THEN \'recover\' ELSE activity END '
               'WHERE (c,id) IN (SELECT c,actor FROM fa_cast WHERE n=? AND active=1) AND due!=2147483647 '
               'AND NOT EXISTS(SELECT 1 FROM fa_custody j WHERE j.c=fa_actor.c AND j.actor=fa_actor.id)',(minute+15,n))
    db.execute('UPDATE fa_cast SET active=0 WHERE n=?',(n,))
    db.execute("UPDATE fa_case SET phase='closed',issued=0 WHERE n=?",(n,))

def erase(db,c,actor):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_case'").fetchone():return
    ids=[r[0] for r in db.execute('SELECT n FROM fa_cast WHERE c=? AND actor=?',(c,actor))]
    for n in ids:
        if db.execute('SELECT 1 FROM fa_cast WHERE n=? AND active=1',(n,)).fetchone():
            minute=db.execute('SELECT clock FROM fa_world WHERE c=?',(c,)).fetchone()
            close(db,n,minute[0] if minute else 0,'Interrupted','The incident ended when a participant was reset.')
        db.execute('DELETE FROM fa_event WHERE n=?',(n,))
        db.execute('DELETE FROM fa_cast WHERE n=?',(n,))
        db.execute('DELETE FROM fa_case WHERE n=?',(n,))
    db.execute('DELETE FROM fa_tie WHERE c=? AND (actor=? OR other=?)',(c,actor,actor))
    db.execute('DELETE FROM fa_custody WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_return WHERE c=? AND actor=?',(c,actor))

def history(db,c,actor,limit=5):
    return [dict(zip(('minute','source','detail','incident','kind','role'),r)) for r in db.execute('SELECT e.minute,e.source,e.detail,m.n,k.kind,m.role FROM fa_cast m JOIN fa_event e ON e.n=m.n JOIN fa_case k ON k.n=m.n '
            'WHERE m.c=? AND m.actor=? ORDER BY e.seq DESC LIMIT ?',(c,actor,limit))]

def ties(db,c,actor):
    return [dict(zip(('name','trust','fear','grudge','memory'),r)) for r in db.execute('SELECT a.name,t.trust,t.fear,t.grudge,t.memory FROM fa_tie t JOIN fa_actor a '
            'ON a.c=t.c AND a.id=t.other WHERE t.c=? AND t.actor=? ORDER BY abs(t.trust)+t.fear+t.grudge DESC LIMIT 6',(c,actor))]

def feelings(db,c,a,b):
    r=db.execute('SELECT trust,fear,grudge FROM fa_tie WHERE c=? AND actor=? AND other=?',(c,a,b)).fetchone()
    return tuple(r) if r else (0,0,0)

def record_tie(db,c,a,b,trust,fear,grudge,reason):
    db.execute('INSERT INTO fa_tie VALUES(?,?,?,?,?,?,?) ON CONFLICT(c,actor,other) DO UPDATE SET '
               'trust=max(-100,min(100,trust+?)),fear=max(0,min(100,fear+?)),grudge=max(0,min(100,grudge+?)),memory=excluded.memory',
               (c,a,b,trust,max(0,fear),max(0,grudge),reason,trust,fear,grudge))

def reconcile(db,c,p,peer,minute):
    a,b=p['id'],peer['id']
    t1,f1,g1=feelings(db,c,a,b);t2,f2,g2=feelings(db,c,b,a)
    if not 3<=max(g1,g2)<=16 or max(f1,f2)>10 or min(t1,t2)<-15:return False
    # A later peaceful meeting can repair an ordinary quarrel. Serious grievances persist.
    for actor,other in ((a,b),(b,a)):
        record_tie(db,c,actor,other,4,-2,-max(g1,g2),'We made peace after a quarrel.')
    import local_life
    for person,other in ((p,peer),(peer,p)):
        local_life.note(db,c,'amends',person['id'],minute,minute,person['id'],'',f"I made peace with {other['name']} after our quarrel.")
    return True

def remember(db,c,a,b,trust,fear,grudge,reason):
    record_tie(db,c,a,b,trust,fear,grudge,reason)
    left,right=sorted((a,b))
    change=trust//2-grudge//4
    db.execute('INSERT INTO fa_social VALUES(?,?,?,?,1,?) ON CONFLICT(c,a,b) DO UPDATE SET '
               'affinity=max(-100,min(100,affinity+?)),visits=visits+1,last=excluded.last',(c,left,right,change,reason,change))

def affinity(db,c,a,b):
    row=db.execute('SELECT affinity FROM fa_social WHERE c=? AND a=? AND b=?',(c,*sorted((a,b)))).fetchone()
    return row[0] if row else 0

def move(db,c,person,cell,point,activity,due):
    db.execute('UPDATE fa_actor SET location=?,pos=?,activity=?,due=?,step=step+1 WHERE c=? AND id=? AND due!=2147483647',
               (cell,json.dumps(point),activity,due,c,person['id']))

def hold(db,c,p,minute):
    jail=db.execute('SELECT * FROM fa_custody WHERE c=? AND actor=?',(c,p['id'])).fetchone()
    if jail:
        if minute>=jail['until_minute']:
            move(db,c,p,jail['return_cell'],json.loads(jail['return_pos']),'released',minute+60)
            msg=p['name']+' finished serving the sentence and was released from '+jail['jail']+'.'
            db.execute('INSERT INTO fa_event(n,minute,source,detail) SELECT n,?,?,? FROM fa_case WHERE n=?',(minute,'Sentence',msg,jail['n']))
            db.execute('UPDATE fa_actor SET story=? WHERE c=? AND id=?',(msg,c,p['id']))
            db.execute('DELETE FROM fa_custody WHERE c=? AND actor=?',(c,p['id']))
        else:db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?',(jail['until_minute'],c,p['id']))
        return True
    if db.execute('SELECT 1 FROM fa_cast WHERE c=? AND actor=? AND active=1',(c,p['id'])).fetchone():
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?',(minute+10,c,p['id']))
        return True
    return False

def pool(db,c,cell,lead):
    return db.execute(f'SELECT a.* FROM fa_actor a WHERE a.c=? AND a.location=? COLLATE NOCASE AND a.id!=? '
                      f'AND a.guard=0 AND a.due!=2147483647 AND {BUSY} ORDER BY a.id LIMIT 48',(c,cell,lead)).fetchall()

def begin(db,c,p,kind,minute,opts,rng,period,peer=None):
    if not opts['incidents'] or p['guard'] or p['due']==2147483647:return False
    if db.execute("SELECT count(*) FROM fa_case WHERE c=? AND phase!='closed'",(c,)).fetchone()[0]>=12:return False
    if not db.execute(f'SELECT 1 FROM fa_actor a WHERE a.c=? AND a.id=? AND {BUSY}',(c,p['id'])).fetchone():return False
    others=pool(db,c,p['location'],p['id'])
    if not others:return False
    if peer is not None:
        target=next((a for a in others if a['id']==peer['id']),None)
        if not target:return False
    else:
        purses=[a for a in others if a['purse']>0]
        if not purses:return False
        target=rng.choices(purses,weights=[max(1,10+min(100,a['purse'])//5-affinity(db,c,p['id'],a['id'])//2) for a in purses])[0]
    willing=[]
    for q in others:
        if q['id']==target['id']:continue
        trust,fear,grudge=feelings(db,c,p['id'],q['id'])
        other_trust,other_fear,other_grudge=feelings(db,c,q['id'],p['id'])
        loyalty=affinity(db,c,p['id'],q['id'])+(trust+other_trust)//2-max(grudge,other_grudge)-max(fear,other_fear)//2
        if loyalty>=0:willing.append((q,1+loyalty+int(q['job'].lower() in ('thief','rogue','smuggler'))*8))
    partner=None
    if willing and rng.randrange(100)<opts['social']:
        partner=rng.choices([v[0] for v in willing],weights=[v[1] for v in willing])[0]
    planned=kind=='theft' and rng.randrange(100)<50
    phase='planned' if planned else 'take' if kind=='theft' else 'quarrel'
    due=minute+(rng.randint(15,90) if planned else 1)
    cell=target['location'];point=target['pos']
    n=db.execute('INSERT INTO fa_case(c,kind,phase,site,point,planned,due,deadline,nonce,amount) VALUES(?,?,?,?,?,?,?,?,?,?)',
                 (c,kind,phase,cell,point,int(planned),due,due+120,secrets.token_hex(8),rng.randint(2,16))).lastrowid
    members=[('lead',p),('target',target)]
    if partner:members.append(('partner',partner))
    for role,q in members:
        db.execute('INSERT INTO fa_cast VALUES(?,?,?,?,1)',(n,c,q['id'],role))
        if role!='target' and not planned:move(db,c,q,cell,json.loads(point),'scheme' if kind=='theft' else 'argument',due)
    who=p['name']+(' and '+partner['name'] if partner else '')
    if kind=='theft':
        detail=f"{who} planned a theft involving {target['name']}." if planned else f"{who} saw a chance to steal from {target['name']}."
    else:
        trust,fear,grudge=feelings(db,c,p['id'],target['id'])
        grounds='over an old grievance' if grudge>=10 else 'after a friendship turned sour' if trust>=8 else rng.choice((
            'over an insult','about whose turn it was to pay','after a joke landed badly','over a favor one of them expected'))
        detail=f"{p['name']} and {target['name']} fell into an argument {grounds}."+(' '+partner['name']+' stayed with them.' if partner else '')
    log(db,n,minute,'Plan' if planned else 'Intent',detail+' It began during the '+period+'.')
    # Bound closed history while retaining unserved sentences.
    old=db.execute("SELECT n FROM fa_case WHERE c=? AND phase='closed' AND n NOT IN (SELECT n FROM fa_custody WHERE c=?) "
                   "ORDER BY n DESC LIMIT 8 OFFSET 128",(c,c)).fetchall()
    for (retired,) in old:
        for table in ('fa_event','fa_cast','fa_case'):db.execute('DELETE FROM '+table+' WHERE n=?',(retired,))
    return True

def advance(db,k,phase,minute,delay=0):
    db.execute('UPDATE fa_case SET phase=?,nonce=?,issued=0,due=?,deadline=? WHERE n=?',
               (phase,secrets.token_hex(8),minute+delay,minute+delay+120,k['n']))

def find_guard(world,db,c,k):
    options=db.execute(f"SELECT a.* FROM fa_actor a WHERE a.c=? AND a.guard=1 AND lower(a.job) LIKE '%guard%' "
                       f"AND a.due!=2147483647 AND {BUSY} ORDER BY a.id",(c,)).fetchall()
    region=world.catalog.places.get(k['site'].casefold(),{}).get('region')
    options=[p for p in options if world.catalog.people.get(p['id'],{}).get('law',True)]
    local=[p for p in options if p['location'].casefold()==k['site'].casefold()]
    if not local and region:
        local=[p for p in options if world.catalog.places.get(p['location'].casefold(),{}).get('region')==region]
    return min(local,key=lambda p:math.dist(json.loads(k['point']),json.loads(p['pos'])) if p['location']==k['site'] else 1e8,default=None)

def prison(world,cell,point):
    if not getattr(world.catalog,'prisons',{}):return None
    origin=cell if cell.startswith('#') else world.catalog.doors.get(cell.casefold(),(None,))[0]
    if origin and origin.startswith('#'):
        if not cell.startswith('#'):point=world.catalog.doors[cell.casefold()][1]
        return min(world.catalog.prisons.values(),key=lambda v:math.dist(point,v[0]))[1:]
    region=world.catalog.places.get(cell.casefold(),{}).get('region')
    if region:
        door=next((v for key,v in world.catalog.doors.items() if world.catalog.places.get(key,{}).get('region')==region),None)
        if door:return min(world.catalog.prisons.values(),key=lambda v:math.dist(door[1],v[0]))[1:]
    return None

def next_accused(db,k,m,minute,detail,source):
    if k['accused']=='lead' and 'partner' in m:
        log(db,k['n'],minute,source,detail)
        db.execute("UPDATE fa_case SET accused='partner' WHERE n=?",(k['n'],))
        advance(db,k,'charge',minute,2)
    else:close(db,k['n'],minute,source,detail)

def transfer(db,c,src,dst,partner,amount):
    # The native receipt can exceed the last simulated purse.
    debit=amount
    db.execute('UPDATE fa_actor SET purse=max(0,purse-?) WHERE c=? AND id=?',(debit,c,src['id']))
    split=debit//2 if partner else 0
    db.execute('UPDATE fa_actor SET purse=purse+? WHERE c=? AND id=?',(debit-split,c,dst['id']))
    if split:db.execute('UPDATE fa_actor SET purse=purse+? WHERE c=? AND id=?',(split,c,partner['id']))

def resolve(world,db,k,m,verb,value,minute,source,rng,opts):
    c,n=k['c'],k['n']
    lead,target=m['lead'],m['target'];partner=m.get('partner');guard=m.get('guard')
    accused=m[k['accused']]
    if value<0:
        close(db,n,minute,'Interrupted','An ineligible participant prevented the action.');return
    if verb=='take':
        if value==0:
            close(db,n,minute,source,'The theft attempt yielded no gold.');return
        transfer(db,c,target,lead,partner,value)
        offenders=lead['name']+(' and '+partner['name'] if partner else '')
        text=f"{offenders} took {value} gold from {target['name']}."
        if partner:
            for a,b in ((lead,partner),(partner,lead)):remember(db,c,a['id'],b['id'],5,0,-1,'We shared the proceeds of a theft.')
        if rng.randrange(100)>=opts['detection']:
            close(db,n,minute,source,text+' The theft went unreported.');return
        log(db,n,minute,source,text)
        witnesses=[p for p in pool(db,c,k['site'],lead['id']) if math.dist(json.loads(k['point']),json.loads(p['pos']))<=320]
        if witnesses and rng.randrange(100)<35:
            witness=rng.choice(witnesses)
            db.execute("INSERT INTO fa_cast VALUES(?,?,?,'witness',1)",(n,c,witness['id']))
        advance(db,k,'notice',minute)
    elif verb=='notice':
        for suspect in (lead,partner):
            if suspect:remember(db,c,target['id'],suspect['id'],-12,4,18,'I caught them taking my gold.')
        witness=m.get('witness')
        if witness:
            remember(db,c,target['id'],witness['id'],7,-2,-2,'They spoke up for me after the theft.')
            log(db,n,minute,source,witness['name']+' saw the incident and backed up '+target['name']+'’s complaint.')
        else:log(db,n,minute,source,target['name']+' recognized the theft and raised the alarm.')
        advance(db,k,'reported',minute)
    elif verb=='fine':
        if value==0:
            log(db,n,minute,source,accused['name']+' could not pay the fine.')
            advance(db,k,'jail',minute);return
        transfer(db,c,accused,guard,None,value)
        remember(db,c,accused['id'],guard['id'],-2,3,2,'They collected my fine.')
        next_accused(db,k,m,minute,f"{accused['name']} paid {value} gold to {guard['name']}.",source)
    elif verb=='jail':
        term=minute+min(1440,120+8*k['amount'])
        if source=='In game':
            db.execute('INSERT OR REPLACE INTO fa_return VALUES(?,?,?)',(c,accused['id'],k['jail']))
        db.execute('INSERT OR REPLACE INTO fa_custody VALUES(?,?,?,?,?,?,?)',
                   (c,accused['id'],n,term,k['jail'],accused['origin'],accused['basepos']))
        move(db,c,accused,k['jail'],json.loads(k['jpos']),'jailed',term)
        remember(db,c,accused['id'],guard['id'],-4,8,5,'They took me into custody.')
        next_accused(db,k,m,minute,f"{accused['name']} was jailed in {k['jail']} until world minute {term}.",source)
    elif verb=='resist':
        remember(db,c,accused['id'],guard['id'],-8,9,10,'We fought over my arrest.')
        remember(db,c,guard['id'],accused['id'],-12,3,14,'They resisted arrest.')
        detail=accused['name']+' resisted arrest and fought '+guard['name']+'.'
        if source=='Simulated' and k['jail'] and rng.randrange(100)<55:
            log(db,n,minute,source,detail+' The guard subdued them.')
            advance(db,k,'jail',minute)
        else:next_accused(db,k,m,minute,detail,source)
    elif verb=='fight':
        remember(db,c,target['id'],lead['id'],-10,12,16,'They fought me during a dispute.')
        remember(db,c,lead['id'],target['id'],-7,3,8,'Our argument became a fight.')
        if partner:
            remember(db,c,lead['id'],partner['id'],10,0,-4,'They took my side in a fight.')
            remember(db,c,target['id'],partner['id'],-8,8,10,'They sided against me.')
        detail=lead['name']+(' and '+partner['name'] if partner else '')+' started fighting '+target['name']+'.'
        if source=='Simulated':
            retreat=rng.choice((lead,target))
            detail+=' '+retreat['name']+' broke away and ended the fight.'
        close(db,n,minute,source,detail)
    elif verb=='peace':
        for a,b in ((lead,target),(target,lead)):remember(db,c,a['id'],b['id'],5,-2,-8,'We settled a dispute.')
        close(db,n,minute,source,lead['name']+' and '+target['name']+' settled their dispute.'+
              (' '+partner['name']+' helped them make peace.' if partner else ''))


def recent_position(db,c,p,ctx):
    row=db.execute('SELECT cell,pos,seen FROM fa_observation WHERE c=? AND id=?',(c,p['id'])).fetchone()
    if row and ctx.get('observed_at',0)>0 and row['seen']>=ctx['observed_at']-20:
        return row['cell'],json.loads(row['pos'])
    return p['location'],json.loads(p['pos'])

def meeting(db,k,m,phase,minute,ctx):
    law=phase in ('fine','jail','resist')
    actor=m[k['accused']] if law else m['lead']
    other=m['guard'] if law else m['target']
    site,pos=recent_position(db,k['c'],other,ctx)
    db.execute('UPDATE fa_case SET site=?,point=? WHERE n=?',(site,json.dumps(pos),k['n']))
    movers=[actor]
    if not law and m.get('partner'):movers.append(m['partner'])
    for i,p in enumerate(movers):
        dest=[pos[0]+64*(i+1),pos[1],pos[2]]
        move(db,k['c'],p,site,dest,'accused' if law else 'argument' if k['kind']=='dispute' else 'scheme',minute+10)
    advance(db,k,phase,minute)

def serious_grievance(db,c,a,b):
    trust,fear,grudge=feelings(db,c,a,b)
    if grudge<25 or trust>-10 or affinity(db,c,a,b)>-8:return False
    # Direction matters. A perpetrator cannot cite their own theft as provocation.
    return bool(db.execute("""SELECT 1 FROM fa_cast victim JOIN fa_cast offender USING(n)
        JOIN fa_event e USING(n) WHERE victim.c=? AND victim.actor=? AND victim.role='target'
        AND offender.actor=? AND offender.role IN ('lead','partner')
        AND e.source IN ('In game','In-game meeting','Simulated')
        AND (e.detail LIKE '%recognized the theft%' OR e.detail LIKE '%backed up %complaint%'
             OR e.detail LIKE '%started fighting%') LIMIT 1""",(c,a,b)).fetchone())

def tick(world,db,c,minute,ctx,opts,wire=None,data=None):
    wire=wire or {};data=data or {}
    receipts=data.get('receipts',{})
    if not isinstance(receipts,dict) or len(receipts)>32:receipts={}
    rows=[]
    # Never starve new incidents behind an unacknowledged command in another cell.
    cases=db.execute("SELECT * FROM fa_case WHERE c=? AND phase!='closed' AND due<=? ORDER BY due,n LIMIT 12",(c,minute)).fetchall()
    for k in cases:
        n=k['n'];phase=k['phase'];m=cast(db,n)
        rng=random.Random(k['nonce'])
        if not {'lead','target'}<=m.keys() or any(p['due']==2147483647 for p in m.values()):
            close(db,n,minute,'Interrupted','The incident ended because a participant became unavailable.');continue
        verb=phase
        value=receipts.get(k['nonce'])
        limit=k['amount']*3+5 if phase=='fine' else k['amount'] if phase=='take' else 1
        if k['issued'] and type(value) is int and -1<=value<=limit:
            if phase in ('take','fine') or value in (-1,1):
                source='In game' if phase not in ('notice','peace') else 'In-game meeting'
                resolve(world,db,k,m,verb,value,minute,source,rng,opts)
                continue
        if not opts['incidents']:
            close(db,n,minute,'Interrupted','Further incident decisions were disabled.');continue
        if minute>k['deadline']:
            close(db,n,minute,'Interrupted','The meeting or its outcome could not be confirmed before the incident expired.');continue
        if phase=='planned':
            log(db,n,minute,'Intent','The scheduled meeting time arrived.')
            meeting(db,k,m,'take',minute,ctx);continue
        if phase=='quarrel':
            a,b=m['lead'],m['target']
            trust,fear,grudge=feelings(db,c,a['id'],b['id'])
            chance=min(35,max(0,opts['risk']//5+grudge//8-fear//4))
            ally=m.get('partner')
            if ally:
                common_trust=feelings(db,c,ally['id'],b['id'])[0]
                chance=max(0,min(40,chance-common_trust//3))
            escalate=serious_grievance(db,c,a['id'],b['id']) and rng.randrange(100)<chance
            meeting(db,k,m,'fight' if escalate else 'peace',minute,ctx);continue
        if phase=='fight' and not k['issued'] and not serious_grievance(db,c,m['lead']['id'],m['target']['id']):
            meeting(db,k,m,'peace',minute,ctx);continue
        if phase=='reported':
            guard=find_guard(world,db,c,k)
            if not guard:
                db.execute('UPDATE fa_case SET due=? WHERE n=?',(minute+10,n));continue
            db.execute("INSERT INTO fa_cast VALUES(?,?,?,'guard',1)",(n,c,guard['id']))
            log(db,n,minute,'Report',guard['name']+' received the complaint.')
            if 'partner' in m and rng.randrange(100)<25:
                a,b=m['lead'],m['partner']
                remember(db,c,a['id'],b['id'],-18,3,14,'They named me to the guard.')
                log(db,n,minute,'Statement',b['name']+' implicated '+a['name']+'.')
            advance(db,k,'charge',minute);continue
        if phase=='charge':
            a,g=m[k['accused']],m['guard']
            threshold=max(1,min(75,opts['risk']//3+feelings(db,c,a['id'],g['id'])[2]//3))
            roll=rng.randrange(100)
            cell,pt=recent_position(db,c,g,ctx)
            jail=prison(world,cell,pt)
            if jail:db.execute('UPDATE fa_case SET jail=?,jpos=? WHERE n=?',(jail[0],json.dumps(jail[1]),n))
            penalty='resist' if roll<threshold else 'jail' if jail and (roll>=85 or a['purse']<k['amount']*3+5) else 'fine'
            meeting(db,k,m,penalty,minute,ctx)
            log(db,n,minute,'Charge',g['name']+' called '+a['name']+' to answer the theft complaint.')
            continue
        law=phase in ('jail','resist','fine')
        a=m[k['accused']] if law else m['lead'];b=m.get('guard') if law else m['target']
        helper=m.get('partner') if phase in ('take','fight','peace') else m.get('witness') if phase=='notice' else None
        if not b or (phase=='jail' and not k['jail']):
            next_accused(db,k,m,minute,'Custody could not be arranged in this jurisdiction.','Unresolved');continue
        people=[a,b]+([helper] if helper else [])
        local=bool(ctx.get('observed_at') and (ctx['cell'].casefold()==k['site'].casefold() or any(p['id'] in wire for p in people)))
        price=k['amount']*3+5 if phase=='fine' else k['amount']
        if local or k['issued']:
            if data.get('incidents')!=1 or len(rows)>=1 or not all(p['id'] in wire for p in people):continue
            if ctx['cell'].casefold()!=k['site'].casefold():continue
            positions=[recent_position(db,c,p,ctx)[1] for p in people]
            if math.dist(positions[0],positions[1])>315 or (helper and math.dist(positions[0],positions[2])>375):
                # Update the destination as the other NPC moves, without continually stacking travel packages.
                if math.dist(positions[1],json.loads(k['point']))>96:
                    db.execute('UPDATE fa_case SET point=? WHERE n=?',(json.dumps(positions[1]),n))
                    for idx,p in enumerate([a]+([helper] if helper and phase!='notice' else [])):
                        dest=list(positions[1]);dest[0]+=(idx+1)*64
                        move(db,c,p,k['site'],dest,'accused' if law else 'scheme' if k['kind']=='theft' else 'argument',minute+10)
                continue
            ids=[wire[p['id']].encode().hex() for p in people]
            cmd='notice' if phase=='peace' else phase
            line=f"I {k['nonce']} {cmd} {ids[0]} {ids[1]} {ids[2] if helper else '-'} {price} {a['token']}"
            if phase=='jail':line+=' '+k['jail'].encode().hex()+' '+' '.join(str(v) for v in json.loads(k['jpos']))
            rows.append(line)
            db.execute('UPDATE fa_case SET issued=1 WHERE n=?',(n,))
        else:
            if phase=='take':amount=min(price,b['purse'])
            elif phase=='fine':amount=price if a['purse']>=price else 0
            else:amount=1
            resolve(world,db,k,m,verb,amount,minute,'Simulated',rng,opts)
    return rows

def conversation(db,c,a,b):
    case=db.execute('SELECT k.kind,k.phase,x.role,y.role FROM fa_cast x JOIN fa_cast y ON x.n=y.n JOIN fa_case k ON k.n=x.n '
                    'WHERE x.c=? AND x.actor=? AND y.actor=? AND x.active=1 AND y.active=1',(c,a,b)).fetchone()
    if case:
        kind,phase,first,second=case
        if kind=='dispute':return [("Can you hear me out?","I'm listening. Say what you came to say."),
                                   ("We're still at odds, then?","I remember what happened between us.")]
        if 'guard' in (first,second):
            return [("What do you have to say about the complaint?","I heard the charge. Let me answer.")] if first=='guard' else [
                ("Am I being charged?","There has been a complaint. I'll hear your answer.")]
        if {first,second}=={'lead','partner'}:
            return [("Are we still doing this?","I'm still with you."),("Do you trust me?","I agreed to come, didn't I?")]
        if phase in ('notice','reported','charge') and first=='target':return [("What happened to my gold?","I hear you. Keep your voice down.")]
    trust,fear,grudge=feelings(db,c,a,b)
    if grudge>=12 and fear>=5:return [("I remember what you did.","I thought you might."),("Give me a little room.","All right. I'll stand back.")]
    if trust>=8 and grudge>=6:return [("I trust you, but that still stings.","Then let's talk about it.")]
    return []

