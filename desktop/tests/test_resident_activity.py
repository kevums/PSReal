import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import resident_activity as activity


class ResidentActivityTest(unittest.TestCase):
    def test_visible_hunter_walks_via_both_doors(self):
        catalog=SimpleNamespace(doors={'inn':('#0,0',[500,450,0],'Inn',[20,20,0]),
                                      'mine':('#1,0',[8300,400,0],'Mine',[10,20,0])})
        def hop(cell,point):
            return activity.next_leg(catalog,cell,point,'Mine',[10,20,0])
        self.assertEqual(hop('Inn',[0,0,0]),('#0,0',[500,450,0]))
        self.assertEqual(hop('#0,0',[500,450,0]),('#1,0',[8300,400,0]))
        self.assertEqual(hop('#1,0',[8320,430,0]),('Mine',[10,20,0]))

    def test_claim_requires_physical_evidence(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE fa_motion(c,id,state,seen,PRIMARY KEY(c,id))')
        for package,point,previous,expected in (
                ('travel',[10,0,0],None,'unconfirmed'),
                ('travel',[10,0,0],dict(pos='[10,0,0]',cell='road',seen=96),'stationary'),
                ('travel',[50,0,0],dict(pos='[10,0,0]',cell='road',seen=96),'traveling'),
                ('idle',[50,0,0],dict(pos='[10,0,0]',cell='road',seen=96),'moving'),
                ('seated',[50,0,0],None,'seated'),
                ('hunting',[50,0,0],None,'hunting')):
            activity.observe(db,'test','npc','road',point,previous,package,100)
            self.assertEqual(db.execute('SELECT state FROM fa_motion').fetchone()[0],expected)
        self.assertIn('plan to look for game',activity.account(dict(planned_activity='hunting',observed='stationary')))
        self.assertIn('taken a seat',activity.account(dict(observed='seated')))
        self.assertNotIn('taken a seat',activity.account(dict(planned_activity='looking for a place to sit',observed='stationary')))
        self.assertEqual(activity.recent(db,('test','npc')),'unconfirmed')
