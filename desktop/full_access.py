"""PC-hosted, save-scoped NPC simulation. One transaction owns each world step or reset."""
from contextlib import closing, contextmanager
import hashlib
import json
import math
import random
import re
import secrets
import sqlite3
import time
import threading

from world_catalog import Catalog
import errands
import expeditions
import incidents
import town_watch
import resident_inventory
import resident_activity
import journeys
import directions
import missions
import openings
import greeting_audio
import local_life
import fieldwork
import supply

OPTIONS = {
    'cooldown': ('Minutes between greetings per NPC', 1, 120, 8),
    'frequency': ('Chance of a pass-by greeting (%)', 5, 100, 75),
    'pace': ('Game minutes between decisions', 15, 360, 75),
    'budget': ('Offscreen decisions per update', 4, 128, 32),
    'social': ('Chance of seeking company (%)', 0, 100, 45),
    'travel': ('Travel interest (%)', 0, 100, 35),
    'risk': ('Risk-taking (%)', 0, 100, 25),
    'incidents': ('NPC theft and disputes', 0, 1, 1),
    'detection': ('Chance a theft is noticed (%)', 0, 100, 65),
    'memory': ('Greeting history per NPC', 4, 64, 24),
    'model': ('Prewrite greetings with the local model', 0, 1, 1),
    'prepare_idle': ('Prepare fresh greetings while offline', 0, 1, 1),
    'overhear': ('Overhear nearby NPC conversations', 0, 1, 1),
    'popup': ('Show passerby text popups', 0, 1, 1),
    'replace_hello': ('Replace vanilla greetings when PSReal has a line', 0, 1, 0),
    'speech_rate': ('Speech playback speed (%)', 100, 135, 100),
    'voice': ('Ambient voice (0 off, 1 system, 2 NPC voice)', 0, 2, 1),
    'offline': ('Advance while the game is disconnected', 0, 1, 1),
    'offline_rate': ('Offline game minutes per real minute', 1, 30, 4),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_options(k TEXT PRIMARY KEY,v INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS fa_world(c TEXT PRIMARY KEY,minute INTEGER,clock INTEGER,last_speech REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fa_seed(c TEXT,files TEXT,PRIMARY KEY(c,files));
CREATE TABLE IF NOT EXISTS fa_session(c TEXT PRIMARY KEY,seen REAL,tick REAL,hour REAL,context TEXT,files TEXT);
CREATE TABLE IF NOT EXISTS fa_actor(c TEXT,id TEXT,name TEXT,job TEXT,race TEXT,faction TEXT,guard INTEGER,personality INTEGER,
 origin TEXT,basepos TEXT,location TEXT,pos TEXT,activity TEXT,token TEXT,due INTEGER,step INTEGER,
 purse INTEGER,goods TEXT,needs TEXT,story TEXT,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_overheard(c TEXT,a TEXT,b TEXT,stamp REAL,PRIMARY KEY(c,a,b));
CREATE TABLE IF NOT EXISTS fa_observation(c TEXT,id TEXT,cell TEXT,pos TEXT,seen REAL,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_motion(c TEXT,id TEXT,state TEXT,seen REAL,PRIMARY KEY(c,id));
CREATE INDEX IF NOT EXISTS fa_due ON fa_actor(c,due);
CREATE INDEX IF NOT EXISTS fa_at ON fa_actor(c,location);
CREATE TABLE IF NOT EXISTS fa_social(c TEXT,a TEXT,b TEXT,affinity INTEGER,visits INTEGER,last TEXT,PRIMARY KEY(c,a,b));
CREATE INDEX IF NOT EXISTS fa_peer ON fa_social(c,b);
CREATE TABLE IF NOT EXISTS fa_line(n INTEGER PRIMARY KEY,c TEXT,id TEXT,line TEXT,stamp REAL,custom INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS fa_lines ON fa_line(c,id,n);
CREATE TABLE IF NOT EXISTS fa_draft(c TEXT,id TEXT,token TEXT,scene TEXT,line TEXT,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_muted(c TEXT,id TEXT,line TEXT,PRIMARY KEY(c,id,line));
CREATE TABLE IF NOT EXISTS fa_exchange(c TEXT PRIMARY KEY,speaker TEXT,listener TEXT,line TEXT,at REAL);
CREATE TABLE IF NOT EXISTS fa_presence(c TEXT,id TEXT,near INTEGER,seen REAL,spoken REAL,PRIMARY KEY(c,id));
"""
WEATHER=('clear skies','the clouds','the fog','the overcast sky','the rain','the thunder','the ash storm','the blight storm','the snow','the blizzard')
ACTIONS={'sit':'looking for a place to sit','home':'staying home','social':'visiting friends','drink':'having a drink','buy':'buying supplies',
         'hunt':'hunting','herbs':'collecting plants','explore':'exploring a cave','trade':'selling wares',
         'steal':'looking for an easy mark','roam':'exploring','duty':'working','boat':'traveling by boat',
         'strider':'taking a silt strider','passage':'traveling','shelter':'going home','pray':'praying at the temple',
         'rounds':'making rounds near my post','gossip':'chatting at work','break':'resting at my post'}
ACTIONS.update(forage='gathering at a plant',inquiry='asking after someone',delivery='carrying out a delivery',supper='meeting a friend for supper',eat='eating a meal',laugh='sharing a laugh',cry='crying',dress='changing clothes',
               trail='traveling to hunt for treasure',search='searching for treasure',rest='resting after a hunt',
               visit='visiting another settlement',scheme='meeting about a theft',accused='answering a complaint',
               argument='discussing a disagreement',jailed='serving a jail sentence',released='returning from jail',recover='taking a break')
# Who sells in a shop: its trader, else another resident; a guard posted inside only when nobody else is there.
SELLER=("CASE WHEN job LIKE '%guard%' OR job LIKE '%ordinator%' THEN 2 WHEN "+' OR '.join(f"job LIKE '%{w}%'" for w in
        ('smith','trader','clothier','alchem','apothec','book','enchant','pawn','publican','merchant','monger'))+' THEN 0 ELSE 1 END')
ID = re.compile(r'.{1,145}@-?\d{1,10}\.\d{1,10}\Z', re.S)
def seed(*parts):
    return int.from_bytes(hashlib.blake2s(repr(parts).encode(),digest_size=8).digest(),'big')

def clean(text, limit=150):
    return ' '.join(str(text or '').split())[:limit]

def speech_text(text):
    if not isinstance(text,str) or not 1<=len(clean(text,300))<=220:
        raise ValueError('Enter a greeting between 1 and 220 characters.')
    return clean(text,220)

def position(value):
    if not isinstance(value,(list,tuple)) or len(value)!=3 or any(type(n) not in (int,float) or not math.isfinite(n) or abs(n)>3000000 for n in value):
        raise ValueError('Invalid world position')
    return list(value)

def hx(value):
    return value.encode().hex()

def erase_actor(db,c,actor):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_guide'").fetchone():
        db.execute('DELETE FROM fa_guide WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_aside WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_mission WHERE c=? AND id=?',(c,actor))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_journey'").fetchone():
        journeys.clear(db,c,actor)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_opening'").fetchone():
        db.execute('DELETE FROM fa_opening WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_pending_line WHERE c=? AND id=?',(c,actor))
    local_life.erase(db,c,actor)
    errands.erase(db,c,actor)
    incidents.erase(db,c,actor)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_watch'").fetchone():
        db.execute('DELETE FROM fa_watch WHERE c=? AND (witness=? OR subject=?)',(c,actor,actor))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_motion'").fetchone():
        db.execute('DELETE FROM fa_motion WHERE c=? AND id=?',(c,actor))
    for table in ('fa_actor','fa_line','fa_presence','fa_draft','fa_muted','fa_observation'):
        db.execute('DELETE FROM '+table+' WHERE c=? AND id=?',(c,actor))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_overheard'").fetchone():db.execute('DELETE FROM fa_overheard WHERE c=? AND (a=? OR b=?)',(c,actor,actor))
    db.execute('DELETE FROM fa_social WHERE c=? AND (a=? OR b=?)',(c,actor,actor))
    db.execute('DELETE FROM fa_exchange WHERE c=? AND (speaker=? OR listener=?)',(c,actor,actor))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_trip'").fetchone():
        expeditions.stop(db,c,actor)
        db.execute('DELETE FROM fa_trail_sighting WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_meeting WHERE c=? AND (a=? OR b=?)',(c,actor,actor))
        db.execute('DELETE FROM fa_age WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_lifetime WHERE c=? AND id=?',(c,actor))
        db.execute('DELETE FROM fa_bag WHERE c=? AND id=?',(c,actor))
        db.execute("DELETE FROM fa_item WHERE c=? AND id=? AND source!='starting'",(c,actor))

class World:
    def __init__(self, path, catalog=None):
        self.path=path
        self.catalog=catalog or Catalog()
        self.variants={}
        self.catalog_lock=threading.Lock()
        self.warming=threading.Lock()
        self.by_kind={}
        for place in self.catalog.places.values():
            self.by_kind.setdefault((place['region'],place['kind']),[]).append(place)
            self.by_kind.setdefault((None,place['kind']),[]).append(place)
        self.supply_lanes=supply.discover(self.catalog)
        self.roads=expeditions.terrain(self.catalog)
        self.walking_venues=journeys.walking_venues(self.catalog)
        self.sites=[d for d in self.catalog.doors.values() if self.catalog.places.get(d[2].casefold(),{}).get('kind')=='cave']
        with self.db() as db:
            db.executescript(SCHEMA+local_life.SCHEMA+greeting_audio.SCHEMA+expeditions.SCHEMA+resident_inventory.SCHEMA+incidents.SCHEMA+town_watch.SCHEMA+errands.SCHEMA+journeys.SCHEMA+openings.SCHEMA+directions.SCHEMA)
            if 'token' not in {r[1] for r in db.execute('PRAGMA table_info(fa_exchange)')}:
                db.execute("ALTER TABLE fa_exchange ADD COLUMN token TEXT DEFAULT ''")
            if 'scene' not in {r[1] for r in db.execute('PRAGMA table_info(fa_line)')}:
                db.execute("ALTER TABLE fa_line ADD COLUMN scene TEXT DEFAULT ''")
            if 'deferred' not in {r[1] for r in db.execute('PRAGMA table_info(fa_draft)')}:
                db.execute('ALTER TABLE fa_draft ADD COLUMN deferred INTEGER DEFAULT 0')
            db.executescript(greeting_audio.HISTORY)
            db.execute('DELETE FROM fa_line WHERE n IN (SELECT n FROM fa_line WHERE custom=0 ORDER BY n DESC LIMIT -1 OFFSET 8192)')
            db.execute('DELETE FROM fa_draft WHERE rowid IN (SELECT rowid FROM fa_draft ORDER BY rowid DESC LIMIT -1 OFFSET 256)')
            resident_inventory.migrate_lifetimes(db)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=6)) as db, db:
            db.row_factory=sqlite3.Row
            yield db

    def settings(self,db=None):
        if db is None:
            with self.db() as conn:return self.settings(conn)
        return {**{k:v[3] for k,v in OPTIONS.items()},'enabled':0,**dict(db.execute('SELECT k,v FROM fa_options'))}

    def configure(self,**values):
        for k,v in values.items():
            if k=='enabled':bounds=(0,1)
            elif k in OPTIONS:bounds=OPTIONS[k][1:3]
            else:raise ValueError('Unknown world setting')
            if type(v) is not int or not bounds[0]<=v<=bounds[1]:raise ValueError(f'Invalid {k}')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if values.get('enabled')==0:self._clear(db)
            if 'offline' in values:
                db.execute('UPDATE fa_session SET tick=?',(time.time(),))
            db.executemany('INSERT OR REPLACE INTO fa_options VALUES(?,?)',values.items())

    @staticmethod
    def _clear(db):
        for t in ('fa_mission','fa_pace','fa_passenger','fa_aside','fa_guide','fa_pending_line','fa_opening','fa_journey','fa_world','fa_seed','fa_session','fa_actor','fa_social','fa_line','fa_presence','fa_draft','fa_muted','fa_exchange',
                  'fa_warm','fa_warm_budget','fa_motion','fa_observation','fa_overheard','fa_trip','fa_meeting','fa_trail_sighting','fa_pay','fa_bag','fa_item','fa_template','fa_age','fa_hostclock','fa_lifetime')+incidents.TABLES+local_life.TABLES+errands.TABLES+('fa_watch',):
            db.execute('DELETE FROM '+t)

    def reset(self,c=None,actor=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if actor is None and c is None:self._clear(db)
            elif actor and c:
                row=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,actor)).fetchone()
                erase_actor(db,c,actor)
                if row and row['due']!=2147483647:
                    self.new(db,c,dict(dict(row),cell=row['origin'],pos=json.loads(row['basepos'])),
                             db.execute('SELECT clock FROM fa_world WHERE c=?',(c,)).fetchone()[0])
            else:raise ValueError('Select a save and NPC.')

    def characters(self):
        """Every character with a world of their own, the one played last first."""
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT w.c,s.seen,coalesce(h.seconds,0) AS uptime FROM fa_world w LEFT JOIN fa_session s ON s.c=w.c '
                                                'LEFT JOIN fa_hostclock h ON h.c=w.c ORDER BY s.seen DESC NULLS LAST,w.c')]
    def residents(self,query='',limit=150,*,item='',sort='name',descending=False,offset=0,source='all',character=None):
        with self.db() as db:
            return resident_inventory.roster(db,query,item,sort,descending,limit,offset,source,character)
    def details(self,c,actor):
        with self.db() as db:
            person=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,actor)).fetchone()
            lines=[dict(r) for r in db.execute('SELECT n,line,custom FROM fa_line WHERE c=? AND id=? ORDER BY n DESC',(c,actor))]
            friends=[dict(r) for r in db.execute('SELECT a,b,affinity,visits,last FROM fa_social WHERE c=? AND (a=? OR b=?) ORDER BY visits DESC LIMIT 8',(c,actor,actor))]
            observed=db.execute('SELECT o.cell,o.pos,o.seen,m.state FROM fa_observation o LEFT JOIN fa_motion m '
                                'ON m.c=o.c AND m.id=o.id AND m.seen=o.seen WHERE o.c=? AND o.id=?',(c,actor)).fetchone()
            return dict(journey=journeys.report(db,c,actor),local_news=local_life.tell(db,c,actor,local_life.latest_topic(db,c,actor)),appointment=local_life.reminder(db,c,actor),person=dict(person) if person else {},observed=dict(observed) if observed else None,lines=lines,friends=friends,
                        watch=town_watch.statements(db,c,actor,24),events=incidents.history(db,c,actor,40),ties=incidents.ties(db,c,actor),holdings=resident_inventory.holdings(db,c,actor))
    def edit_line(self,c,actor,n,text):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id=?',(c,actor)).fetchone():raise ValueError('This NPC has been reset.')
            if n is None:
                db.execute('INSERT INTO fa_line(c,id,line,stamp,custom) VALUES(?,?,?,?,1)',(c,actor,speech_text(text),0))
            elif text is None:
                db.execute('INSERT OR IGNORE INTO fa_muted SELECT c,id,line FROM fa_line WHERE c=? AND id=? AND n=?',(c,actor,n))
                db.execute('DELETE FROM fa_line WHERE c=? AND id=? AND n=?',(c,actor,n))
            else:
                db.execute('INSERT OR IGNORE INTO fa_muted SELECT c,id,line FROM fa_line WHERE c=? AND id=? AND n=? AND line!=?',(c,actor,n,text))
                db.execute('UPDATE fa_line SET line=?,custom=1,stamp=0 WHERE c=? AND id=? AND n=?',(speech_text(text),c,actor,n))
            if text is not None:db.execute('DELETE FROM fa_muted WHERE c=? AND id=? AND line=?',(c,actor,speech_text(text)))
            self._trim(db,c,actor,self.settings(db)['memory'])

    @staticmethod
    def _trim(db,c,actor,count):
        db.execute('DELETE FROM fa_line WHERE c=? AND id=? AND n NOT IN (SELECT n FROM fa_line WHERE c=? AND id=? ORDER BY custom DESC,n DESC LIMIT ?)',(c,actor,c,actor,count))

    def new(self,db,c,p,minute):
        actor=p['id'].casefold()
        rng=random.Random(seed(c,actor))
        nums=[rng.randrange(25,70) for _ in range(3)]
        pos=json.dumps(position(p['pos']))
        job=clean(p['job']).casefold()
        coins=sum(abs(n) for ref,n in p.get('stock',()) if ref=='gold_001')
        if not coins:
            coins=rng.randrange(0,15) if any(j in job for j in ('pauper','slave','beggar')) else (
                rng.randrange(165,390) if any(j in job for j in ('noble','merchant','trader')) else rng.randrange(8,85))
        db.execute('INSERT OR IGNORE INTO fa_actor VALUES('+','.join('?'*20)+')',(c,actor,clean(p['name']),clean(p['job']),clean(p['race']),clean(p['faction']),
            int(bool(p['guard'])),int(p.get('personality',rng.randrange(30,75))),p['cell'],pos,p['cell'],pos,'duty',secrets.token_hex(8),
            minute+rng.randrange(0,65),0,coins,'{}',json.dumps(nums),'Beginning the day.'))
        db.execute('INSERT OR IGNORE INTO fa_age(c,id,born) VALUES(?,?,?)',(c,actor,minute))
        db.execute('INSERT OR IGNORE INTO fa_lifetime(c,id,born) VALUES(?,?,coalesce((SELECT seconds FROM fa_hostclock WHERE c=?),0))',(c,actor,c))

    def destination(self,p,kind,rng):
        origin=self.catalog.places.get(p['origin'].casefold(),{})
        place=self.catalog.places.get(p['location'].casefold(),origin)
        region=place.get('region','')
        if kind=='sit':return p['location'],list(json.loads(p['pos']))
        if kind=='pray':
            options=errands.temples(self,region,p)
            if options:
                venue=rng.choice(options)
                return venue['cell'],list(venue['pos'])
            return p['location'],json.loads(p['pos'])
        if kind=='visit':
            options=[v for v in self.walking_venues if v['region']!=region]
            if self.catalog.roads.tiles:
                options=journeys.destinations(self,p,options,rng)
            if options:
                venue=rng.choice(options)
                return venue['cell'],list(venue['pos'])
        if kind in ('shelter','home','duty','gossip','break','rounds'):
            house=self.catalog.houses.get(p['id']) if kind in ('shelter','home') else None
            if not house and kind in ('shelter','home') and p['origin'].startswith('#'):
                lodgings=self.by_kind.get((origin.get('region',''),'tavern'),[])
                if lodgings:house=lodgings[seed(p['id'],'lodging')%len(lodgings)]
            return (house['cell'],list(house['pos'])) if house else (p['origin'],json.loads(p['basepos']))
        if kind in ('strider','boat','passage'):
            links=[r for r in self.catalog.routes.get(region,[]) if r[0]==kind]
            if links:
                _,dest,xyz=rng.choice(links)
                return dest,list(xyz)
        venue={'drink':'tavern','buy':'shop','trade':'shop','steal':'shop','social':'tavern','hunt':'outdoors','herbs':'outdoors','explore':'cave','roam':'outdoors'}.get(kind)
        places=self.by_kind.get((region,venue),[])
        if not places and kind in ('hunt','herbs','explore') and p['location'].startswith('#'):
            x,y=map(int,p['location'][1:].split(','))
            available=self.by_kind.get((None,venue),[])
            # Caves have a region assigned from the exterior exit; limit excursions to this area.
            places=[v for v in available if v['region']==region or (v['cell'].startswith('#') and
                sum((k-j)**2 for k,j in zip(map(int,v['cell'][1:].split(',')),(x,y)))<=9)]
        if places:
            d=rng.choice(places);return d['cell'],list(d['pos'])
        return p['location'],json.loads(p['pos'])

    def step(self,db,c,p,minute,context,options):
        actor=p['id'];rng=random.Random(seed(p['token'],p['step']))
        if p['activity'] in ('delivery','supper','forage','inquiry'):return
        if errands.hold(self,db,c,actor,minute):return
        if incidents.hold(db,c,p,minute):return
        trip=expeditions.active(db,c,actor)
        if (trip and trip['joined'] and not trip['earned'] and trip['leg']>0
                and context.get('journeys') and context.get('observed_at') is None):
            # Keep an accepted, ongoing trip where the player left it while
            # the rest of the PC simulation advances offline.
            db.execute("UPDATE fa_actor SET due=? WHERE c=? AND id=? AND due!=2147483647",(minute+1,c,actor))
            return
        if trip and expeditions.advance(db,c,trip,minute,rng,context['shelter'],context.get('observed_at'),context.get('cell')):return
        if journeys.hold(db,c,p,minute,context):return
        hunger,rest,company=[min(100,v+rng.randint(4,18)) for v in json.loads(p['needs'])]
        job=p['job'].casefold(); purse=p['purse']; goods=json.loads(p['goods'])
        region=self.catalog.places.get(p['location'].casefold(),{}).get('region','')
        likely=lambda words:any(w in job for w in words)
        choices={'roam':15,'sit':(3+rest//3 if not p['location'].startswith('#') else 0),'home':5+rest//4,'drink':4+company//4,'buy':hunger//2 if purse>=3 else 0,
                 'hunt':9+28*likely(('hunter','scout','ranger','archer')),'herbs':9+35*likely(('healer','alchemist','herbal')),
                 'explore':options['risk']//3,'trade':4+26*likely(('merchant','trader','pauper','pilgrim')),
                 'steal':options['risk']//7+options['risk']//2*likely(('thief','rogue','smuggler')),
                 'social':(company+p['personality']) * options['social']//100}
        food=[item for item in ('rations','game meat','kwama egg','local herbs') if goods.get(item,0)>0]
        choices.update(eat=(hunger+12 if food else 0),dress=6,visit=options['travel']//3 if purse>=4 else 0)
        if context.get('journeys'):
            if not any(n>0 for n in goods.values()):choices['trade']=0
            if not purse:choices['drink']=0
            # Walking between towns costs no fare.
            choices['visit']=options['travel']//3
        if self.sites:choices['trail']=options['risk']//2+options['travel']//5
        for route,_,_ in self.catalog.routes.get(region,[]):choices[route]=options['travel']//2 if purse>=4 else 0
        hour=context.get('hour',minute%1440/60)
        period='night' if hour<6 or hour>=19 else 'day'
        if not options['incidents']:choices['steal']=0
        # NPC Schedule may own these visits, or nobody (Options > Scripts).
        if not errands.mine(context,'shop'):choices['buy']=choices['trade']=0
        if errands.mine(context,'temple') and period=='day' and errands.temples(self,region,p):
            choices['pray']=12+rest//8+14*likely(('pilgrim','priest','monk'))
        for after,weight in errands.AFTER.get(p['activity'],{}).items():
            if choices.get(after):choices[after]+=weight
        if context['shelter']:
            kind='shelter' if not p['guard'] else 'duty'
            if (options['incidents'] and not p['guard'] and not p['location'].startswith('#') and
                    p['location']==p['origin'] and choices['steal'] and rng.randrange(200)<choices['steal']):kind='steal'
        elif p['guard']:
            kind=rng.choices(('duty','gossip','break','rounds','eat'),(60,5+p['personality']//4,rest//4,18 if 'guard' in job else 0,
                              hunger//3 if food or purse>0 else 0))[0]
        else:kind=rng.choices(list(choices),weights=choices.values())[0]
        if kind=='steal':
            if incidents.begin(db,c,p,'theft',minute,options,rng,period):return
            kind='shelter' if context['shelter'] else 'roam'
        if kind=='herbs' and fieldwork.begin(self,db,c,p,minute,rng):return
        cell,point=self.destination(p,kind,rng)
        if context.get('journeys') and kind=='visit' and cell==p['location']:kind='roam'
        if kind in ("drink","social","eat","sit") and not context.get("observed_at"):
            local_life.regular(db,c,actor,cell,minute//1440,self.catalog)
        item={'herbs':'local herbs','hunt':'game meat','explore':'salvage'}.get(kind)
        observed_now=context.get('observed_at')
        watched=context.get('journeys') and not p['guard'] and observed_now is not None and db.execute(
            'SELECT 1 FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',(c,actor,observed_now-24,observed_now+1)).fetchone()
        defer=watched and kind in journeys.DEFER
        on_screen=item and observed_now is not None and db.execute(
            'SELECT 1 FROM fa_observation WHERE c=? AND id=? AND seen>=?',(c,actor,observed_now-20)).fetchone()
        if item and not on_screen: goods[item]=min(99,goods.get(item,0)+rng.randint(1,3))
        retailer=db.execute(f'SELECT id,name,purse,goods FROM fa_actor a WHERE {incidents.BUSY} AND c=? AND location=? AND id!=? AND due!=2147483647 ORDER BY '+SELLER+',guard DESC,id LIMIT 1',(c,cell,actor)).fetchone() if kind in ('buy','drink','trade') else None
        counter=''
        if not defer and kind=='buy' and purse>=3:
            purse-=3;goods['rations']=min(99,goods.get('rations',0)+1)
            if retailer:db.execute('UPDATE fa_actor SET purse=purse+3 WHERE c=? AND id=?',(c,retailer['id']));counter='Bought provisions from '+retailer['name']+'.'
        if not defer and kind=='drink' and purse:
            purse-=1;company=max(0,company-25)
            if retailer:db.execute('UPDATE fa_actor SET purse=purse+1 WHERE c=? AND id=?',(c,retailer['id']))
        if not defer and kind=='eat' and food:
            meal=rng.choice(food);goods[meal]-=1;hunger=max(0,hunger-65)
            counter='Ate '+meal+' from my pack.'
        elif kind=='eat' and p['guard'] and purse:
            purse-=1;hunger=max(0,hunger-55);counter='Paid for a hot meal at my post.'
        if not defer and (kind in journeys.RIDES or (kind=='visit' and not context.get('journeys'))):purse=max(0,purse-4)
        if not defer and kind=='trade':
            stock=[k for k in goods if goods[k]>0]
            if stock and retailer and retailer['purse']>=2:
                good=rng.choice(stock);price=min(retailer['purse'],rng.randrange(2,8))
                other=json.loads(retailer['goods']);other[good]=other.get(good,0)+1
                goods[good]-=1;purse+=price
                db.execute('UPDATE fa_actor SET purse=purse-?,goods=? WHERE c=? AND id=?',(price,json.dumps(other),c,retailer['id']))
                counter='Sold '+good+' to '+retailer['name']+'.'
        if kind=='duty':purse+=1
        if not defer and kind in ('home','shelter','sit'):rest=max(0,rest-50)
        if not defer and kind=='pray':rest=max(0,rest-20);company=max(0,company-10);counter='Went to pray at '+errands.short(self.catalog,cell)+'.'
        if not defer and kind in ('buy','pray'):errands.remember(db,c,actor,'shop' if kind=='buy' else 'temple',cell,minute)
        story=counter or ACTIONS[kind].capitalize()+'.'
        peer=None
        meeting_cell=cell if kind=='visit' else p['location']
        if kind not in ('steal','home','shelter') and not (kind=='visit' and context.get('journeys')) and rng.randrange(100)<options['social']:
            people=db.execute(f'SELECT id,name,guard,location,token FROM fa_actor a WHERE {incidents.BUSY} AND c=? AND location=? AND id!=? AND due!=2147483647 AND activity NOT IN (\'trail\',\'search\') ORDER BY id LIMIT 40',(c,meeting_cell,actor)).fetchall()
            if observed_now is not None and meeting_cell.casefold()==context.get('cell','').casefold():
                sightings={r['id']:json.loads(r['pos']) for r in db.execute(
                    'SELECT id,pos FROM fa_observation WHERE c=? AND cell=? COLLATE NOCASE AND seen BETWEEN ? AND ?',
                    (c,meeting_cell,observed_now-20,observed_now+1))}
                if actor in sightings:
                    people=[q for q in people if q['id'] in sightings and math.dist(sightings[actor],sightings[q['id']])<=350]
                else:
                    # The console reports a bounded set of actors. Unseen neighbors still meet offscreen.
                    people=[q for q in people if q['id'] not in sightings]
            if people:
                ties={b if a==actor else a:v for a,b,v in db.execute('SELECT a,b,affinity FROM fa_social WHERE c=? AND (a=? OR b=?)',(c,actor,actor))}
                weights=[max(1,12+ties.get(q['id'],0)) for q in people]
                ticket=rng.randrange(sum(weights))
                for person,weight in zip(people,weights):
                    ticket-=weight
                    if ticket<0:peer=person;break
        if peer:
            joint=not peer['guard'] and not p['guard'] and kind in ('social','drink','hunt','herbs','explore','boat','strider','passage')
            description=(ACTIONS[kind]+' together') if joint else 'talking about '+ACTIONS[kind]
            exchange=rng.choice(('“Are you coming along?” “I have time.”','“How has your day been?” “Busy enough.”',
                                 '“Anything new in town?” “Walk with me a moment.”','“A long day?” “You could say that.”'))
            a,b=sorted((actor,peer['id']))
            temperament=seed(c,a,b)%7
            delta=rng.choice((-6,-4,-2,1)) if temperament==0 else rng.choice((-3,1,2,4,6))
            place=self.catalog.places.get(meeting_cell.casefold(),{}).get('name',meeting_cell)
            db.execute('INSERT OR IGNORE INTO fa_meeting VALUES(?,?,?,?)',(c,a,b,place))
            db.execute('INSERT INTO fa_social VALUES(?,?,?,?,1,?) ON CONFLICT(c,a,b) DO UPDATE SET visits=visits+1,affinity=max(-100,min(100,affinity+excluded.affinity)),last=excluded.last',
                       (c,a,b,delta,description+'. '+exchange))
            story=(counter+' ' if counter else '')+f'{description.capitalize()} with {peer["name"]}.'
            affinity,visits=db.execute('SELECT affinity,visits FROM fa_social WHERE c=? AND a=? AND b=?',(c,a,b)).fetchone()
            if options['incidents'] and kind in incidents.SOCIAL:
                positive=delta>0
                reason='We enjoyed each other’s company.' if positive else 'Our conversation ended badly.'
                if positive and incidents.reconcile(db,c,p,peer,minute):
                    reason='We talked over our earlier quarrel and made peace.'
                incidents.record_tie(db,c,actor,peer['id'],delta,-1 if positive else 0,-2 if positive else 3,reason)
                incidents.record_tie(db,c,peer['id'],actor,max(-2,delta//2),0,-1 if positive else 1,reason)
                grudge=incidents.feelings(db,c,actor,peer['id'])[2]
                if (not positive and affinity<5 and rng.randrange(100)<min(80,options['risk']//3+grudge)
                        and incidents.begin(db,c,p,'dispute',minute,options,rng,period,peer)):
                    db.execute('UPDATE fa_actor SET purse=?,goods=?,needs=? WHERE c=? AND id=?',
                               (purse,json.dumps(goods),json.dumps([hunger,rest,company]),c,actor))
                    return
            feeling=expeditions.bond(affinity,visits)
            if kind in ('social','roam','visit') and not p['guard']:
                if delta>0 and rng.random()<0.5:
                    kind='laugh';story='Shared a laugh with '+peer['name']+'.'
                elif delta<0 and rng.random()<0.55:
                    kind='cry';story='Cried after an argument with '+peer['name']+'.'
                if feeling in ('love','hate'):story+=f' I {feeling} {peer["name"]}.'
            if kind=='trail' and (peer['guard'] or affinity<0):peer=None
            if joint:
                db.execute('UPDATE fa_actor SET location=?,pos=?,activity=?,story=?,due=?,step=step+1 WHERE c=? AND id=?',
                    (cell,json.dumps(point),kind if kind!='cry' else 'social',description.capitalize()+' with '+p['name']+'.',minute+options['pace'],c,peer['id']))
                journeys.begin(db,c,local_life.row_actor(db,c,peer['id']),minute,context,p)
            company=max(0,company-35)
        if kind=='trail':
            if expeditions.begin(self,db,c,p,peer,minute,rng):return
            kind='roam';story='Scouted for a trail and turned back.'
        db.execute('UPDATE fa_actor SET location=?,pos=?,activity=?,due=?,step=step+1,purse=?,goods=?,needs=?,story=? WHERE c=? AND id=?',
                   (cell,json.dumps(point),kind,minute+rng.randint(max(5,options['pace']//2),options['pace']*2),purse,json.dumps(goods),json.dumps([hunger,rest,company]),story,c,actor))
        if context.get('journeys'):
            journeys.begin(db,c,local_life.row_actor(db,c,actor),minute,context,p)

    def speak(self,db,c,p,ctx,now,options):
        previous=list(db.execute('SELECT n,line,custom,stamp,scene FROM fa_line WHERE c=? AND id=? ORDER BY n DESC',(c,p['id'])))
        muted={r[0] for r in db.execute('SELECT line FROM fa_muted WHERE c=? AND id=?',(c,p['id']))}
        custom=[r for r in previous if r['custom'] and now-r['stamp']>options['cooldown']*120]
        if custom:
            row=min(custom,key=lambda r:r['stamp']);db.execute('UPDATE fa_line SET stamp=? WHERE n=?',(now,row['n']));return row['line']
        remark=next((line for line in errands.remarks(db,c,p['id'],self.catalog) if line not in muted
                     and not any(r['line']==line and now-r['stamp']<1800 for r in previous)),'') or local_life.ambient(db,c,p,now)
        if remark and remark not in muted and not any(r['line']==remark and now-r['stamp']<1800 for r in previous):
            db.execute('INSERT INTO fa_line(c,id,line,stamp) VALUES(?,?,?,?)',(c,p['id'],remark,now))
            self._trim(db,c,p['id'],options['memory'])
            return remark
        scene=self.scene(p,ctx)
        reusable=self.resident_scene(p)
        saved=[r for r in previous if r['scene'] in (scene,reusable) and not r['custom'] and r['line'] not in muted]
        ready=[r for r in saved if now-r['stamp']>=max(90,options['cooldown']*60)]
        draft=db.execute('SELECT line,deferred FROM fa_draft WHERE c=? AND id=? AND token=? AND scene=?',
                         (c,p['id'],p['token'],scene)).fetchone()
        if draft and (draft[0] in muted or any(r['line']==draft[0] for r in previous)):
            db.execute('DELETE FROM fa_draft WHERE c=? AND id=?',(c,p['id']))
            draft=None
        if options['model'] and ready and (any(r['stamp']==0 for r in ready) or not draft or (len(saved)>=2 and draft['deferred']<2)):
            if draft:db.execute('UPDATE fa_draft SET deferred=deferred+1 WHERE c=? AND id=?',(c,p['id']))
            row=min(ready,key=lambda r:r['stamp'])
            db.execute('UPDATE fa_line SET stamp=? WHERE n=?',(now,row['n']))
            return row['line']
        if draft and options['model']:
            db.execute('DELETE FROM fa_draft WHERE c=? AND id=?',(c,p['id']))
            db.execute('INSERT INTO fa_line(c,id,line,stamp,scene) VALUES(?,?,?,?,?)',(c,p['id'],draft[0],now,scene))
            self._trim(db,c,p['id'],options['memory'])
            return draft[0]
        rng=random.Random(seed(p['token'],int(now*1000)));place=clean(ctx['place'],65) or 'this district'
        job=p['job'] or 'traveler';act=ACTIONS[p['activity']]
        openers=['Good day, traveler.','A word, if you have time.','Well met.'] if p['personality']+ctx['charisma']>=100 else ['Passing through?','Mind your footing.','Ah, a traveler.']
        lines=[f'What brings you to {place}?','Have a moment to talk?',
               f'I have plans for today. How about you?',f'I was thinking about {act} today.',
               f'I could tell you a thing or two about {job} work here in {place}.']
        trip=expeditions.active(db,c,p['id'])
        if trip:
            lines=[f'Heading for {trip["site"]}. Care to join the hunt?',trip['meeting']+' We are looking for treasure.']
            if str(ctx.get('cell','')).casefold()==trip['site'].casefold():
                lines=['We are looking for treasure here. Care to help?',f'Keep an eye on the ground. We came to {trip["site"]} to search.']
        if ctx.get('outside'):
            conditions={2:'Hard to see far in this fog.', 4:'I hope this rain eases soon.',
                        5:'Hear that thunder?', 6:'Keep the ash out of your eyes.',
                        7:'Best find cover from the blight.', 8:'Fresh snow on the road.', 9:'Hard to see through this snow.'}
            if ctx['weather'] in conditions:lines.append(conditions[ctx['weather']])
        if p['job'].casefold() in {'smith','armorer','trader','merchant'} and ctx['appearance']:
            lines.append(f'Where did you find that {clean(ctx["appearance"],60)}?')
        if p['story']!='Beginning the day.' and not trip:lines.append(p['story']+' It has been an eventful day.')
        if ctx['shelter'] and ctx.get('outside'):lines.extend(['I should be getting under a roof.','Time I was home. We can talk again tomorrow.'])
        history={x['line'] for x in previous}
        candidates=[o+' '+s for o in openers+[''] for s in lines]
        allowed=[s.strip() for s in candidates if s.strip() not in muted]
        if not allowed:return ''
        recent=[r[0] for r in db.execute('SELECT line FROM fa_line WHERE c=? ORDER BY n DESC LIMIT 24',(c,))]
        # A different salutation still counts as the same remark.
        fresh=[s for s in allowed if not any(s.endswith(body) and old.endswith(body) for body in lines for old in recent)]
        line=clean(rng.choice(fresh or [s for s in allowed if s not in history] or allowed),220)
        db.execute('INSERT INTO fa_line(c,id,line,stamp) VALUES(?,?,?,?)',(c,p['id'],line,now))
        self._trim(db,c,p['id'],options['memory']);return line

    def overheard(self,db,c,data,actors,wire,visible,lingering,rows,now,last_speech,opts):
        positions={a['id'].casefold():a['pos'] for a in actors}
        def together(a,b):
            return visible.get(a) and visible.get(b) and math.dist(positions[a],positions[b])<=380
        def emit(a,b,token,line):
            rows.append(' '.join(('C',hx(wire[a]),hx(wire[b]),token,hx(line))))
            db.execute('INSERT INTO fa_line(c,id,line,stamp) VALUES(?,?,?,?)',(c,a,line,now))
            self._trim(db,c,a,opts['memory'])
            db.execute('UPDATE fa_world SET last_speech=? WHERE c=?',(now,c))
        reply=db.execute('SELECT * FROM fa_exchange WHERE c=?',(c,)).fetchone()
        if reply:
            a,b=reply['speaker'],reply['listener']
            if not reply['token'] or now-reply['at']>25 or not together(a,b):
                db.execute('DELETE FROM fa_exchange WHERE c=?',(c,))
            elif now>=reply['at'] and data.get('heard')==reply['token'] and not data.get('speech_busy'):
                db.execute('DELETE FROM fa_exchange WHERE c=?',(c,))
                emit(a,b,reply['token'],reply['line']);return True
            return False
        if data.get('speech_busy') or now-last_speech<18 or random.randrange(100)>=opts['social']:return False
        nearby=[aid for aid in wire if visible.get(aid)]
        for i,a in enumerate(nearby):
            for b in nearby[i+1:]:
                if not together(a,b):continue
                pair=tuple(sorted((a,b)))
                bond=db.execute('SELECT affinity FROM fa_social WHERE c=? AND a=? AND b=?',(c,*pair)).fetchone()
                party=expeditions.active(db,c,a)
                party=party if party and b in (party['leader'],party['partner']) else None
                people=[db.execute('SELECT name,activity,job FROM fa_actor WHERE c=? AND id=?',(c,k)).fetchone() for k in (a,b)]
                incident_lines=incidents.conversation(db,c,a,b) if opts['incidents'] else []
                if not (incident_lines or party or bond or (a in lingering and b in lingering) or any(p['activity'] in ('social','drink','break','gossip','eat','laugh') for p in people)):continue
                last=db.execute('SELECT max(stamp) FROM fa_overheard WHERE c=? AND a=? AND b=?',(c,*pair)).fetchone()[0]
                if last is not None and now-last<opts['cooldown']*60:continue
                choices=[("Have you a minute to talk?","For you? Of course. What's on your mind?"),
                         ("Are you staying long?","A little while. Sit with me."),
                         ("Good to see a familiar face.","And yours. How have you been?")]
                if party and data['cell'].casefold()==party['site'].casefold():
                    choices=[("Where shall we look first?","Let's see what's on the ground here."),
                             ("Found anything worth keeping?","Give me a moment to look around."),
                             ("Shall we stay together?","Yes. I'd rather have company down here.")]
                elif party:
                    choices=[("Remind me where we're headed.",f"To {party['site']}. Let's keep together."),
                             ("Ready to carry on?","Give me a moment to catch my breath."),
                             (f"Do you remember the way to {party['site']}?","I do. Stay with me."),
                             ("Shall we keep going?","In a moment. I could use a rest.")]
                elif bond and bond[0]<0:
                    choices=[("Can we speak a moment?","Say what you came to say."),
                             ("Still cross with me?","I've not forgotten our last talk.")]
                elif bond and bond[0]>0:
                    choices.extend([("Will you have time to visit again?","I can always find time for you."),
                                    ("I was hoping I'd run into you.","Come sit for a minute, then.")])
                elif not bond or bond[0]>=0:
                    if people[1]['job'].casefold() in ('merchant','trader','pawnbroker'):
                        choices.append(("How has business been?","Ask me again at closing time."))
                    place=clean(data.get('place'),55)
                    if place:choices.append((f"Do you know {place} well?","Well enough to show you around."))
                if any(p['activity']=='drink' for p in people):choices.append(("Another drink?","I'll sit this one out. Stay a while."))
                topic=local_life.latest_topic(db,c,a)
                shared=local_life.tell(db,c,a,topic)
                if shared:choices=[(shared, "I'll remember that if anyone asks.")]
                if incident_lines:choices=incident_lines
                history={r[0] for r in db.execute('SELECT line FROM fa_line WHERE c=? AND id IN (?,?) ORDER BY n DESC LIMIT 24',(c,a,b))}
                muted={r[0] for r in db.execute('SELECT line FROM fa_muted WHERE c=? AND id IN (?,?)',(c,a,b))}
                allowed=[q for q in choices if not muted.intersection(q)]
                if not allowed:continue
                first,second=random.choice([q for q in allowed if not history.intersection(q)] or allowed)
                token=secrets.token_hex(8)
                emit(a,b,token,first)
                if shared and first==shared:
                    news=local_life.learned(db,c,a,topic)
                    local_life.note(db,c,topic,b,news['leg'],news['minute'],news['source'],a,news['detail'])
                db.execute('INSERT OR REPLACE INTO fa_overheard VALUES(?,?,?,?)',(c,*pair,now))
                db.execute('INSERT OR REPLACE INTO fa_exchange(c,speaker,listener,line,at,token) VALUES(?,?,?,?,?,?)',
                           (c,b,a,second,now+5,token))
                for k in (a,b):
                    db.execute('INSERT OR REPLACE INTO fa_presence VALUES(?,?,?,?,?)',(c,k,1,now,now))
                return True
        return False

    @staticmethod
    def scene(p,ctx):
        return 'scene-'+str(seed('greeting-v6',p['location'],p['activity'],p['story'],clean(ctx.get('cell'),240),
                                 clean(ctx.get('place')),int(ctx.get('weather',0)),ctx.get('shelter') is True,clean(ctx.get('appearance'),100)))

    @staticmethod
    def resident_scene(p):
        return 'resident-'+str(seed(p['token'],p['name'],p['job'],p['race']))

    def sync(self,c,data,now=None):
        files=data.get('files',[]) if isinstance(data,dict) else []
        if not isinstance(files,list) or len(files)>128 or any(not isinstance(n,str) or len(n)>180 for n in files):
            raise ValueError('Invalid game content list')
        order=tuple(n.casefold() for n in files) or ('morrowind.esm',)
        if self.catalog.folder and order!=self.catalog.files and self.settings()['enabled']:
            return self.view(order)._sync(c,data,now)
        return self._sync(c,data,now)

    def view(self,order):
        if not self.catalog.folder or order==self.catalog.files:return self
        with self.catalog_lock:
            if order not in self.variants:
                if len(self.variants)>=2:self.variants.pop(next(iter(self.variants)))
                self.variants[order]=World(self.path,Catalog(self.catalog.folder,order))
            return self.variants[order]

    def prewarm(self,files):
        if not self.catalog.folder or not isinstance(files,list) or not 0<len(files)<=128 or any(not isinstance(n,str) or len(n)>180 for n in files):return
        order=tuple(n.casefold() for n in files)
        if order==self.catalog.files or order in self.variants or not self.warming.acquire(False):return
        def prepare():
            try:self.view(order)
            finally:self.warming.release()
        threading.Thread(target=prepare,daemon=True).start()

    def _sync(self,c,data,now=None):
        now=time.time() if now is None else now
        if not isinstance(data,dict):raise ValueError('Expected world observations')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            opts=self.settings(db)
            if not opts['enabled']:return 'OFF'
            actors=data.get('actors',[]);marks=data.get('marks',{})
            live=data.get('journeys')==1
            if not isinstance(actors,list) or len(actors)>(12 if live else 8) or not isinstance(marks,dict) or len(marks)>12:raise ValueError('World update exceeds actor budget')
            minute=data.get('minute');cell=clean(data.get('cell'),240)
            if type(minute) is not int or not 0<=minute<=2000000000 or not cell:raise ValueError('Invalid world clock or cell')
            ctx=dict(cell=cell,journeys=live,step_aside=data.get('step_aside')==1,hour=float(data.get('hour',minute%1440/60)),place=clean(data.get('place')),outside=cell.startswith('#'),shelter=data.get('shelter') is True,weather=int(data.get('weather',0)),
                     charisma=max(0,min(200,int(data.get('charisma',45)))),appearance=clean(data.get('appearance')),
                     night_start=max(0,min(24,int(data.get('night_start',23)))),night_end=max(0,min(24,int(data.get('night_end',6)))),
                     weather_home=data.get('weather_home') is True,visits=errands.owners(data))
            ctx['expedition_pace']=data.get('expedition_pace')==1
            db.execute('INSERT OR REPLACE INTO fa_session VALUES(?,?,?,?,?,?)',
                (c,now,now,float(data.get('hour',minute%1440/60)),json.dumps(ctx),json.dumps(self.catalog.files)))
            state=db.execute('SELECT * FROM fa_world WHERE c=?',(c,)).fetchone()
            if state is None:
                db.execute('INSERT INTO fa_world VALUES(?,?,?,0)',(c,minute,minute))
                logical=minute;last_speech=0
            else:
                logical=state['clock']+max(0,min(1440,minute-state['minute']));last_speech=state['last_speech']
                db.execute('UPDATE fa_world SET minute=?,clock=? WHERE c=?',(minute,logical,c))
            fingerprint=json.dumps([self.catalog.files,len(self.catalog.people)])
            resident_inventory.clocks(db,now)
            if db.execute('INSERT OR IGNORE INTO fa_seed VALUES(?,?)',(c,fingerprint)).rowcount:
                for p in self.catalog.people.values():self.new(db,c,p,logical)
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='npc_deaths'").fetchone():
                    db.execute('UPDATE fa_actor SET due=2147483647 WHERE c=? AND id IN (SELECT npc FROM npc_deaths WHERE campaign=? AND processed=0)',(c,c))
            resident_inventory.seed(db,c,self.catalog,logical)
            can_greet=(opts['popup'] and data.get('text',True)) or (opts['voice'] and data.get('voice',True))
            rows=[f"G {int(bool(opts['popup']))} {int(bool(opts['replace_hello']))} {int(bool(opts['voice']))}"];visible={};present=[];wire_ids={};lingering=set();physical_positions={}
            witnesses={}
            for raw in actors:
                if not isinstance(raw,dict) or not isinstance(raw.get('id'),str) or not ID.fullmatch(raw['id']):raise ValueError('Invalid NPC reference')
                aid=raw['id'].casefold();p={k:clean(raw.get(k)) for k in ('name','job','race','faction')}
                p.update(id=aid,guard=raw.get('guard') is True,personality=max(0,min(200,int(raw.get('personality',45)))),cell=cell,pos=position(raw.get('pos')))
                actual=clean(raw.get('cell'),240) if live else cell
                if not actual:actual=cell
                if actual!=cell and not (cell.startswith('#') and re.fullmatch(r'#-?\d+,-?\d+',actual)):raise ValueError('Disconnected resident')
                p['cell']=actual
                witnesses[aid]=dict(raw,cell=actual,pos=p['pos'])
                self.new(db,c,self.catalog.people.get(aid,p),logical)
                if db.execute('SELECT due FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()[0]==2147483647:continue
                held=p['guard'] or bool(self.catalog.people.get(aid,{}).get('guard'))
                db.execute('UPDATE fa_actor SET personality=?,guard=? WHERE c=? AND id=?',(p['personality'],held,c,aid))
                prev=db.execute('SELECT cell,pos,seen FROM fa_observation WHERE c=? AND id=?',(c,aid)).fetchone()
                if prev and prev['cell']==actual and 0<now-prev['seen']<15 and math.dist(json.loads(prev['pos']),p['pos'])<64:lingering.add(aid)
                resident_activity.observe(db,c,aid,actual,p['pos'],prev,raw.get('motion'),now)
                physical_positions[aid]=p['pos']
                db.execute('INSERT OR REPLACE INTO fa_observation VALUES(?,?,?,?,?)',(c,aid,actual,json.dumps(p['pos']),now))
                db.execute('INSERT OR REPLACE INTO fa_return SELECT c,actor,jail FROM fa_custody '
                           'WHERE c=? AND actor=? AND jail=? COLLATE NOCASE',(c,aid,cell))
                db.execute('DELETE FROM fa_return WHERE c=? AND actor=? AND jail!=? COLLATE NOCASE',(c,aid,cell))
                if raw.get('motion')=='hunting':continue
                present.append(aid); visible[aid]=actual==cell and raw.get('near') is True;wire_ids[aid]=raw['id']
            led=errands.receive(self,db,c,logical,data,clean,ID.fullmatch)
            if 'player_pos' in data:ctx['player_pos']=position(data['player_pos'])
            for aid in present:local_life.regular(db,c,aid,witnesses[aid]['cell'],logical//1440,self.catalog)
            attested=data.get('eggWitnesses',[])
            ctx['courier_witnesses']={a.casefold() for a in attested[:6] if isinstance(a,str)} if isinstance(attested,list) else set()
            ctx['observed_at']=now
            journeys.advance(self,db,c,logical,ctx,now)
            rows.extend(fieldwork.update(db,c,logical,ctx,data.get('receipts')))
            local_life.account_losses(db,c,data.get('eggLoss'))
            local_life.tick(self,db,c,logical,ctx)
            shipment=local_life.dispatch(db,c)
            rows.extend(local_life.wire(db,c,shipment,cell,visible,ctx.get('player_pos')))
            town_watch.receive(db,c,logical,data.get('watch'))
            if isinstance(data.get('pocket'),dict):resident_inventory.observe(db,c,data['pocket'],now)
            if live:expeditions.recover_approach(db,c,witnesses,logical)
            pay=expeditions.witness(db,c,cell,visible)
            if pay:rows.append(pay)
            here=self.catalog.places.get(cell.casefold(),{})
            if here.get('kind') in ('shop','tavern') or (cell.startswith('#') and here.get('name') and not here['name'].startswith('#')):
                for aid in present:
                    if visible[aid] and db.execute('SELECT 1 FROM fa_kept WHERE c=? AND actor=? UNION ALL SELECT 1 FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',(c,aid,c,aid,aid)).fetchone():
                        expeditions.contact(db,c,aid,cell,physical_positions[aid],here.get('name',cell),logical)
            for aid,token in marks.items():
                row=db.execute('SELECT token FROM fa_actor WHERE c=? AND id=?',(c,aid.casefold())).fetchone()
                if not row or token!=row['token']:rows.append('R '+hx(aid))
            self.run_due(db,c,logical,ctx,opts)
            if live:
                expeditions.guide_party(db,c,self.catalog,witnesses)
                running=directions.prepare(db,c,self.catalog,witnesses,now) and ctx['expedition_pace']
                db.execute('DELETE FROM fa_aside WHERE c=? AND (requested<? OR requested>?)',(c,now-90,now+1))
                db.execute('DELETE FROM fa_guide WHERE c=? AND (seen<? OR seen>?)',(c,now-180,now+1))
                rows.extend(missions.sync(self,db,c,data.get('missions',[]),ctx,witnesses,logical,now,ID.fullmatch,position))
            # Give an observed resident a prompt response to shelter rules even in a large backlog.
            for aid in present:
                p=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                if p['due']<=logical or (ctx['shelter'] and not p['guard'] and p['activity']!='shelter'):
                    self.step(db,c,p,logical,ctx,opts)
            rows.extend(incidents.tick(self,db,c,logical,ctx,opts,wire_ids,data))
            if can_greet and opts['overhear'] and data.get('overhear') is True:
                if self.overheard(db,c,data,actors,wire_ids,visible,lingering,rows,now,last_speech,opts):
                    last_speech=now
            else:db.execute('DELETE FROM fa_exchange WHERE c=?',(c,))
            for aid in present:
                old=db.execute('SELECT * FROM fa_presence WHERE c=? AND id=?',(c,aid)).fetchone()
                spoke=old['spoken'] if old else 0
                entry=not old or not old['near'] or now-old['seen']>=25
                near=visible[aid]
                if can_greet and not data.get('speech_busy') and near and entry and now-last_speech>=6 and now-spoke>=opts['cooldown']*60 and random.randrange(100)<opts['frequency']:
                    p=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                    words=self.speak(db,c,p,ctx,now,opts)
                    if words:
                        rows.append('S '+hx(wire_ids[aid])+' '+hx(words))
                        if live:openings.issue(db,c,p,words,now)
                    spoke=last_speech=now;db.execute('UPDATE fa_world SET last_speech=? WHERE c=?',(now,c))
                db.execute('INSERT OR REPLACE INTO fa_presence VALUES(?,?,?,?,?)',(c,aid,int(near),now,spoke))
            # Rotate candidates so a blocked or visible arrival cannot starve the rest.
            arrivals=[r['id'] for r in db.execute('''SELECT a.id FROM fa_actor a LEFT JOIN fa_journey j USING(c,id,step)
                WHERE a.c=? AND (CASE WHEN j.phase='road' THEN j.cell ELSE a.location END)=? COLLATE NOCASE
                AND (a.origin!=a.location OR j.phase='road') AND a.guard=0 AND a.due!=2147483647
                AND (j.phase IS NULL OR j.phase IN ('done','road') OR j.seen<?) ORDER BY a.id LIMIT 128''',(c,cell,now-24))]
            returning={r['actor']:r['jail'] for r in db.execute('SELECT j.actor,j.jail FROM fa_return j JOIN fa_actor a ON a.c=j.c AND a.id=j.actor '
                       'WHERE j.c=? AND NOT EXISTS(SELECT 1 FROM fa_custody s WHERE s.c=j.c AND s.actor=j.actor) AND (a.location=? COLLATE NOCASE OR j.jail=? COLLATE NOCASE) ORDER BY j.actor',(c,cell,cell))}
            choices=list(dict.fromkeys(present+list(returning)+arrivals))
            if choices:
                shift=int(now//4)%len(choices);choices=choices[shift:]+choices[:shift]
            party=db.execute('SELECT leader,partner FROM fa_trip WHERE c=? AND joined=1',(c,)).fetchone()
            if not party and int(now//4)%3!=0:
                # Put both travelers in the scene while they can still be met and asked to join.
                parties=db.execute('SELECT t.leader,t.partner FROM fa_trip t JOIN fa_actor a ON a.c=t.c AND a.id=t.leader '
                                   'WHERE t.c=? AND a.location=? COLLATE NOCASE AND t.partner!=\'\' ORDER BY t.leader LIMIT 24',(c,cell)).fetchall()
                if parties:party=parties[int(now//4)%len(parties)]
            if party:
                members=[a for a in party if a and (a in choices or db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id=? AND location=? COLLATE NOCASE',(c,a,cell)).fetchone())]
                choices=list(dict.fromkeys(members+choices))
            if int(now//4)%3==0:
                movers=[r[0] for r in db.execute("SELECT a.id FROM fa_actor a JOIN fa_cast m ON m.c=a.c AND m.actor=a.id "
                        "WHERE a.c=? AND m.active=1 AND a.location=? COLLATE NOCASE AND a.activity IN ('accused','scheme','argument') ORDER BY a.id",(c,cell))]
                if movers:
                    offset=int(now//12)%len(movers)
                    choices=list(dict.fromkeys(movers[offset:]+movers[:offset]+choices))
            entering_jail={r[0] for r in db.execute("SELECT m.actor FROM fa_case k JOIN fa_cast m ON m.n=k.n AND m.role=k.accused "
                               "WHERE k.c=? AND k.phase='jail' AND k.issued=1",(c,))}
            delivery_id=shipment['courier'] if shipment else ''
            anchor=local_life.direction(db,c,shipment,cell,present,now) if shipment else None
            if shipment and (anchor or delivery_id in present or db.execute(
                'SELECT 1 FROM fa_actor WHERE c=? AND id=? AND location=? COLLATE NOCASE',(c,delivery_id,cell)).fetchone()):
                # Alternate with other residents, while guaranteeing a prompt arrival for a waiting player.
                if int(now//4)%3!=0 or delivery_id not in choices:choices=list(dict.fromkeys([delivery_id]+choices))
            count=0
            arrivals_sent=0
            if live:
                # Everyone nearby receives a fresh leg. Only one unseen source
                # cell may be loaded per tick, independently of the walking budget.
                priority=[a for a in party or () if a in present]
                choices=list(dict.fromkeys(priority+present+choices))
                crowd=journeys.crowd_plan(witnesses,priority,lingering,ctx.get('player_pos'))
            for aid in choices:
                if aid in entering_jail or aid in led:continue
                if live and aid not in present and arrivals_sent:continue
                p=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                if live and aid in present and p['due']!=journeys.DEAD:
                    aside=directions.aside(db,c,aid,witnesses[aid],crowd,now)
                    if aside:
                        if aside!='hold':
                            crowd['reserved'].append(aside)
                            rows.append(f'M {hx(wire_ids[aid])} {hx(witnesses[aid]["cell"])} {aside[0]:.2f} {aside[1]:.2f} {aside[2]:.2f}')
                        continue
                if p['guard'] or p['step']==0 or p['activity']=='duty' or any(x=='R '+hx(aid) for x in rows):continue
                x,y,z=json.loads(p['pos'])
                if p['activity'] in ('trail','search') and p['location'].casefold()==cell.casefold():
                    x,y,z=expeditions.arrival_point(db,c,aid,cell,(x,y,z),present,self.catalog)
                wire=wire_ids.get(aid,self.catalog.people.get(aid,{}).get('wire_id',aid))
                destination=cell if p['location'].casefold()==cell.casefold() else p['location']
                origin=returning.get(aid,p['origin'])
                activity='released' if aid in returning else p['activity']
                partner=''
                ticket=None
                if live and aid in present and activity not in ('released','accused','scheme','argument'):
                    order=None
                    if aid in priority and activity=='trail':
                        ride=directions.passage(self,db,c,p,witnesses[aid],logical,now,crowd)
                        if ride:
                            order,ticket=ride
                        else:
                            order=directions.guided(db,c,p,witnesses[aid],crowd,now)
                    destination,(x,y,z),mode,partner=order or journeys.command(self,db,c,p,witnesses[aid],logical,now,crowd)
                    if ticket and mode in ('board','ride'):
                        activity=ticket['kind']
                    elif activity=='trail' and running and aid in priority:
                        mode={'walk':'run','act':'run-act'}.get(mode,mode)
                elif live and aid not in present:
                    if db.execute("SELECT 1 FROM fa_passenger WHERE c=? AND id=?",(c,aid)).fetchone():continue
                    if activity=='trail' and party and aid in party and db.execute(
                            "SELECT 1 FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?",
                            (c,aid,now-24,now+1)).fetchone():
                        # Witnesses rotate in crowds. One missed report must
                        # not turn an active walk into an off-screen arrival.
                        continue
                    mode='arrival'
                    path=db.execute("SELECT cell,pos FROM fa_journey WHERE c=? AND id=? AND step=? AND phase='road'",(c,aid,p['step'])).fetchone()
                    if path:destination=path['cell'];x,y,z=json.loads(path['pos'])
                    if destination.casefold()!=cell.casefold() and aid!=delivery_id:continue
                    arrivals_sent+=1
                elif aid in present and activity not in ('released','search','accused','scheme','argument'):
                    destination,(x,y,z)=resident_activity.next_leg(self.catalog,cell,physical_positions[aid],destination,(x,y,z))
                else:mode='act'
                if aid==delivery_id and anchor:destination,(x,y,z)=anchor
                seatmate=local_life.seatmate(db,c,aid,cell) if activity in ('supper','sit','rest','drink','social','eat') else None
                extra=f' {hx(seatmate[0])} {seatmate[1]}' if seatmate else ''
                if live:
                    extra=(extra or f' {hx(partner) if partner else "-"} 0')+' '+mode
                    if mode=='board':
                        label=ticket['label'] if ticket else journeys.destination_name(self.catalog,p['location'])
                        if label:extra+=' '+hx(label)
                order=f'P {hx(wire)} {p["token"]} {hx(origin)} {hx(destination)} {x:.2f} {y:.2f} {z:.2f} {activity} {p["step"]}{extra}'
                if live and sum(len(r)+1 for r in rows)+len(order)>10900:break
                rows.append(order)
                count+=1
                if not live and count>=(2 if party and aid in party else 1):break
            return '\n'.join(['ON',*rows])

    def advance_offline(self,now=None):
        now=time.time() if now is None else now
        with self.db() as check:
            opts=self.settings(check)
            if opts['enabled']:resident_inventory.clocks(check,now)
            if not opts['enabled'] or not opts['offline']:return 0
            waiting=check.execute('SELECT c,files FROM fa_session WHERE seen<? AND tick<? ORDER BY tick LIMIT 1',(now-90,now-20)).fetchone()
        if not waiting:return 0
        view=self.view(tuple(json.loads(waiting['files'])))
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            opts=self.settings(db)
            if not opts['enabled'] or not opts['offline']:return 0
            session=db.execute('SELECT * FROM fa_session WHERE c=? AND seen<? AND tick<?',(waiting['c'],now-90,now-20)).fetchone()
            if not session:return 0
            c=session['c']
            elapsed=max(0,min(1800,now-session['tick']))
            minutes=int(elapsed*opts['offline_rate']/60)
            if minutes==0:return 0
            hour=(session['hour']+minutes/60)%24
            ctx=json.loads(session['context'])
            # While disconnected use the last observed weather; the live schedule resumes on sync.
            start,end=ctx.get('night_start',23),ctx.get('night_end',6)
            ctx['shelter']=(hour>=start or hour<end if start>end else start<=hour<end) or ctx.get('weather_home',False)
            logical=db.execute('SELECT clock FROM fa_world WHERE c=?',(c,)).fetchone()[0]+minutes
            resident_inventory.seed(db,c,view.catalog,logical)
            db.execute('UPDATE fa_world SET clock=? WHERE c=?',(logical,c))
            # Keep the fraction of a game minute until the next server heartbeat.
            # Whole-minute rounding on each heartbeat would slow the configured rate.
            remainder=elapsed-minutes*60.0/opts['offline_rate']
            db.execute('UPDATE fa_session SET tick=?,hour=? WHERE c=?',(now-remainder,hour,c))
            ctx['hour']=hour
            journeys.advance(view,db,c,logical,ctx,now)
            fieldwork.update(db,c,logical,ctx)
            local_life.tick(view,db,c,logical,ctx)
            decisions=view.run_due(db,c,logical,ctx,opts)
            incidents.tick(view,db,c,logical,ctx,opts)
            return decisions

    def run_due(self,db,c,minute,ctx,opts):
        ids=db.execute('SELECT id FROM fa_actor WHERE c=? AND due<=? ORDER BY due,id LIMIT ?',(c,minute,opts['budget'])).fetchall()
        for (actor,) in ids:
            # A previous resident may just have bought this person's stock or invited them along.
            current=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=? AND due<=?',(c,actor,minute)).fetchone()
            if current:self.step(db,c,current,minute,ctx,opts)
        return len(ids)

    def start_clock(self,now=None):
        now=time.time() if now is None else now
        with self.db() as db:
            db.execute('UPDATE fa_session SET tick=?',(now,))
            db.execute('UPDATE fa_hostclock SET last=?',(now,))
