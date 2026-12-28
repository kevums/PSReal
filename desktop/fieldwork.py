"""Foraging at placed plants and temporary evidence of residents' outdoor work."""
import json
import math
import secrets

PLANTS=('flora_heather_','flora_marshmerrow_','flora_kreshweed_')
HERBS=('heather','marshmerrow','kresh fiber')
SCHEMA="""
CREATE TABLE IF NOT EXISTS fa_gather(c TEXT, actor TEXT, patch TEXT, herb INTEGER, cell TEXT, point TEXT,
 token TEXT, due INTEGER, expires INTEGER, issued INTEGER DEFAULT 0, PRIMARY KEY(c,actor), UNIQUE(c,patch));
CREATE TABLE IF NOT EXISTS fa_pick_pending(c TEXT,actor TEXT,patch TEXT,herb INTEGER,cell TEXT,point TEXT,token TEXT,expires INTEGER,PRIMARY KEY(c,token));
CREATE TABLE IF NOT EXISTS fa_cut(c TEXT,patch TEXT,actor TEXT,herb INTEGER,cell TEXT,point TEXT,token TEXT,until_minute INTEGER,PRIMARY KEY(c,patch));
CREATE INDEX IF NOT EXISTS fa_cut_cell ON fa_cut(c,cell);
CREATE TABLE IF NOT EXISTS fa_pack(c TEXT,actor TEXT,token TEXT,cell TEXT,point TEXT,site TEXT,expires INTEGER,item TEXT,retrieving INTEGER DEFAULT 0,PRIMARY KEY(c,actor));
"""
TABLES=('fa_gather','fa_cut','fa_pack','fa_pick_pending')


def begin(world,db,c,p,minute,rng):
    if db.execute('SELECT count(*) FROM fa_gather WHERE c=?',(c,)).fetchone()[0]>=16:return False
    cell=p['location']
    point=json.loads(p['pos'])
    if not cell.startswith('#'):
        exit=world.catalog.exits.get(cell.casefold())
        if not exit:return False
        cell,point=exit
    patches=world.catalog.patches.get(cell,())
    if not patches:return False
    # A resident can see or know this stand locally, including from their front door.
    spots=[spot for spot in patches if math.dist(spot[2],point)<=4200]
    rng.shuffle(spots)
    for patch,herb,xyz in spots[:8]:
        if db.execute('SELECT 1 FROM fa_cut WHERE c=? AND patch=? AND until_minute>?',(c,patch,minute)).fetchone():continue
        if db.execute('SELECT 1 FROM fa_pick_pending WHERE c=? AND patch=?',(c,patch)).fetchone():continue
        pos=json.dumps(xyz)
        if not db.execute('INSERT OR IGNORE INTO fa_gather VALUES(?,?,?,?,?,?,?,?,?,0)',
                          (c,p['id'],patch,herb,cell,pos,secrets.token_hex(8),minute+20,minute+240)).rowcount:continue
        db.execute("UPDATE fa_actor SET location=?,pos=?,activity='forage',story=?,due=?,step=step+1 WHERE c=? AND id=?",
                   (cell,pos,'Walking to a patch of '+HERBS[herb]+'.',2147483646,c,p['id']))
        return True
    return False


def credit(db,c,g,minute):
    p=db.execute('SELECT goods FROM fa_actor WHERE c=? AND id=?',(c,g['actor'])).fetchone()
    if not p:return
    goods=json.loads(p['goods']);name=HERBS[g['herb']];goods[name]=goods.get(name,0)+1
    db.execute('UPDATE fa_actor SET goods=? WHERE c=? AND id=?',(json.dumps(goods),c,g['actor']))
    db.execute('INSERT OR REPLACE INTO fa_cut VALUES(?,?,?,?,?,?,?,?)',
               (c,g['patch'],g['actor'],g['herb'],g['cell'],g['point'],g['token'],minute+360))
    db.execute('DELETE FROM fa_cut WHERE rowid IN (SELECT rowid FROM fa_cut WHERE c=? ORDER BY until_minute DESC,rowid DESC LIMIT -1 OFFSET 96)',(c,))


def finish(db,c,g,minute,picked):
    p=db.execute('SELECT activity FROM fa_actor WHERE c=? AND id=?',(c,g['actor'])).fetchone()
    if picked:credit(db,c,g,minute)
    if p and p['activity']=='forage':
        story=('Picked '+HERBS[g['herb']]+'.') if picked else 'Left the patch without gathering anything.'
        db.execute("UPDATE fa_actor SET activity='rest',story=?,due=?,step=step+1 WHERE c=? AND id=? AND due!=2147483647",
                   (story,minute+15,c,g['actor']))
    db.execute('DELETE FROM fa_gather WHERE c=? AND actor=?',(c,g['actor']))


def update(db,c,minute,ctx,receipts=None):
    rows=[]
    receipts=receipts if isinstance(receipts,dict) and len(receipts)<=32 else {}
    if receipts:
        for old in db.execute('SELECT * FROM fa_pick_pending WHERE c=?',(c,)).fetchall():
            result=receipts.get(old['token'])
            if type(result) is int and result in (0,1):
                if result:credit(db,c,old,minute)
                db.execute('DELETE FROM fa_pick_pending WHERE c=? AND token=?',(c,old['token']))
    tasks=db.execute('SELECT g.*,a.guard,a.activity,a.due AS actor_due FROM fa_gather g JOIN fa_actor a ON a.c=g.c AND a.id=g.actor WHERE g.c=? ORDER BY g.due',(c,)).fetchall()
    for g in tasks:
        result=receipts.get(g['token'])
        if g['issued'] and type(result) is int and result in (0,1):
            finish(db,c,g,minute,result)
            continue
        if g['guard'] or g['activity']!='forage' or g['actor_due']==2147483647 or minute>=g['expires'] or ctx.get('shelter'):
            if g['issued']:
                # The transfer may already be in the save even if the console went offline before acknowledging it.
                db.execute('INSERT OR IGNORE INTO fa_pick_pending VALUES(?,?,?,?,?,?,?,?)',(c,g['actor'],g['patch'],g['herb'],g['cell'],g['point'],g['token'],minute+4320))
                db.execute('DELETE FROM fa_pick_pending WHERE rowid IN (SELECT rowid FROM fa_pick_pending WHERE c=? ORDER BY expires DESC,rowid DESC LIMIT -1 OFFSET 32)',(c,))
            finish(db,c,g,minute,False)
            continue
        if minute<g['due']:continue
        visible='observed_at' in ctx and ctx.get('cell','').casefold()==g['cell'].casefold()
        recent=None
        if 'observed_at' in ctx:
            recent=db.execute('SELECT cell,pos FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                              (c,g['actor'],ctx['observed_at']-20,ctx['observed_at']+1)).fetchone()
        if visible or recent:
            if visible and recent and recent['cell'].casefold()==g['cell'].casefold() and math.dist(json.loads(recent['pos']),json.loads(g['point']))<165 and not rows:
                rows.append(f"Y {g['token']} {g['actor'].encode().hex()} {g['patch'].encode().hex()} {g['herb']}")
                db.execute('UPDATE fa_gather SET issued=1 WHERE c=? AND actor=?',(c,g['actor']))
        elif not g['issued']:
            # Once submitted to the console, only its receipt can credit the harvest.
            finish(db,c,g,minute,True)
    return rows


def trail(db,c,cell,player=None):
    sites=[]
    for kind,sql in [('F','SELECT token,point,herb FROM fa_cut WHERE c=? AND cell=?'),
                     ('B','SELECT token,point,0 FROM fa_pack WHERE c=? AND cell=?'),
                     ('H','SELECT token,pos,0 FROM fa_camp WHERE c=? AND cell=?')]:
        for token,point,herb in db.execute(sql,(c,cell)):
            xyz=json.loads(point)
            # A stowed pack and its fire share a stop. Render both from the same instruction.
            priority={'B':0,'H':1,'F':2}[kind]
            sites.append((math.dist(player,xyz) if player is not None else 0,priority,token,kind,xyz,herb))
    if not sites:return []
    _,_,token,kind,(x,y,z),herb=min(sites)
    if kind in ('H','B'):y+=42
    return [f"{kind} {token} {cell.encode().hex()} {x:.2f} {y:.2f} {z:.2f}"+(f' {herb}' if kind=='F' else '')]


def prune(db,c,minute):
    db.execute('DELETE FROM fa_pick_pending WHERE c=? AND expires<=?',(c,minute))
    db.execute('DELETE FROM fa_cut WHERE c=? AND until_minute<=?',(c,minute))
    db.execute('''DELETE FROM fa_pack WHERE c=? AND expires<=? AND NOT EXISTS
        (SELECT 1 FROM fa_trip t WHERE t.c=fa_pack.c AND t.site=fa_pack.site AND fa_pack.actor IN (t.leader,t.partner))''',(c,minute))
