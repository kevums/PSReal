"""Searchable inventory observations and resident lifetime measurements."""
import json

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_age(c TEXT,id TEXT,born INTEGER,ended INTEGER,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_hostclock(c TEXT PRIMARY KEY,seconds REAL,last REAL);
CREATE TABLE IF NOT EXISTS fa_lifetime(c TEXT,id TEXT,born REAL,ended REAL,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_item(c TEXT,id TEXT,source TEXT,ref TEXT,name TEXT,qty INTEGER,worn INTEGER,
 PRIMARY KEY(c,id,source,ref));
CREATE TABLE IF NOT EXISTS fa_bag(c TEXT,id TEXT,revision TEXT,next_page INTEGER,seen REAL,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_template(c TEXT,files TEXT,PRIMARY KEY(c,files));
"""
SORTS={'name':'a.name COLLATE NOCASE','job':'a.job COLLATE NOCASE','gold':'a.purse','charisma':'a.personality',
       'uptime':'uptime','age':'age','location':'a.location COLLATE NOCASE','decisions':'a.step','save':"substr(a.id,instr(a.id,'@'))",'carried':'carried'}


def clocks(db,now):
    db.execute('INSERT OR IGNORE INTO fa_hostclock SELECT c,0,? FROM fa_world',(now,))
    db.execute('UPDATE fa_hostclock SET seconds=seconds+max(0,min(75,?-last)),last=? WHERE last<=?-15',(now,now,now))


def migrate_lifetimes(db):
    db.execute('INSERT OR IGNORE INTO fa_age(c,id,born) SELECT a.c,a.id,w.clock FROM fa_actor a JOIN fa_world w ON w.c=a.c')
    db.execute('INSERT OR IGNORE INTO fa_lifetime(c,id,born) SELECT a.c,a.id,coalesce(h.seconds,0) FROM fa_actor a LEFT JOIN fa_hostclock h ON h.c=a.c')


def seed(db,c,catalog,stamp):
    signature=json.dumps([catalog.files,catalog.revisions,len(catalog.people)])
    if db.execute('SELECT 1 FROM fa_template WHERE c=? AND files=?',(c,signature)).fetchone():return
    db.execute('DELETE FROM fa_template WHERE c=?',(c,))
    db.execute('INSERT INTO fa_template VALUES(?,?)',(c,signature))
    db.execute("DELETE FROM fa_item WHERE c=? AND source='starting'",(c,))
    rows=[]
    for actor,p in catalog.people.items():
        counts={}
        for ref,n in p.get('stock',()):
            if ref in catalog.items and n:counts[ref]=counts.get(ref,0)+abs(n)
        rows.extend((c,actor,'starting',ref,catalog.items[ref],n,0) for ref,n in counts.items())
    db.executemany('INSERT INTO fa_item VALUES(?,?,?,?,?,?,?)',rows)
    db.executemany('UPDATE fa_actor SET personality=? WHERE c=? AND id=? AND NOT EXISTS (SELECT 1 FROM fa_presence WHERE c=? AND id=?)',
                   [(p['personality'],c,actor,c,actor) for actor,p in catalog.people.items() if 'personality' in p])
    db.execute('INSERT OR IGNORE INTO fa_age(c,id,born) SELECT c,id,? FROM fa_actor WHERE c=?',(stamp,c))


def observe(db,c,page,now):
    actor=page.get('id')
    if not isinstance(actor,str):raise ValueError('Invalid inventory owner')
    actor=actor.casefold()
    if not db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id=? AND due!=2147483647',(c,actor)).fetchone():return
    offset,revision,done,items=(page.get(k) for k in ('offset','revision','done','items'))
    if (type(offset)!=int or not 0<=offset<=1000000 or not isinstance(revision,str) or not revision.isdecimal()
        or len(revision)>20 or type(done)!=bool or not isinstance(items,list) or len(items)>12 or (not done and len(items)!=12)):
        raise ValueError('Invalid inventory page')
    for row in items:
        if (not isinstance(row,list) or len(row)!=4 or not isinstance(row[0],str) or not 0<len(row[0])<=180
            or not isinstance(row[1],str) or len(row[1])>120 or type(row[2])!=int or not 0<row[2]<=2147483647 or type(row[3])!=bool):
            raise ValueError('Invalid inventory item')
    bag=db.execute('SELECT revision,next_page FROM fa_bag WHERE c=? AND id=?',(c,actor)).fetchone()
    if offset and (not bag or tuple(bag)!=(revision,offset)):return
    if not offset:db.execute("DELETE FROM fa_item WHERE c=? AND id=? AND source='pending'",(c,actor))
    db.executemany("""INSERT INTO fa_item VALUES(?,?,'pending',?,?,?,?) ON CONFLICT(c,id,source,ref)
                      DO UPDATE SET qty=qty+excluded.qty,worn=max(worn,excluded.worn)""",
                   [(c,actor,ref.casefold(),name or ref,n,int(worn)) for ref,name,n,worn in items])
    db.execute('INSERT INTO fa_bag VALUES(?,?,?,?,NULL) ON CONFLICT(c,id) DO UPDATE SET revision=excluded.revision,next_page=excluded.next_page',
               (c,actor,revision,-1 if done else offset+len(items)))
    if done:
        db.execute("DELETE FROM fa_item WHERE c=? AND id=? AND source='observed'",(c,actor))
        db.execute("UPDATE fa_item SET source='observed' WHERE c=? AND id=? AND source='pending'",(c,actor))
        db.execute('UPDATE fa_bag SET seen=? WHERE c=? AND id=?',(now,c,actor))


def roster(db,query,item,sort,descending,limit,offset,source='all',character=None):
    order=SORTS[sort]
    params=[]
    filters=[]
    if character:
        filters.append('a.c=?')
        params.append(character)
    if query:
        filters.append('(instr(lower(a.name),lower(?)) OR instr(lower(a.id),lower(?)))')
        params.extend((query,query))
    if item:
        matches=[]
        if source in ('all','simulated'):
            matches.append('EXISTS (SELECT 1 FROM json_each(a.goods) WHERE value>0 AND instr(lower(key),lower(?)))')
            params.append(item)
        if source in ('all','observed','starting'):
            matches.append("""EXISTS (SELECT 1 FROM fa_item i WHERE i.c=a.c AND i.id=a.id
                AND i.source=CASE WHEN b.seen IS NULL THEN 'starting' ELSE 'observed' END AND (?='all' OR i.source=?)
                AND (instr(lower(i.name),lower(?)) OR instr(lower(i.ref),lower(?))))""")
            params.extend((source,source,item,item))
        filters.append('('+' OR '.join(matches)+')')
    sql="""SELECT a.c,a.id,a.name,a.job,a.location,a.activity,a.purse,a.personality,a.step,
        max(0,coalesce(t.ended,w.clock)-coalesce(t.born,w.clock)) AS age,
        cast(max(0,coalesce(l.ended,h.seconds,0)-coalesce(l.born,0)) as integer) AS uptime,
        CASE WHEN b.seen IS NOT NULL THEN coalesce((SELECT sum(i.qty) FROM fa_item i WHERE i.c=a.c AND i.id=a.id AND i.source='observed' AND i.ref='gold_001'),0) END AS carried
        FROM fa_actor a JOIN fa_world w ON w.c=a.c LEFT JOIN fa_age t ON t.c=a.c AND t.id=a.id LEFT JOIN fa_bag b ON b.c=a.c AND b.id=a.id
        LEFT JOIN fa_hostclock h ON h.c=a.c LEFT JOIN fa_lifetime l ON l.c=a.c AND l.id=a.id"""
    if filters:sql+=' WHERE '+' AND '.join(filters)
    sql+=' ORDER BY '+order+(' DESC' if descending else ' ASC')+' NULLS LAST,a.name COLLATE NOCASE,a.c,a.id LIMIT ? OFFSET ?'
    return [dict(row) for row in db.execute(sql,(*params,limit,offset))]


def holdings(db,c,actor):
    bag=db.execute('SELECT seen FROM fa_bag WHERE c=? AND id=?',(c,actor)).fetchone()
    seen=bag[0] if bag else None
    source='observed' if seen is not None else 'starting'
    items=[dict(r) for r in db.execute('SELECT ref,name,qty,worn FROM fa_item WHERE c=? AND id=? AND source=? ORDER BY name COLLATE NOCASE',(c,actor,source))]
    return source,seen,items
