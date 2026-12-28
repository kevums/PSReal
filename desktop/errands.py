"""Temple and shop visits: those another mod has sent a resident on, and the ones PSReal plans itself.

NPC Schedule can own the visits (Options > Scripts, "Shop visits" / "Temple visits"). Each console report then lists who it
has sent where; the resident's plan, story and next step follow that visit, so they can talk about it and carry on from it.
A report names a visit as {"id","kind":"shop|temple","phase":"going|there|back","to":cell}.
"""
import json
import random

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_errand(c TEXT,id TEXT,kind TEXT,phase TEXT,cell TEXT,since INTEGER,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_visited(c TEXT,id TEXT,kind TEXT,cell TEXT,minute INTEGER,PRIMARY KEY(c,id));
"""
TABLES = ('fa_errand', 'fa_visited')
OFF, PSREAL, SCHEDULE = 0, 1, 2
ACTIVITY = {'shop': 'buy', 'temple': 'pray'}
PHASES = ('going', 'there', 'back')
LIMIT = 16
SHRINES = {'maar gan, shrine': 'tribunal', 'vos, vos chapel': 'tribunal'}
# What somebody is more likely to do once the visit is over.
AFTER = {'buy': {'eat': 22, 'home': 12, 'drink': 8, 'social': 8}, 'pray': {'social': 14, 'sit': 10, 'home': 8, 'drink': 5}}


def worship(name):
    """Whose temple a place is: 'tribunal', 'imperial' or ''. Daedric shrines are not places to visit."""
    text = str(name or '').casefold()
    if 'imperial' in text and any(word in text for word in ('chapel', 'shrine', 'cult')):
        return 'imperial'
    if text in SHRINES:
        return SHRINES[text]
    return 'tribunal' if text.endswith(' temple') or text.endswith(', high fane') else ''


def faith(person):
    """As NPC Schedule decides it: the faction first, then the race."""
    faction = str(person['faction'] or '').casefold()
    if faction in ('temple', 'redoran'):
        return 'tribunal'
    if faction in ('imperial cult', 'imperial legion'):
        return 'imperial'
    if faction in ('telvanni', 'ashlanders') or faction.startswith('clan ') or person['job'].casefold() == 'slave':
        return ''
    if faction == 'hlaalu':
        return ('tribunal', 'imperial')[sum(map(ord, person['id'])) % 2]
    return 'tribunal' if person['race'].casefold() == 'dark elf' else 'imperial'


def temples(world, region, person):
    belief = faith(person)
    if not belief:
        return []
    return [place for place in world.by_kind.get((region, 'temple'), []) if worship(place['name']) == belief]


def owners(data):
    """Who handles the visits: {'shop': 0 off, 1 PSReal, 2 NPC Schedule, 'temple': ...}."""
    given = data.get('visits')
    given = given if isinstance(given, dict) else {}
    return {kind: given[kind] if type(given.get(kind)) is int and given[kind] in (OFF, PSREAL, SCHEDULE) else PSREAL
            for kind in ACTIVITY}


def mine(context, kind):
    """Whether PSReal plans this kind of visit."""
    return context.get('visits', {}).get(kind, PSREAL) == PSREAL


def short(catalog, cell):
    """'Balmora, Temple' in the same town is 'the temple'; a shop keeps its owner's name."""
    name = catalog.places.get(cell.casefold(), {}).get('name', cell) if catalog else cell
    if not name or name.startswith('#'):
        return 'town'
    if worship(name):
        return 'the High Fane' if name.casefold().endswith('high fane') else 'the temple' if worship(name) == 'tribunal' else 'the Imperial shrine'
    name = name.split(',', 1)[-1].strip() or name
    owner, trade, _ = name.partition(': ')
    return owner.strip() + "'s shop" if trade else name


STORIES = {
    ('shop', 'going'): 'On the way to {place} to buy provisions.',
    ('shop', 'there'): 'Looking over the goods at {place}.',
    ('shop', 'back'): 'Bought provisions at {place} and started back.',
    ('temple', 'going'): 'On the way to {place} to pray.',
    ('temple', 'there'): 'Praying at {place}.',
    ('temple', 'back'): 'Prayed at {place} and started back.',
}


def receive(world, db, c, minute, data, clean, valid):
    """Follow the visits NPC Schedule reports. Returns the residents it is leading just now."""
    import incidents
    reports = data.get('errands')
    before = {row['id']: dict(row) for row in db.execute('SELECT * FROM fa_errand WHERE c=?', (c,))}
    if not isinstance(reports, list):
        # The console stopped reporting visits: keep one for at most four game hours.
        for actor, row in before.items():
            if not 0 <= minute - row['since'] <= 240:
                finish(world, db, c, minute, row)
        return {row[0] for row in db.execute('SELECT id FROM fa_errand WHERE c=?', (c,))}
    if len(reports) > LIMIT:
        raise ValueError('Too many visits in one report')
    led = set()
    for report in reports:
        if (not isinstance(report, dict) or not isinstance(report.get('id'), str) or not valid(report['id'])
                or report.get('kind') not in ACTIVITY or report.get('phase') not in PHASES):
            raise ValueError('Invalid visit')
        actor, kind, phase, cell = report['id'].casefold(), report['kind'], report['phase'], clean(report.get('to'), 240)
        person = db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?', (c, actor)).fetchone()
        if person is None and actor in world.catalog.people:
            world.new(db, c, world.catalog.people[actor], minute)
            person = db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?', (c, actor)).fetchone()
        if person is None or person['due'] == 2147483647:
            continue
        led.add(actor)
        old = before.get(actor)
        if old is None and not db.execute(f'SELECT 1 FROM fa_actor a WHERE a.c=? AND a.id=? AND {incidents.BUSY}', (c, actor)).fetchone():
            continue  # a delivery, a trip or a case goes first
        if old and (old['kind'], old['phase'], old['cell']) == (kind, phase, cell):
            db.execute('UPDATE fa_actor SET due=max(due,?) WHERE c=? AND id=?', (minute + 20, c, actor))
            continue
        db.execute('INSERT OR REPLACE INTO fa_errand VALUES(?,?,?,?,?,?)', (c, actor, kind, phase, cell, minute))
        place = world.catalog.places.get(cell.casefold())
        where = (place['cell'], json.dumps(list(place['pos']))) if phase == 'there' and place else (person['origin'], person['basepos'])
        db.execute('UPDATE fa_actor SET activity=?,story=?,location=?,pos=?,due=max(due,?) WHERE c=? AND id=?',
                   (ACTIVITY[kind], STORIES[kind, phase].format(place=short(world.catalog, cell)), *where, minute + 20, c, actor))
    for actor, row in before.items():
        if actor not in led:
            finish(world, db, c, minute, row)
    return led


def finish(world, db, c, minute, row):
    """The visit is over: what it changed, and the next step soon."""
    db.execute('DELETE FROM fa_errand WHERE c=? AND id=?', (c, row['id']))
    person = db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?', (c, row['id'])).fetchone()
    if person is None or person['due'] == 2147483647 or person['activity'] != ACTIVITY[row['kind']]:
        return
    place = short(world.catalog, row['cell'])
    purse, goods = person['purse'], json.loads(person['goods'])
    hunger, rest, company = json.loads(person['needs'])
    if row['phase'] == 'going':
        story = f'Set out for {place} but turned back.'
    elif row['kind'] == 'shop':
        story = f'Came back from {place}.'
        if purse >= 3:
            purse -= 3
            goods['rations'] = min(99, goods.get('rations', 0) + 1)
            story = f'Bought provisions at {place}.'
    else:
        rest, company = max(0, rest - 20), max(0, company - 10)
        story = f'Prayed at {place}.'
    if row['phase'] != 'going':
        remember(db, c, row['id'], row['kind'], row['cell'], minute)
    db.execute('UPDATE fa_actor SET location=origin,pos=basepos,story=?,purse=?,goods=?,needs=?,due=?,step=step+1 WHERE c=? AND id=?',
               (story, purse, json.dumps(goods), json.dumps([hunger, rest, company]), minute + random.randint(3, 12), c, row['id']))


def hold(world, db, c, actor, minute):
    """Whether NPC Schedule still leads this resident; PSReal then plans nothing for them."""
    row = db.execute('SELECT * FROM fa_errand WHERE c=? AND id=?', (c, actor)).fetchone()
    if row is None:
        return False
    if 0 <= minute - row['since'] <= 240:
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?', (minute + 20, c, actor))
    else:
        finish(world, db, c, minute, dict(row))
    return True


def remember(db, c, actor, kind, cell, minute):
    db.execute('INSERT OR REPLACE INTO fa_visited VALUES(?,?,?,?,?)', (c, actor, kind, cell, minute))


def known(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_visited'").fetchone() is not None


def earlier(db, c, actor):
    """The last visit, while it is still the same day for somebody: ''  after twelve game hours or during a visit."""
    if not known(db) or tell(db, c, actor):
        return ''
    row = db.execute('SELECT v.kind,v.cell FROM fa_visited v JOIN fa_world w ON w.c=v.c WHERE v.c=? AND v.id=? AND w.clock-v.minute BETWEEN 0 AND 720',
                     (c, actor)).fetchone()
    if not row:
        return ''
    place = short(None, row[1])
    return f"Earlier I was {'in' if place == 'town' else 'at'} {place} " + ('for provisions.' if row[0] == 'shop' else 'to pray.')


def current(db, c, actor):
    if not known(db):
        return None
    return db.execute('SELECT kind,phase,cell FROM fa_errand WHERE c=? AND id=?', (c, actor)).fetchone()


def tell(db, c, actor, catalog=None):
    """One spoken sentence about the visit a resident is on, or ''."""
    row = current(db, c, actor)
    if row:
        kind, phase, cell = row
        place = short(catalog, cell)
        return {('shop', 'going'): f"I'm on my way to {place} for a few provisions. After that I'm coming straight back.",
                ('shop', 'there'): "I came in for provisions. I'm still looking at what they have.",
                ('shop', 'back'): f"I've been to {place} for provisions. Now I'm heading back.",
                ('temple', 'going'): f"I'm on my way to {place} to pray. I won't be long.",
                ('temple', 'there'): 'I came here to pray. I go back when I have said my prayers.',
                ('temple', 'back'): f"I've said my prayers at {place}. Now I'm heading back."}[kind, phase]
    plan = db.execute('SELECT activity,location,origin,story FROM fa_actor WHERE c=? AND id=?', (c, actor)).fetchone()
    if not plan or plan[0] not in AFTER or plan[1].startswith('#') or plan[1] == plan[2]:
        return ''
    place = short(catalog, plan[1])
    seen = db.execute('SELECT cell FROM fa_observation WHERE c=? AND id=? ORDER BY seen DESC LIMIT 1', (c, actor)).fetchone()
    if seen and seen[0].casefold() == plan[1].casefold():
        return "I came in for provisions." if plan[0] == 'buy' else 'I came here to pray.'
    return f'I have errands at {place}. I need provisions.' if plan[0] == 'buy' else f"I'm going to {place} to pray."


def remarks(db, c, actor, catalog):
    """Greetings for somebody who is on a visit."""
    row = current(db, c, actor)
    if not row:
        return []
    kind, phase, cell = row
    place = short(catalog, cell)
    return {('shop', 'going'): [f"Can't stop long. I need provisions from {place}.", f"I'm off to {place}. Do you need anything?"],
            ('shop', 'there'): ['Just looking over the goods.', 'I hope they have fresh provisions today.', 'Have you seen the prices here?'],
            ('shop', 'back'): [f"I've just come from {place}. My purse is lighter for it."],
            ('temple', 'going'): [f"I'm on my way to {place} to pray.", 'Walk with me, if you like. I am going to pray.'],
            ('temple', 'there'): ['I came here to pray.', 'Quietly, please. People are praying.'],
            ('temple', 'back'): ["I've said my prayers. The day feels lighter."]}[kind, phase]


def erase(db, c, actor):
    if known(db):
        for table in TABLES:
            db.execute('DELETE FROM ' + table + ' WHERE c=? AND id=?', (c, actor))
