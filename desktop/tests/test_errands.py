"""Temple and shop visits: those NPC Schedule leads and those PSReal plans."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import errands
import resident_activity
from engine import ConversationEngine
from full_access import World
from world_catalog import Catalog, category

A, B = 'ald velar@0.101', 'bera tharen@0.102'


def resident(actor, **more):
    person = dict(id=actor, name=actor.split('@')[0].title(), job='Commoner', race='Dark Elf', faction='', guard=False, law=False,
                  cell='#0,0', pos=(10., 20., 30.), wire_id=actor, stock=[])
    person.update(more)
    return person


def place(cell, region='balmora'):
    return dict(cell=cell, region=region, pos=(4., 5., 6.), name=cell, kind=category(cell))


class ErrandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / 'players.db'
        ConversationEngine(path, 'http://127.0.0.1:1', 'test')
        catalog = Catalog()
        catalog.people = {p['id']: p for p in (resident(A), resident(B, race='Imperial'))}
        catalog.places = {'#0,0': dict(cell='#0,0', region='balmora', pos=(0., 0., 0.), name='Balmora', kind='outdoors')}
        for cell in ('Balmora, Temple', "Balmora, Ra'Virr: Trader", 'Balmora, Eight Plates'):
            catalog.places[cell.casefold()] = place(cell)
        self.world = World(path, catalog)
        self.world.configure(enabled=1, frequency=100, pace=15, social=0, model=0, incidents=0, risk=0, travel=0)
        self.minute, self.now = 720, 10000.

    def sync(self, step=1, **more):
        self.minute += step
        self.now += 4
        data = dict(minute=self.minute, hour=self.minute % 1440 / 60, cell='#0,0', place='Balmora', actors=[], marks={})
        data.update(more)
        return self.world.sync('save', data, self.now)

    def person(self, actor):
        with self.world.db() as db:
            return dict(db.execute("SELECT * FROM fa_actor WHERE c='save' AND id=?", (actor,)).fetchone())

    def told(self, what, actor=A):
        with self.world.db() as db:
            return what(db, 'save', actor)

    def seen(self, actor=A, near=False):
        return dict(id=actor, name='Ald Velar', job='Commoner', race='Dark Elf', faction='', personality=40, guard=False, motion='idle',
                    near=near, pos=[10, 20, 30])

    def visit(self, phase, kind='temple', to='Balmora, Temple', actor=A):
        return dict(id=actor, kind=kind, phase=phase, to=to)

    def test_temples_are_known_by_their_faith(self):
        for name, faith in (('Balmora, Temple', 'tribunal'), ('Vivec, High Fane', 'tribunal'), ('Maar Gan, Shrine', 'tribunal'),
                            ('Ebonheart, Imperial Chapels', 'imperial'), ('Ashalmawia, Shrine', ''), ('Balmora, Temple Courtyard', '')):
            self.assertEqual(errands.worship(name), faith, name)
        self.assertEqual(category('Balmora, Temple'), 'temple')
        self.assertEqual(category("Balmora, Ra'Virr: Trader"), 'shop')
        dunmer, imperial = self.world.catalog.people[A], self.world.catalog.people[B]
        self.assertEqual([p['cell'] for p in errands.temples(self.world, 'balmora', dunmer)], ['Balmora, Temple'])
        self.assertEqual(errands.temples(self.world, 'balmora', imperial), [])
        self.assertEqual(errands.faith(resident(A, faction='Telvanni')), '')

    def test_a_led_visit_is_followed_and_spoken_of(self):
        both = dict(shop=2, temple=2)
        self.sync(visits=both, errands=[self.visit('going')])
        self.assertEqual(self.person(A)['activity'], 'pray')
        self.assertEqual(self.person(A)['story'], 'On the way to the temple to pray.')
        self.assertIn('on my way to the temple to pray', self.told(errands.tell))
        self.assertEqual(resident_activity.account(dict(planned_activity='x', visit='On my way.')), 'On my way.')
        rows = self.sync(visits=both, errands=[self.visit('going')], actors=[self.seen()])
        self.assertNotIn('P ', rows)  # NPC Schedule walks them
        self.sync(visits=both, errands=[self.visit('there')])
        self.assertEqual(self.person(A)['location'], 'Balmora, Temple')
        self.assertIn('I came here to pray', self.told(errands.tell))
        self.sync(visits=both, errands=[self.visit('back')])
        self.assertEqual(self.person(A)['location'], '#0,0')
        self.sync(visits=both, errands=[])
        after = self.person(A)
        self.assertEqual(after['story'], 'Prayed at the temple.')
        self.assertEqual(self.told(errands.earlier), 'Earlier I was at the temple to pray.')
        self.assertTrue(self.minute < after['due'] <= self.minute + 12)  # the next step follows soon
        self.sync(15, visits=both, errands=[])
        self.assertNotEqual(self.person(A)['step'], after['step'])

    def test_questions_about_the_visit(self):
        day = dict(visit="I came here to pray.", acquaintances=[], incidents=[], ties=[])
        for question in ('What brings you here?', 'Are you going to the temple?', 'What are you doing?', 'Did you pray?'):
            self.assertEqual(engine._recall(dict(your_day=day), question, []), 'I came here to pray.', question)
        later = dict(earlier_visit='Earlier I was at the temple to pray.', planned_activity='eating a meal', acquaintances=[], incidents=[], ties=[])
        self.assertEqual(engine._recall(dict(your_day=later), 'Have you been to the temple?', []), 'Earlier I was at the temple to pray.')
        self.assertIn('Earlier I was at the temple', engine._recall(dict(your_day=later), 'Where have you been?', []))

    def test_a_shop_visit_costs_once(self):
        both = dict(shop=2, temple=2)
        shop = dict(kind='shop', to="Balmora, Ra'Virr: Trader")
        self.sync(visits=both, errands=[self.visit('going', **shop)])
        with self.world.db() as db:
            db.execute("UPDATE fa_actor SET purse=50,goods='{}' WHERE id=?", (A,))
        for phase in ('going', 'there', 'there', 'back', 'back'):
            self.sync(visits=both, errands=[self.visit(phase, **shop)])
        self.assertIn("I've been to Ra'Virr's shop", self.told(errands.tell))
        self.sync(visits=both, errands=[])
        person = self.person(A)
        self.assertEqual((person['purse'], json.loads(person['goods'])), (47, {'rations': 1}))

    def test_a_visit_broken_off_changes_nothing(self):
        self.sync(errands=[self.visit('going')], visits=dict(shop=2, temple=2))
        self.sync(errands=[], visits=dict(shop=2, temple=2))
        self.assertIn('turned back', self.person(A)['story'])
        self.assertEqual(self.told(errands.earlier), '')

    def plans(self, visits, steps=400):
        """What PSReal plans by day for both residents with these owners."""
        found = set()
        with self.world.db() as db:
            options = self.world.settings(db)
            context = dict(cell='#9,9', hour=12., shelter=False, visits=visits)
            for actor in (A, B):
                for n in range(steps):
                    db.execute("UPDATE fa_actor SET step=?,activity='roam',location=origin,purse=50,goods='{\"salvage\":3}',needs='[80,80,80]' WHERE id=?", (n, actor))
                    person = db.execute("SELECT * FROM fa_actor WHERE c='save' AND id=?", (actor,)).fetchone()
                    self.world.step(db, 'save', person, 720, context, options)
                    after = db.execute("SELECT activity,location FROM fa_actor WHERE c='save' AND id=?", (actor,)).fetchone()
                    found.add((actor, after[0], after[1]))
        return found

    def test_the_owner_decides_who_plans(self):
        self.sync()
        mine = self.plans(dict(shop=1, temple=1))
        self.assertIn((A, 'pray', 'Balmora, Temple'), mine)
        self.assertIn((A, 'buy', "Balmora, Ra'Virr: Trader"), mine)
        self.assertNotIn('pray', {activity for actor, activity, _ in mine if actor == B})  # no Imperial shrine here
        for owner in (errands.OFF, errands.SCHEDULE):
            other = {activity for _, activity, _ in self.plans(dict(shop=owner, temple=owner))}
            self.assertFalse(other & {'buy', 'trade', 'pray'}, other)
            self.assertTrue(other & {'drink', 'home', 'roam'})

    def test_old_consoles_and_bad_reports(self):
        self.assertEqual(errands.owners({}), dict(shop=1, temple=1))
        self.assertEqual(errands.owners(dict(visits=dict(shop=0, temple='x'))), dict(shop=0, temple=1))
        self.sync(errands=[self.visit('there')])
        self.sync(60)  # no report at all: keep it for a while
        self.assertTrue(self.told(errands.tell))
        self.sync(300)
        self.assertEqual(self.told(errands.current), None)
        for bad in (self.visit('dancing'), self.visit('there', kind='bank'), dict(id='nobody'), 'text', self.visit('there', actor='x')):
            with self.assertRaises(ValueError):
                self.sync(errands=[bad])
        with self.assertRaises(ValueError):
            self.sync(errands=[self.visit('there')] * 17)

    def test_reset_forgets_visits(self):
        self.sync(errands=[self.visit('there')])
        self.world.reset('save', A)
        self.assertIsNone(self.told(errands.current))
        self.sync(errands=[self.visit('there', actor=B)])
        self.world.reset()
        self.assertIsNone(self.told(errands.current, B))

    def test_greeting_fits_the_visit(self):
        self.sync(errands=[self.visit('there')], cell='Balmora, Temple')
        rows = self.sync(errands=[self.visit('there')], cell='Balmora, Temple', actors=[self.seen(near=True)])
        said = [bytes.fromhex(row.split()[2]).decode() for row in rows.splitlines() if row.startswith('S ')]
        self.assertTrue(said and said[0] in ('I came here to pray.', 'Quietly, please. People are praying.'), rows)


if __name__ == '__main__':
    unittest.main()
