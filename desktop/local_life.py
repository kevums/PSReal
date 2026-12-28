"""Save-scoped deliveries, witness accounts, and supper appointments."""
import json
import math
import re
import secrets
import supply
import fieldwork

SCHEMA = fieldwork.SCHEMA + """
CREATE TABLE IF NOT EXISTS fa_inquiry(c TEXT,actor TEXT,other TEXT,goal TEXT,point TEXT,reason TEXT,at INTEGER,expires INTEGER,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_aid(c TEXT PRIMARY KEY,batch TEXT);
CREATE TABLE IF NOT EXISTS fa_contact(c TEXT,actor TEXT,cell TEXT,point TEXT,place TEXT,minute INTEGER,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_lead(c TEXT,actor TEXT,site TEXT,found TEXT,value INTEGER,minute INTEGER,PRIMARY KEY(c,actor,site));
CREATE TABLE IF NOT EXISTS fa_outreach(c TEXT,leader TEXT,contact TEXT,place TEXT,lead TEXT,PRIMARY KEY(c,leader));
CREATE TABLE IF NOT EXISTS fa_delivery(c TEXT PRIMARY KEY, batch TEXT, courier TEXT, keeper TEXT,
 route TEXT, leg INTEGER, phase TEXT, due INTEGER, promised INTEGER, quantity INTEGER, helped INTEGER,
 accompanied INTEGER, arrived INTEGER, cycle INTEGER, announced INTEGER);
CREATE TABLE IF NOT EXISTS fa_shelf(c TEXT,actor TEXT,baseline INTEGER,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_market_clock(c TEXT PRIMARY KEY,checked INTEGER);
CREATE TABLE IF NOT EXISTS fa_mine_stock(c TEXT,mine TEXT,stock INTEGER,stamp INTEGER,PRIMARY KEY(c,mine));
CREATE TABLE IF NOT EXISTS fa_spill_site(c TEXT PRIMARY KEY,batch TEXT,leg INTEGER);
CREATE TABLE IF NOT EXISTS fa_spill(c TEXT PRIMARY KEY,batch TEXT,amount INTEGER);
CREATE TABLE IF NOT EXISTS fa_manifest(c TEXT,actor TEXT,epoch TEXT,credit INTEGER DEFAULT 0,debit INTEGER DEFAULT 0,
 lost INTEGER DEFAULT 0,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_news(c TEXT,thread TEXT,actor TEXT,leg INTEGER,minute INTEGER,
 source TEXT,via TEXT,detail TEXT,PRIMARY KEY(c,thread,actor));
CREATE INDEX IF NOT EXISTS fa_news_source ON fa_news(c,source,via);
CREATE TABLE IF NOT EXISTS fa_regular(c TEXT,actor TEXT,venue TEXT,visits INTEGER,lastday INTEGER,
 PRIMARY KEY(c,actor,venue));
CREATE TABLE IF NOT EXISTS fa_supper_time(c TEXT PRIMARY KEY,day INTEGER,local_minute INTEGER);
CREATE TABLE IF NOT EXISTS fa_supper(c TEXT PRIMARY KEY,a TEXT,b TEXT,venue TEXT,at INTEGER,phase TEXT);
CREATE TABLE IF NOT EXISTS fa_departure(c TEXT,actor TEXT,place TEXT,at INTEGER,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_halt(c TEXT,actor TEXT,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_camp(c TEXT,token TEXT,actor TEXT,cell TEXT,pos TEXT,expires INTEGER,PRIMARY KEY(c,token));
CREATE TABLE IF NOT EXISTS fa_told(c TEXT,actor TEXT,answer TEXT,source TEXT,PRIMARY KEY(c,actor));
CREATE TABLE IF NOT EXISTS fa_route_fix(c TEXT PRIMARY KEY,batch TEXT,leg INTEGER,cell TEXT,pos TEXT,along REAL);
CREATE TABLE IF NOT EXISTS fa_news_clock(c TEXT PRIMARY KEY,minute INTEGER);
CREATE TABLE IF NOT EXISTS fa_kept(c TEXT,actor TEXT,kept INTEGER DEFAULT 0,PRIMARY KEY(c,actor));
"""
TABLES=fieldwork.TABLES+('fa_inquiry','fa_aid','fa_contact','fa_lead','fa_outreach','fa_supper_time','fa_shelf','fa_market_clock','fa_mine_stock','fa_spill_site','fa_delivery','fa_manifest','fa_news','fa_regular','fa_supper','fa_kept','fa_news_clock','fa_route_fix','fa_camp','fa_told','fa_halt','fa_departure','fa_spill')
EGG='small kwama egg'
DEAD=2147483647

def record(db,sql,args=()):
    cur=db.execute(sql,args)
    row=cur.fetchone()
    return dict(zip((col[0] for col in cur.description),row)) if row else None

def dispatch(db,c):
    return record(db,'SELECT * FROM fa_delivery WHERE c=?',(c,))

def row_actor(db,c,actor):
    return record(db,'SELECT * FROM fa_actor WHERE c=? AND id=?',(c,actor))

def note(db,c,topic,actor,leg,minute,source,via,detail):
    db.execute('''INSERT INTO fa_news VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(c,thread,actor)
        DO UPDATE SET leg=excluded.leg,minute=excluded.minute,source=excluded.source,via=excluded.via,detail=excluded.detail
        WHERE excluded.leg>fa_news.leg OR (excluded.leg=fa_news.leg AND excluded.via='' AND fa_news.via!='')''',
        (c,topic,actor,leg,minute,source,via,detail))

def position(db,c,actor,ctx):
    last=ctx.get('observed_at')
    if last is not None:
        r=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                     (c,actor['id'],last-24,last+1)).fetchone()
        if r:return r[0],json.loads(r[1])
        if ctx.get('cell','').casefold()==actor['location'].casefold():return None
    if actor['activity']=='delivery':
        journey=dispatch(db,c)
        if journey and journey['phase'] in ('travel','return','collect'):return None
    return actor['location'],json.loads(actor['pos'])

def neighbors(db,c,cell,point,ctx,radius=720):
    actors=db.execute('''SELECT * FROM fa_actor a WHERE c=? AND due!=? AND
        (location=? COLLATE NOCASE OR id IN (SELECT id FROM fa_observation WHERE c=? AND cell=? COLLATE NOCASE AND seen BETWEEN ? AND ?))
        ORDER BY id''',(c,DEAD,cell,c,cell,ctx.get('observed_at',-100)-24,ctx.get('observed_at',-100)+1))
    for actor in actors:
        where=position(db,c,actor,ctx)
        if where and where[0].casefold()==cell.casefold() and math.dist(where[1],point)<=radius:yield actor

def place(db,c,aid,cell,point,activity,story):
    db.execute('''UPDATE fa_actor SET location=?,pos=?,activity=?,story=?,step=step+1,due=2147483646
        WHERE c=? AND id=? AND due!=?''',(cell,json.dumps(point),activity,story,c,aid,DEAD))

def goods(db,c,aid,delta):
    a=row_actor(db,c,aid)
    if not a:return
    stock=json.loads(a['goods'])
    stock[EGG]=max(0,stock.get(EGG,0)+delta)
    if not stock[EGG]:stock.pop(EGG)
    db.execute('UPDATE fa_actor SET goods=? WHERE c=? AND id=?',(json.dumps(stock),c,aid))

def book(db,c,actor,quantity):
    db.execute('INSERT OR IGNORE INTO fa_manifest(c,actor,epoch) VALUES(?,?,?)',(c,actor,secrets.token_hex(8)))
    if quantity:
        db.execute('UPDATE fa_manifest SET credit=credit+?,debit=debit+? WHERE c=? AND actor=?',
                   (max(0,quantity),max(0,-quantity),c,actor))
        goods(db,c,actor,quantity)

def begin(world,db,c,minute,ctx):
    if ctx.get('shelter'):return
    checked=db.execute('INSERT INTO fa_market_clock VALUES(?,?) ON CONFLICT(c) DO UPDATE SET checked=excluded.checked WHERE excluded.checked>=checked+30',(c,minute)).rowcount
    if not checked:return
    choice=supply.choose(world,db,c,minute)
    if not choice:return
    _,courier,keeper,mine,legs,n=choice
    buyer=row_actor(db,c,keeper)
    base=supply.shelf(db,c,buyer)-json.loads(buyer['goods']).get(EGG,0)
    db.execute('INSERT OR IGNORE INTO fa_shelf VALUES(?,?,?)',(c,keeper,base))
    batch=secrets.token_hex(8)
    route_time=8+22*(len(legs)-1)
    db.execute('INSERT INTO fa_delivery VALUES(?,?,?,?,?,0,?,?,?,?,0,0,0,1,-1)',
               (c,batch,courier,keeper,json.dumps(legs),'collect',minute+8,minute+route_time+20,n))
    db.execute("DELETE FROM fa_news WHERE c=? AND thread='eggs'",(c,))
    db.execute('DELETE FROM fa_spill WHERE c=?',(c,))
    db.execute('DELETE FROM fa_spill_site WHERE c=?',(c,))
    place(db,c,courier,*legs[0][:2],'delivery','Collecting an order at '+mine+'.')
    note(db,c,'eggs',keeper,-1,minute,keeper,'',f'I ordered {n} small kwama eggs from {mine} for {legs[-1][0]}.')

def evidence(db,c,d,legs,leg,minute,ctx):
    aid=d['courier'];courier=row_actor(db,c,aid)
    detail=f"{courier['name']} was {legs[leg][2]} with the egg delivery."
    if leg==0:detail+=f" The next landmark on the agreed route is {legs[1][2]}. The eggs are for {legs[-1][0]}."
    elif leg==len(legs)-1:detail=f"{courier['name']} reached {legs[-1][0]}."
    else:
        if db.execute('SELECT 1 FROM fa_spill_site WHERE c=? AND batch=? AND leg=?',(c,d['batch'],leg)).fetchone():
            detail+=" The egg basket had come apart."
        detail+=f" The next stop on the agreed route is {legs[leg+1][2]}."
    note(db,c,'eggs',aid,leg,minute,aid,'',detail)
    for w in neighbors(db,c,*legs[leg][:2],ctx):
        if 'observed_at' in ctx and ctx['cell'].casefold()==legs[leg][0].casefold() and w['id'] not in ctx.get('courier_witnesses',()):continue
        if w['id']!=aid:note(db,c,'eggs',w['id'],leg,minute,w['id'],'',detail)

def can_arrive(db,c,who,leg,ctx):
    if 'observed_at' not in ctx:return True
    now=ctx['observed_at']
    sight=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                     (c,who,now-24,now+1)).fetchone()
    if sight:return sight[0].casefold()==leg[0].casefold() and math.dist(json.loads(sight[1]),leg[1])<220
    # If the player is waiting at the landmark the actor must actually appear there.
    return not (ctx['cell'].casefold()==leg[0].casefold() and ctx.get('player_pos') is not None
                and math.dist(ctx['player_pos'],leg[1])<1400)

def send_to(db,c,d,legs,i,minute):
    place(db,c,d['courier'],*legs[i][:2],'delivery','Taking eggs to '+legs[-1][0]+'. Next stop is '+legs[i][2]+'.')
    prev,target=legs[i-1],legs[i]
    travel=8 if not target[0].startswith('#') else min(36,max(12,round(8+math.dist(prev[1],target[1])/550)))
    db.execute("UPDATE fa_delivery SET phase='travel',due=? WHERE c=?",(minute+travel,c))

def arrive(db,c,d,legs,minute,ctx):
    leg=d['leg']+1
    courier=row_actor(db,c,d['courier'])
    damaged=(not db.execute('SELECT 1 FROM fa_spill WHERE c=? AND batch=?',(c,d['batch'])).fetchone()
             and supply.spill_risk(d['batch'],leg,legs,d['quantity'],json.loads(courier['needs'])[1],ctx.get('weather',0)))
    if damaged:
        db.execute('INSERT OR REPLACE INTO fa_spill VALUES(?,?,2)',(c,d['batch']))
        db.execute('INSERT OR REPLACE INTO fa_spill_site VALUES(?,?,?)',(c,d['batch'],leg))
    evidence(db,c,d,legs,leg,minute,ctx)
    db.execute('UPDATE fa_delivery SET leg=? WHERE c=?',(leg,c))
    if damaged:
        lost=min(2,d['quantity'])
        book(db,c,d['courier'],-lost)
        db.execute("UPDATE fa_delivery SET phase='repair',due=?,quantity=quantity-? WHERE c=?",(minute+105,lost,c))
        place(db,c,d['courier'],*legs[leg][:2],'delivery','Repairing the split egg basket '+legs[leg][2]+'.')
    elif leg==len(legs)-1:
        n=d['quantity'];keeper=row_actor(db,c,d['keeper'])
        price=min(keeper['purse'],n*2)
        book(db,c,d['courier'],-n);book(db,c,d['keeper'],n)
        db.execute('UPDATE fa_actor SET purse=purse-? WHERE c=? AND id=?',(price,c,d['keeper']))
        db.execute('UPDATE fa_actor SET purse=purse+? WHERE c=? AND id=?',(price,c,d['courier']))
        detail=f"The delivery reached {legs[-1][0]}. I received {n} small kwama eggs for {price} gold."
        note(db,c,'eggs',d['keeper'],leg+1,minute,d['keeper'],'',detail)
        hunger,fatigue,_=json.loads(courier['needs'])
        familiar=db.execute("""SELECT 1 FROM fa_social f JOIN fa_actor a ON a.c=f.c AND
            a.id=CASE WHEN f.a=? THEN f.b ELSE f.a END WHERE f.c=? AND (f.a=? OR f.b=?) AND f.affinity>=5
            AND a.location=? COLLATE NOCASE LIMIT 1""",(d['courier'],c,d['courier'],d['courier'],legs[-1][0])).fetchone()
        stay=75+fatigue*2+hunger//2+(90 if familiar else 0)
        db.execute("UPDATE fa_delivery SET phase='delivered',due=?,arrived=? WHERE c=?",(minute+stay,minute,c))
        place(db,c,d['courier'],*legs[-1][:2],'delivery',f'Delivered {n} eggs to {legs[-1][0]}.')

    elif ctx.get('shelter'):
        reason='bad weather' if ctx.get('weather_home') or ctx.get('weather') in (4,5,6,7,9) else 'nightfall'
        place(db,c,d['courier'],*legs[leg][:2],'delivery','Waiting out '+reason+' '+legs[leg][2]+'.')
        db.execute("UPDATE fa_delivery SET phase='shelter',due=? WHERE c=?",(minute+8,c))
    else:send_to(db,c,d,legs,leg+1,minute)

def progress(world,db,c,minute,ctx):
    d=dispatch(db,c)
    if not d:
        if world.supply_lanes:begin(world,db,c,minute,ctx)
        return
    legs=json.loads(d['route']);phase=d['phase'];leg=d['leg'];aid=d['courier']
    who=row_actor(db,c,aid);keeper=row_actor(db,c,d['keeper'])
    if not who or who['guard'] or who['due']==DEAD or not keeper or keeper['due']==DEAD:
        erase(db,c,aid);return
    base=world.catalog.people.get(aid,{})
    if phase in ('collect','travel','repair','shelter') and not base.get('available_for_work',True):
        # A changed load order can restore a vanilla assignment after the job was saved.
        if phase!='collect':
            book(db,c,aid,-d['quantity'])
            db.execute('UPDATE fa_mine_stock SET stock=min(48,stock+?) WHERE c=? AND mine=?',
                       (d['quantity'],c,legs[0][2].removeprefix('outside ')))
        detail='The carrier had another duty. The order for '+legs[-1][0]+' still needs someone to take it.'
        note(db,c,'eggs',d['keeper'],len(legs)+1,minute,d['keeper'],'',detail)
        db.execute("UPDATE fa_news SET thread=? WHERE c=? AND thread='eggs'",('eggs:'+d['batch'],c))
        db.execute("UPDATE fa_actor SET due=0,activity='home',story='Returned to other duties.' WHERE c=? AND id=?",(c,aid))
        db.execute('DELETE FROM fa_delivery WHERE c=?',(c,))
        return
    at_counter=False
    if phase=='travel' and leg+1==len(legs)-1:
        # The publican can leave the counter. Walk to the person who will accept the cargo.
        room,stand,_=legs[-1]
        receiver=position(db,c,keeper,ctx)
        carrier=position(db,c,who,ctx) if 'observed_at' in ctx else None
        at_counter=bool(carrier and receiver and carrier[0].casefold()==receiver[0].casefold()==room.casefold()
                        and abs(carrier[1][2]-receiver[1][2])<96 and math.dist(carrier[1],receiver[1])<=260)
        if at_counter:
            # The two actors can meet across the counter before reaching a previous walking target.
            legs[-1]=[room,carrier[1],'inside '+room+' near '+keeper['name']]
            db.execute('UPDATE fa_delivery SET route=? WHERE c=?',(json.dumps(legs),c))
        elif receiver and receiver[0].casefold()==room.casefold() and math.dist(stand,receiver[1])>220:
            dest=receiver[1]
            distance=max(1,math.dist(stand[:2],dest[:2]))
            approach=[dest[i]+(stand[i]-dest[i])*min(1,65/distance) for i in (0,1)]+[dest[2]]
            legs[-1]=[room,approach,'inside '+room+' near '+keeper['name']]
            db.execute('UPDATE fa_delivery SET route=? WHERE c=?',(json.dumps(legs),c))
            place(db,c,aid,room,approach,'delivery','Taking the egg basket to '+keeper['name']+' inside '+room+'.')
    if phase=='repair' and 'observed_at' in ctx and can_arrive(db,c,aid,legs[leg],ctx):
        evidence(db,c,d,legs,leg,minute,ctx)
    if phase not in ('delivered','return') and minute>=d['promised'] and d['announced']<0:
        note(db,c,'eggs',d['keeper'],0,minute,d['keeper'],'',f'The eggs from {legs[0][2].removeprefix("outside ")} are overdue at {legs[-1][0]}. Their agreed route goes {legs[1][2]}.')
        db.execute('UPDATE fa_delivery SET announced=0 WHERE c=?',(c,))
    track(db,c,d,legs,ctx)
    physically_reached=(phase=='travel' and 'observed_at' in ctx and db.execute(
        'SELECT 1 FROM fa_observation WHERE c=? AND id=? AND seen=?',(c,aid,ctx['observed_at'])).fetchone()
        and can_arrive(db,c,aid,legs[leg+1],ctx))
    if d['due']>minute and not (physically_reached or at_counter):return
    if phase in ('collect','return'):
        if not can_arrive(db,c,aid,legs[0],ctx):return
        if phase=='return':
            db.execute("UPDATE fa_actor SET due=?,activity='home',story='Back from a delivery.' WHERE c=? AND id=?",(minute,c,aid))
            db.execute("UPDATE fa_news SET thread=? WHERE c=? AND thread='eggs'",('eggs:'+d['batch'],c))
            db.execute('DELETE FROM fa_delivery WHERE c=?',(c,))
            return
        mine=legs[0][2].removeprefix('outside ')
        stock=db.execute('SELECT stock FROM fa_mine_stock WHERE c=? AND mine=?',(c,mine)).fetchone()
        n=min(d['quantity'] or 12,supply.demand(db,c,keeper),stock[0] if stock else 12)
        if n<3:
            db.execute("UPDATE fa_actor SET due=?,activity='home',story='The order fell through.' WHERE c=? AND id=?",(minute,c,aid))
            db.execute('DELETE FROM fa_delivery WHERE c=?',(c,))
            db.execute("DELETE FROM fa_news WHERE c=? AND thread='eggs'",(c,))
            return
        db.execute('UPDATE fa_mine_stock SET stock=stock-? WHERE c=? AND mine=?',(n,c,mine))
        evidence(db,c,d,legs,0,minute,ctx)
        book(db,c,aid,n)
        db.execute('UPDATE fa_delivery SET quantity=? WHERE c=?',(n,c))
        send_to(db,c,d,legs,1,minute)
    elif phase in ('repair','shelter'):
        if not ctx.get('shelter'):send_to(db,c,d,legs,leg+1,minute)
    elif phase=='travel':
        target=legs[leg+1]
        if not can_arrive(db,c,aid,target,ctx):return
        if leg+1==len(legs)-1:
            at=position(db,c,keeper,ctx)
            if not at or at[0].casefold()!=target[0].casefold() or math.dist(at[1],target[1])>420:return
        arrive(db,c,d,legs,minute,ctx)
    elif phase=='delivered':
        if ctx.get('shelter'):
            db.execute('UPDATE fa_delivery SET due=? WHERE c=?',(minute+15,c))
            return
        detail=f"{who['name']} finished the delivery and left {legs[-1][0]} to return to {legs[0][2].removeprefix('outside ')}."
        for witness in neighbors(db,c,*legs[-1][:2],ctx):
            if ('observed_at' not in ctx or ctx['cell'].casefold()!=legs[-1][0].casefold()
                or witness['id'] in ctx.get('courier_witnesses',())):
                note(db,c,'eggs',witness['id'],len(legs)+1,minute,witness['id'],'',detail)
        db.execute("UPDATE fa_delivery SET phase='return',due=? WHERE c=?",(minute+150,c))
        place(db,c,aid,*legs[0][:2],'delivery','Returning to '+legs[0][2].removeprefix('outside ')+'.')

def account_losses(db,c,losses):
    if not isinstance(losses,dict) or len(losses)>2:return
    d=dispatch(db,c)
    for epoch,reported in losses.items():
        m=record(db,'SELECT * FROM fa_manifest WHERE c=? AND epoch=?',(c,epoch))
        if not m or type(reported)!=int:continue
        delta=min(reported-m['lost'],m['credit']-m['debit']-m['lost'])
        if delta<=0:continue
        db.execute('UPDATE fa_manifest SET lost=lost+? WHERE c=? AND epoch=?',(delta,c,epoch))
        goods(db,c,m['actor'],-delta)
        if d and m['actor']==d['courier'] and d['phase'] in ('travel','repair'):
            db.execute('UPDATE fa_delivery SET quantity=max(0,quantity-?) WHERE c=?',(delta,c))

def track(db,c,d,legs,ctx):
    if 'observed_at' not in ctx or d['phase']!='travel':return
    seen=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id=? AND seen=?',(c,d['courier'],ctx['observed_at'])).fetchone()
    if not seen:return
    point=json.loads(seen[1]);cell=seen[0];k=d['leg'];here,there=legs[k:k+2]
    if cell==there[0] and not there[0].startswith('#'):along=1.0
    elif cell.startswith('#') and here[0].startswith('#') and there[0].startswith('#'):
        vector=[b-a for a,b in zip(here[1][:2],there[1][:2])]
        along=sum((p-a)*v for p,a,v in zip(point,here[1],vector))/max(1,sum(v*v for v in vector))
        if not 0<=along<=1.05:return
    elif cell==here[0]:along=0
    else:return
    db.execute("""INSERT INTO fa_route_fix VALUES(?,?,?,?,?,?) ON CONFLICT(c) DO UPDATE SET
        batch=excluded.batch,leg=excluded.leg,cell=excluded.cell,pos=excluded.pos,along=excluded.along
        WHERE excluded.batch!=batch OR excluded.leg!=leg OR excluded.along>=along""",
        (c,d['batch'],k,cell,seen[1],along))

def direction(db,c,d,cell,present,now=None):
    legs=json.loads(d['route']);k=d['leg']
    # A seeker entering the last confirmed cell can encounter the courier before its next arrival.
    if d['phase']=='travel' and d['courier'] not in present:
        if now is not None and db.execute('SELECT 1 FROM fa_observation WHERE c=? AND id=? AND cell=? COLLATE NOCASE AND seen BETWEEN ? AND ?',
            (c,d['courier'],cell,now-24,now+1)).fetchone():return None
        last=db.execute('SELECT cell,pos FROM fa_route_fix WHERE c=? AND batch=? AND leg=?',(c,d['batch'],k)).fetchone()
        if last:return (last[0],json.loads(last[1])) if cell.casefold()==last[0].casefold() else None
        if cell.casefold()==legs[k][0].casefold():return legs[k][:2]
    return None

def camp_wire(db,c,cell,player=None):
    return fieldwork.trail(db,c,cell,player)

def wire(db,c,d,cell,visible,player=None):
    out=[]
    carrier=d['courier'] if d else ''
    buyer=d['keeper'] if d else ''
    holders=[carrier,buyer]
    if buyer not in visible:
        for aid in visible:
            if aid!=carrier and db.execute('SELECT 1 FROM fa_manifest WHERE c=? AND actor=?',(c,aid)).fetchone():
                holders[1]=aid
                break
    for i,aid in enumerate(holders):
        if not aid:continue
        m=record(db,'SELECT * FROM fa_manifest WHERE c=? AND actor=?',(c,aid))
        if m:out.append(f"E {i} {aid.encode().hex()} {m['epoch']} {m['credit']} {m['debit']} {m['lost']}")
    if not d:return out+camp_wire(db,c,cell,player)
    legs=json.loads(d['route'])
    site=db.execute('SELECT leg FROM fa_spill_site WHERE c=? AND batch=?',(c,d['batch'])).fetchone()
    k=site[0] if site else 1
    if (d['leg']>=k and d['phase']!='return' and cell==legs[k][0] and db.execute(
        'SELECT 1 FROM fa_spill WHERE c=? AND batch=?',(c,d['batch'])).fetchone()):
        x,y,z=legs[k][1]
        dx,dy=legs[k-1][1][0]-x,legs[k-1][1][1]-y
        length=max(1,math.hypot(dx,dy))
        # Keep the debris on the approach side of the entrance, clear of its stone canopy.
        x+=(65*dx+16*dy)/length
        y+=(65*dy-16*dx)/length
        out.append(f"T {d['batch']} {cell.encode().hex()} {x:.2f} {y:.2f} {z:.2f}")
    else:out.extend(camp_wire(db,c,cell,player))
    if d['helped']==1 and visible.get(d['courier']) and d['phase'] in ('travel','repair','delivered'):
        k=d['leg']
        if cell.casefold()==legs[k][0].casefold():
            mask=d['accompanied'] | (1<<k)
            db.execute('UPDATE fa_delivery SET accompanied=? WHERE c=?',(mask,c))
            if d['phase']=='delivered' and mask & ((1<<k)-1) and db.execute(
                'UPDATE fa_delivery SET helped=2 WHERE c=? AND helped=1',(c,)).rowcount:
                db.execute('INSERT INTO fa_pay VALUES(?,?,12) ON CONFLICT(c) DO UPDATE SET total=min(100000000,total+12)',(c,secrets.token_hex(8)))
                db.execute('INSERT INTO fa_kept VALUES(?,?,1) ON CONFLICT(c,actor) DO UPDATE SET kept=kept+1',(c,d['courier']))
    return out

def spread(db,c,minute,ctx):
    # One local conversation per knowledge holder per game-time bucket. A new town learns through a traveler.
    known=db.execute('SELECT * FROM fa_news WHERE c=? ORDER BY thread,actor',(c,)).fetchall()
    if not known:return
    start=(minute//5*4)%len(known)
    for n in (known[start:]+known[:start])[:4]:
        a=row_actor(db,c,n['actor'])
        if not a or a['due']==DEAD:continue
        at=position(db,c,a,ctx)
        if not at:continue
        for other in neighbors(db,c,*at,ctx,radius=380):
            if other['id']!=a['id']:
                note(db,c,n['thread'],other['id'],n['leg'],n['minute'],n['source'],a['id'],n['detail'])
    db.execute('DELETE FROM fa_news WHERE rowid IN (SELECT rowid FROM fa_news WHERE c=? ORDER BY minute DESC,rowid LIMIT -1 OFFSET 192)',(c,))

def learned(db,c,aid,topic='eggs'):
    return record(db,'''SELECT n.*,s.name AS witness,v.name AS teller FROM fa_news n
        JOIN fa_actor s ON s.c=n.c AND s.id=n.source LEFT JOIN fa_actor v ON v.c=n.c AND v.id=n.via
        WHERE n.c=? AND n.thread=? AND n.actor=?''',(c,topic,aid))

def latest_topic(db,c,aid):
    row=db.execute("SELECT thread FROM fa_news WHERE c=? AND actor=? ORDER BY minute DESC,leg DESC,thread LIMIT 1",(c,aid)).fetchone()
    return row[0] if row else None

def tell(db,c,aid,topic='eggs',source=False):
    if topic is None:return ''
    n=learned(db,c,aid,topic)
    if not n:return ''
    if n['via']:
        origin=f"{n['teller']} told me." if n['via']==n['source'] else f"{n['teller']} told me. The original witness was {n['witness']}." 
        if not topic.startswith('eggs'):return f"{origin} {n['witness']} said, “{n['detail']}”"
        detail=n['detail'].replace('I ordered','The publican ordered').replace('I received','the publican received').replace('I have another','The publican has another')
        return origin+' '+detail
    if source:return 'I was there myself. '+n['detail']
    return n['detail']

def erase(db,c,actor):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_delivery'").fetchone():return
    d=dispatch(db,c)
    if d and actor in (d['courier'],d['keeper']):
        db.execute("DELETE FROM fa_news WHERE c=? AND thread='eggs'",(c,))
        for a in {actor,d['courier']}:
            m=record(db,'SELECT * FROM fa_manifest WHERE c=? AND actor=?',(c,a))
            if m:
                goods(db,c,a,-max(0,m['credit']-m['debit']-m['lost']))
                db.execute('DELETE FROM fa_manifest WHERE c=? AND actor=?',(c,a))
        db.execute('DELETE FROM fa_spill WHERE c=?',(c,))
        db.execute('DELETE FROM fa_route_fix WHERE c=?',(c,))
        db.execute('DELETE FROM fa_delivery WHERE c=?',(c,))
        db.execute("UPDATE fa_actor SET due=0,activity='home',story='The delivery has ended.' WHERE c=? AND id=? AND activity='delivery' AND due!=?",(c,d['courier'],DEAD))
    db.execute('DELETE FROM fa_manifest WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_shelf WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_news WHERE c=? AND (actor=? OR source=? OR via=?)',(c,actor,actor,actor))
    db.execute('DELETE FROM fa_camp WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_halt WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_told WHERE c=?',(c,))
    for r in db.execute('SELECT actor FROM fa_inquiry WHERE c=? AND (actor=? OR other=?)',(c,actor,actor)).fetchall():
        end_inquiry(db,c,r[0],'The search has ended.')
    db.execute('DELETE FROM fa_outreach WHERE c=? AND (leader=? OR contact=?)',(c,actor,actor))
    for table in ('fa_contact','fa_lead'):
        db.execute(f'DELETE FROM {table} WHERE c=? AND actor=?',(c,actor))
    for table in fieldwork.TABLES:
        db.execute(f'DELETE FROM {table} WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_regular WHERE c=? AND actor=?',(c,actor))
    db.execute('DELETE FROM fa_kept WHERE c=? AND actor=?',(c,actor))
    cancel_supper(db,c,actor)

def regular(db,c,actor,cell,day,catalog):
    if catalog.places.get(cell.casefold(),{}).get('kind')!='tavern':return
    db.execute('''INSERT INTO fa_regular VALUES(?,?,?,1,?) ON CONFLICT(c,actor,venue)
        DO UPDATE SET visits=min(999,visits+1),lastday=excluded.lastday WHERE lastday<excluded.lastday''',(c,actor,cell,day))

def cancel_supper(db,c,actor):
    s=record(db,'SELECT * FROM fa_supper WHERE c=? AND (a=? OR b=?)',(c,actor,actor))
    if not s:return
    db.execute("UPDATE fa_actor SET due=0,activity='social' WHERE c=? AND id IN (?,?) AND activity='supper' AND due!=?",(c,s['a'],s['b'],DEAD))
    db.execute('DELETE FROM fa_supper WHERE c=?',(c,))

def start_inquiry(db,c,seeker,other,cell,point,why,minute,story):
    if db.execute('SELECT count(*) FROM fa_inquiry WHERE c=?',(c,)).fetchone()[0]>=4:return False
    if not db.execute('INSERT OR IGNORE INTO fa_inquiry VALUES(?,?,?,?,?,?,?,?)',
                      (c,seeker,other,cell,json.dumps(point),why,minute+20,minute+160)).rowcount:return False
    place(db,c,seeker,cell,point,'inquiry',story)
    return True

def end_inquiry(db,c,actor,story):
    db.execute("UPDATE fa_actor SET activity='social',story=?,due=0,step=step+1 WHERE c=? AND id=? AND activity='inquiry' AND due!=?",(story,c,actor,DEAD))
    db.execute('DELETE FROM fa_inquiry WHERE c=? AND actor=?',(c,actor))

def leave_word(db,c,actor,where,topic,minute,words,ctx):
    note(db,c,topic,actor,minute,minute,actor,'',words)
    for hearer in neighbors(db,c,*where,ctx,radius=320):
        if hearer['id']!=actor:note(db,c,topic,hearer['id'],minute,minute,actor,actor,words)

def inquiries(db,c,minute,ctx):
    for q in db.execute('SELECT * FROM fa_inquiry WHERE c=?',(c,)).fetchall():
        a=row_actor(db,c,q['actor']);b=row_actor(db,c,q['other'])
        if not a or not b or a['guard'] or a['due']==DEAD or b['due']==DEAD or a['activity']!='inquiry' or ctx.get('shelter'):
            end_inquiry(db,c,q['actor'],'Called off the search.');continue
        if minute<q['at']:continue
        where=position(db,c,a,ctx);other=position(db,c,b,ctx)
        reached=where and where[0].casefold()==q['goal'].casefold() and math.dist(where[1],json.loads(q['point']))<420
        together=where and other and where[0].casefold()==other[0].casefold() and math.dist(where[1],other[1])<275
        if together:
            detail=f"I found {b['name']} during my search."
            if q['reason']=='courier':
                d=dispatch(db,c)
                if d and d['courier']==b['id'] and d['phase']=='repair':
                    db.execute('UPDATE fa_delivery SET due=min(due,?) WHERE c=?',(minute+5,c))
                    detail+=" I helped tie up the damaged basket."
            leave_word(db,c,a['id'],where,'inquiry',minute,detail,ctx)
            note(db,c,'inquiry',b['id'],minute,minute,b['id'],'',f"{a['name']} came to look for me.")
        elif minute>=q['expires'] or (reached and minute>=q['at']+40):
            detail=f"I haven't managed to find {b['name']}."
            if where:leave_word(db,c,a['id'],where,'inquiry',minute,detail,ctx)
        else:continue
        end_inquiry(db,c,a['id'],detail)

def check_late_order(db,c,minute,ctx):
    d=dispatch(db,c)
    if not d or d['announced']!=0 or minute<d['promised']+25 or d['phase'] not in ('travel','shelter','repair') or ctx.get('shelter'):return
    if db.execute('SELECT 1 FROM fa_aid WHERE c=? AND batch=?',(c,d['batch'])).fetchone():return
    keeper=row_actor(db,c,d['keeper']);here=position(db,c,keeper,ctx)
    if not here or here[0].casefold()!=keeper['origin'].casefold():return
    legs=json.loads(d['route'])
    for a in neighbors(db,c,*here,ctx,radius=380):
        if a['guard'] or a['id'] in (d['courier'],d['keeper']) or a['activity'] in ('delivery','forage','supper','inquiry','trail','search'):continue
        if max(json.loads(a['needs'])[:2])>75 or a['personality']<40:continue
        if db.execute('SELECT 1 FROM fa_cast WHERE c=? AND actor=? AND active=1 UNION ALL SELECT 1 FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',(c,a['id'],c,a['id'],a['id'])).fetchone():continue
        heard=learned(db,c,a['id'])
        k=min(max(1,heard['leg'] if heard else 1),len(legs)-2)
        words=f"I offered to check {legs[k][2]} for the overdue eggs."
        if start_inquiry(db,c,a['id'],d['courier'],*legs[k][:2],'courier',minute,words):
            leave_word(db,c,a['id'],here,'inquiry',minute,words,ctx)
            db.execute('INSERT OR REPLACE INTO fa_aid VALUES(?,?)',(c,d['batch']))
            break

def meal(world,db,c,minute,ctx):
    s=record(db,'SELECT * FROM fa_supper WHERE c=?',(c,))
    if not s:
        hour=ctx.get('hour',minute%1440/60)
        if not 10<=hour<20 or ctx.get('shelter'):return
        day=minute//1440
        if db.execute('SELECT 1 FROM fa_supper_time WHERE c=? AND day=?',(c,day)).fetchone():return
        candidates=db.execute("""SELECT x.actor AS a,y.actor AS b,x.venue,f.affinity,p.needs AS first_needs,q.needs AS other_needs
            FROM fa_regular x JOIN fa_regular y ON x.c=y.c AND x.venue=y.venue AND x.actor<y.actor
            JOIN fa_social f ON f.c=x.c AND f.a=x.actor AND f.b=y.actor
            JOIN fa_actor p ON p.c=x.c AND p.id=x.actor JOIN fa_actor q ON q.c=x.c AND q.id=y.actor
            WHERE x.c=? AND f.affinity>=5 AND p.guard=0 AND q.guard=0 AND p.due!=? AND q.due!=?
            AND x.visits>=2 AND y.visits>=2 AND NOT EXISTS(SELECT 1 FROM fa_delivery d WHERE d.c=x.c AND d.courier IN (x.actor,y.actor))
            ORDER BY min(x.visits,y.visits) DESC,f.affinity DESC,x.actor LIMIT 12""",(c,DEAD,DEAD)).fetchall()
        offers=[]
        for pair in candidates:
            needs=[json.loads(pair[k]) for k in ('first_needs','other_needs')]
            if max(n[1] for n in needs)>85:continue
            appetite=sum(n[0]+n[2] for n in needs)/4
            interest=appetite+min(25,pair['affinity'])+18*supply.fraction(c,day,pair['a'],pair['b'],pair['venue'])
            if interest>=55:offers.append((interest,pair))
        if offers:
            _,r=max(offers,key=lambda v:v[0])
            # Hungrier residents meet earlier. Friends have to find a time both can still make.
            hunger=max(json.loads(r[k])[0] for k in ('first_needs','other_needs'))
            target=round((16*60+180*(1-hunger/100)+45*supply.fraction(day,r['a'],r['b']))/15)*15
            target=max(target,int(hour*60)+45)
            if target>=int(ctx.get('night_start',23))*60 and ctx.get('night_start',23)>=12:return
            at=minute+target-int(hour*60)
            db.execute("INSERT INTO fa_supper VALUES(?,?,?,?,?,'promised')",(c,r['a'],r['b'],r['venue'],at))
            db.execute('INSERT OR REPLACE INTO fa_supper_time VALUES(?,?,?)',(c,day,target))
        return
    if minute>s['at']+90:
        cancel_supper(db,c,s['a']);return
    if minute<s['at']-35:return
    site=world.catalog.places.get(s['venue'].casefold())
    if not site:return
    members=[row_actor(db,c,aid) for aid in (s['a'],s['b'])]
    if any(not a or a['due']==DEAD for a in members):
        cancel_supper(db,c,s['a']);return
    attended=[]
    for i,a in enumerate(members):
        tied=db.execute('''SELECT 1 FROM fa_cast WHERE c=? AND actor=? AND active=1
            UNION ALL SELECT 1 FROM fa_trip WHERE c=? AND (leader=? OR partner=?)''',(c,a['id'],c,a['id'],a['id'])).fetchone()
        if tied or a['guard'] or a['activity'] in ('delivery','forage','inquiry') or ctx.get('shelter'):continue
        if a['activity']!='supper':
            point=list(site['pos']);point[0]+=i*55
            place(db,c,a['id'],s['venue'],point,'supper','Meeting '+members[1-i]['name']+' for supper at '+s['venue']+'.')
        at=position(db,c,row_actor(db,c,a['id']),ctx)
        if at and at[0].casefold()==s['venue'].casefold():attended.append((a,at))
    if len(attended)==2 and math.dist(attended[0][1][1],attended[1][1][1])<=450 and s['phase']!='met':
        for a in members:
            note(db,c,'supper',a['id'],s['at'],minute,a['id'],'',f"{members[0]['name']} and {members[1]['name']} met for supper at {s['venue']}.")
        db.execute("UPDATE fa_supper SET phase='met' WHERE c=?",(c,))
    elif minute>s['at']+35 and len(attended)==1 and s['phase']=='promised':
        a=attended[0][0];other=members[1] if a['id']==members[0]['id'] else members[0]
        note(db,c,'supper',a['id'],s['at']-1,minute,a['id'],'',f"I kept a seat for {other['name']} at {s['venue']}. They hadn't arrived when I looked.")
        db.execute("UPDATE fa_supper SET phase='waiting' WHERE c=?",(c,))

    elif minute>s['at']+50 and len(attended)==1 and s['phase']=='waiting' and not ctx.get('shelter'):
        a,where=attended[0];other=members[1] if a['id']==members[0]['id'] else members[0]
        bond=db.execute('SELECT affinity FROM fa_social WHERE c=? AND a=? AND b=?',(c,*sorted((a['id'],other['id'])))).fetchone()
        if not bond or bond[0]<8:return
        # Friends can know a home or workplace. The missing person's live coordinates are private.
        house=world.catalog.houses.get(other['id'])
        cell,point=(house['cell'],house['pos']) if house else (other['origin'],json.loads(other['basepos']))
        if cell.casefold()==s['venue'].casefold():return
        place_name=world.catalog.places.get(cell.casefold(),{}).get('name',cell)
        words=f"I waited for {other['name']} at {s['venue']}. I'm going to look for them at {place_name}."
        if start_inquiry(db,c,a['id'],other['id'],cell,point,'friend',minute,words):
            leave_word(db,c,a['id'],where,'inquiry',minute,words,ctx)
            cancel_supper(db,c,a['id'])

def seatmate(db,c,aid,cell):
    s=db.execute("SELECT CASE WHEN a=? THEN b ELSE a END FROM fa_supper WHERE c=? AND (a=? OR b=?) AND venue=? COLLATE NOCASE",(aid,c,aid,aid,cell)).fetchone()
    if s:return s[0],10
    r=db.execute('''SELECT p.id,f.affinity FROM fa_social f JOIN fa_actor p ON p.c=f.c AND
        p.id=CASE WHEN f.a=? THEN f.b ELSE f.a END WHERE f.c=? AND (f.a=? OR f.b=?) AND abs(f.affinity)>=5
        AND p.location=? COLLATE NOCASE AND p.due!=? ORDER BY abs(f.affinity) DESC LIMIT 1''',(aid,c,aid,aid,cell,DEAD)).fetchone()
    return tuple(r) if r else None

def reminder(db,c,aid):
    s=record(db,'SELECT * FROM fa_supper WHERE c=? AND (a=? OR b=?)',(c,aid,aid))
    if not s:return ''
    other=row_actor(db,c,s['a'] if s['b']==aid else s['b'])
    if not other:return ''
    if s['phase']=='met':return f"I met {other['name']} for supper at {s['venue']}."
    time=db.execute('SELECT local_minute FROM fa_supper_time WHERE c=?',(c,)).fetchone()
    target=time[0] if time else 18*60
    return f"I promised to meet {other['name']} at {s['venue']} at {target//60%12 or 12}:{target%60:02d} {'p.m.' if target>=720 else 'a.m.'}"

def accepts_invitation(db,c,actor,text,previous,now):
    if not re.fullmatch(r"(?:yes(?: please)?|sure|i['’]m in|count me in|deal|i['’]ll come(?: along)?|sounds good)[.! ]*",text.strip(),re.I):return None
    # With delivery receipts a queued or expired remark is never evidence of
    # an offer. The exact confirmed trip is handled by openings.response.
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_opening'").fetchone() and db.execute(
            """SELECT 1 FROM fa_opening WHERE c=? AND id=? AND trip!=''
            UNION ALL SELECT 1 FROM fa_pending_line WHERE c=? AND id=? AND trip!=''""",
            (c,actor,c,actor)).fetchone():
        return None
    if previous and any(s in previous.casefold() for s in ('could use another pair of eyes','another pair of hands','your share would be')):
        return 'join'
    offered=db.execute("SELECT line FROM fa_line WHERE c=? AND id=? AND stamp BETWEEN ? AND ? ORDER BY n DESC LIMIT 1",(c,actor,now-180,now+1)).fetchone()
    if offered and ('Your share would be' in offered[0] or 'Can you spare a moment?' in offered[0]):return 'join'
    return None

def question(text):
    if re.search(r"\b(?:leave|left|bring|brought|have) (?:any |a |me a |me any )?(?:word|messages?)\b|\bmessages? for me\b",text,re.I):return 'message'
    if re.search(r"\b(?:are you looking for|who are you (?:looking|searching) for)\b",text,re.I):return 'looking' 
    if re.search(r"\b(?:how many (?:small |kwama )*eggs|eggs (?:left|in stock|on hand))\b",text,re.I):return 'stock'
    if re.search(r"\b(how do you know|who (?:told|saw)|did you see|firsthand|who was your source)\b",text,re.I):return 'source'
    if re.search(r"\b(appointments?|your plans for supper|meeting for supper|expecting anyone|waiting for anyone)\b",text,re.I):return 'appointment'
    if (re.search(r"\b(?:delivery|courier|shipment|egg mine|(?:split|broken|the) basket)\b",text,re.I)
        or re.search(r"\b(?:eggs? (?:arrive|due|late|missing|come|reach)|(?:late|missing|overdue) eggs?)\b",text,re.I)):
        if re.search(r"\b(help|join|escort|fix|mend|repair|take me|come along)\b",text,re.I):return 'help'
        return 'eggs'
    if re.search(r"\b(any news|local news|any rumors?|any rumours?|heard anything|anything happen(?:ing|ed)?)\b",text,re.I):return 'news'
    return None

def chat(db,identity,kind,previous=''):
    c,aid=identity
    if kind in ('appointment','looking'):
        q=db.execute('SELECT story FROM fa_actor WHERE c=? AND id=? AND activity=\'inquiry\'',(c,aid)).fetchone()
        if q:return q[0]
        if kind=='looking':return "I’m not out looking for anyone."
    if kind=='appointment':return reminder(db,c,aid) or "I haven't arranged to meet anyone for supper."
    d=dispatch(db,c)
    legs=json.loads(d['route']) if d else []
    buyer=legs[-1][0] if legs else ''
    mine=legs[0][2].removeprefix('outside ') if legs else ''
    person=row_actor(db,c,aid)
    if not person:return "I haven't heard anything about that."
    if kind=='leave' and d and aid==d['courier']:
        db.execute('UPDATE fa_delivery SET helped=0,accompanied=0 WHERE c=?',(c,))
        return 'Safe travels. I can finish the delivery myself.'
    if kind=='stock' and d and aid in (d['keeper'],d['courier']):
        stock=json.loads(person['goods']).get(EGG,0)
        return f"I have {stock} small kwama eggs from the {mine} order."
    if kind=='help' and d and aid==d['courier']:
        if d['helped']==2:return 'Thank you for seeing those eggs through. You earned your share.'
        if d['phase'] not in ('travel','repair'):return "The carting is done for now." if d['phase']=='delivered' else "I'm still waiting to collect the order."
        if d['phase']=='repair':
            clock=db.execute('SELECT clock FROM fa_world WHERE c=?',(c,)).fetchone()[0]
            db.execute('UPDATE fa_delivery SET due=min(due,?) WHERE c=?',(clock+4,c))
        db.execute('UPDATE fa_delivery SET helped=1 WHERE c=?',(c,))
        return f"Help me tie this basket and walk with me to {buyer}. Twelve gold when the eggs arrive." if d['phase']=='repair' else f"Walk with me to {buyer}. Twelve gold if you see the load along the road."
    if d and aid==d['courier'] and kind not in ('source','appointment','message','news'):
        legs=json.loads(d['route'])
        if d['phase']=='delivered':return f"I delivered {d['quantity']} small kwama eggs to {buyer}. The publican can tell you what arrived."
        if d['phase']=='shelter':return person['story']+f' The eggs are still with me. I will carry on to {buyer} when conditions allow.'
        if d['phase']=='return':return f'I finished the last delivery. I am returning to {mine}.'
        if d['phase']=='repair':return f"My basket split on the way to {buyer}. I can mend it, but another pair of hands would save time."
        if d['phase']=='travel':return f"I last passed {legs[d['leg']][2]}. My next stop is {legs[d['leg']+1][2]}."
        return f'I have an order to collect at {mine}.'
    topics=[v[0] for v in db.execute('SELECT thread FROM fa_news WHERE c=? AND actor=? ORDER BY minute DESC,leg DESC',(c,aid))]
    if kind=='source':
        exact=db.execute('SELECT source FROM fa_told WHERE c=? AND actor=? AND answer=?',(c,aid,previous)).fetchone()
        if exact:return exact[0]
    if kind=='source' and previous:
        topics.sort(key=lambda topic:0 if (n:=learned(db,c,aid,topic)) and n['detail'][:25].casefold() in previous.casefold() else 1)
    if kind=='message':topics=[t for t in topics if t in ('invitation','inquiry')]
    if kind in ('eggs','help'):topics=['eggs']+[t for t in topics if t.startswith('eggs:')]
    for topic in topics:
        line=tell(db,c,aid,topic,kind=='source')
        if line:
            if topic.startswith('eggs:'):line+=' That was on an earlier run.'
            if topic=='eggs' and d and d['phase']=='return':line+=" That was the previous delivery."
            elif topic=='eggs' and d and d['phase']=='delivered' and learned(db,c,aid,topic)['leg']<len(json.loads(d['route']))-1:
                line+=f" That was earlier. Ask at {buyer} for later word."
            source=tell(db,c,aid,topic,True)
            db.execute('INSERT OR REPLACE INTO fa_told VALUES(?,?,?,?)',(c,aid,line,source))
            db.execute('DELETE FROM fa_told WHERE rowid IN (SELECT rowid FROM fa_told ORDER BY rowid DESC LIMIT -1 OFFSET 512)')
            return line
    if kind=='message':return "No one has left word with me."
    return "I haven't had word of that delivery." if kind in ('eggs','help') else "I've no firsthand news about that."

def ambient(db,c,p,now):
    if p['activity']=='inquiry':return p['story']
    if p['activity']=='supper':return reminder(db,c,p['id'])
    d=dispatch(db,c)
    if d and p['id']==d['keeper'] and d['announced']==0 and d['phase'] in ('repair','travel'):
        legs=json.loads(d['route'])
        return f"My order of eggs from {legs[0][2].removeprefix('outside ')} is late. Have you heard from the carrier?"
    if d and p['id']==d['courier'] and d['phase']=='repair':return f"Blast this basket strap. Those eggs are due at {json.loads(d['route'])[-1][0]}. Can you spare a moment?"
    trip=record(db,'SELECT partner,site,wage,joined,earned FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',(c,p['id'],p['id']))
    if trip and not trip['joined'] and not trip['earned']:
        kept=db.execute('SELECT kept FROM fa_kept WHERE c=? AND actor=?',(c,p['id'])).fetchone()
        opening="You kept your word last time." if kept else "Have you time for a little exploring?"
        company="us" if trip['partner'] else "me"
        invitation=db.execute('SELECT o.lead,o.place,t.leg FROM fa_outreach o JOIN fa_trip t ON o.c=t.c AND o.leader=t.leader WHERE o.c=? AND (t.leader=? OR t.partner=?)',(c,p['id'],p['id'])).fetchone()
        if invitation and invitation['leg']==0:
            opening="I came looking for you. "+("Last time we found "+invitation['lead']+" there." if invitation['lead'] else "We could use your help again.")
        return f"{opening} Come with {company} to {trip['site']}. Your share would be {trip['wage']} gold."
    return ''

def sell_meal(db,c,minute,ctx):
    candidates=db.execute('''SELECT a.* FROM fa_manifest m JOIN fa_actor a ON a.c=m.c AND a.id=m.actor
        WHERE a.c=? AND lower(a.job)='publican' AND a.due!=? AND m.credit>m.debit+m.lost ORDER BY a.id''',(c,DEAD)).fetchall()
    if not candidates:return
    keeper=candidates[(minute//90)%len(candidates)]
    if json.loads(keeper['goods']).get(EGG,0)<1:return
    at=position(db,c,keeper,ctx)
    if not at or at[0].casefold()!=keeper['origin'].casefold():return
    diners=[a for a in neighbors(db,c,*at,ctx,600) if a['id']!=keeper['id'] and a['activity']!='delivery' and a['purse']>=3 and json.loads(a['needs'])[0]>=25]
    if not diners:return
    diner=diners[(minute//90)%len(diners)]
    book(db,c,keeper['id'],-1)
    db.execute('UPDATE fa_actor SET purse=purse+3 WHERE c=? AND id=?',(c,keeper['id']))
    db.execute('UPDATE fa_actor SET purse=purse-3 WHERE c=? AND id=?',(c,diner['id']))
    needs=json.loads(diner['needs']);needs[0]=max(0,needs[0]-30)
    db.execute('UPDATE fa_actor SET needs=? WHERE c=? AND id=?',(json.dumps(needs),c,diner['id']))

def tick(world,db,c,minute,ctx):
    progress(world,db,c,minute,ctx)
    prior=db.execute('SELECT minute FROM fa_news_clock WHERE c=?',(c,)).fetchone()
    changed=db.execute("INSERT INTO fa_news_clock VALUES(?,?) ON CONFLICT(c) DO UPDATE SET minute=excluded.minute WHERE excluded.minute>=minute+5",
                       (c,minute)).rowcount
    if changed:
        fieldwork.prune(db,c,minute)
        if prior and prior[0]//90!=minute//90:sell_meal(db,c,minute,ctx)
        db.execute('DELETE FROM fa_camp WHERE c=? AND expires<=?',(c,minute))
        meal(world,db,c,minute,ctx)
        inquiries(db,c,minute,ctx)
        check_late_order(db,c,minute,ctx)
        spread(db,c,minute,ctx)
