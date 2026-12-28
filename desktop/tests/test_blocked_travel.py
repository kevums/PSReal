import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import journeys as j
import expeditions
from world_catalog import Catalog
from roads import Roads


class BlockedTravel(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript(j.SCHEMA)
        self.cell='#-3,-3'
        self.cat=Catalog()
        self.world=SimpleNamespace(catalog=self.cat)
        self.leader='dralosa athren@1.41611'
        self.start=(-21196,-17829,865)
        self.dest=(-27287,-19880,1119)
        self.p=dict(location='#-4,-3',pos=json.dumps(self.dest),origin='#-3,-2',step=89,
                    activity='trail',id=self.leader,due=28303)
        self.actor=dict(cell=self.cell,pos=self.start,motion='travel')
        self.actors={self.leader:self.actor,
                     'nilos':dict(cell=self.cell,pos=(-21255,-17791,865)),
                     'skeetul':dict(cell=self.cell,pos=(-21292,-17848,865))}
        self.right=[(-21023,-17746,864),(-21011,-17426,684),(-21007,-17162,488)]
        self.left=(-21533,-17447,686)
        path=[self.left,(-21531,-17740,864),(-21294,-17770,864),*self.right]
        graph=self.cat.roads.paths[-3,-3]={q:set() for q in path}
        for a,b in zip(path,path[1:]):
            graph[a].add(b)
            graph[b].add(a)
        self.cat.roads.request=lambda *args,**kw:[self.left,(-22163,-17133,501)]

    def order(self,t):
        self.crowd=j.crowd_plan(self.actors,[self.leader],set(self.actors))
        return j.command(self.world,self.db,'test',self.p,self.actor,28275,t,self.crowd)

    def test_expedition_uses_other_stair_then_resumes_same_leg(self):
        self.assertEqual(self.order(0)[1],self.left)
        self.assertEqual(self.order(5)[2],'walk')
        for t,q in zip((8,10,12),self.right):
            dest,point,mode,peer=self.order(t)
            self.assertEqual((dest,tuple(point),mode,peer),(self.cell,q,'walk',''))
            if t==8:
                self.assertEqual(set(self.crowd['yield_to']),{'nilos','skeetul'})
                self.assertEqual(self.crowd['reserved'],[self.right[0]])
            self.actor['pos']=point
        self.assertEqual(self.order(14)[2],'walk')
        row,state=j.read(self.db,'test',self.p)
        self.assertNotIn('bypass',state)
        self.assertEqual(row['step'],89)
        self.assertEqual(self.p['activity'],'trail')
        self.assertEqual(self.p['location'],'#-4,-3')

    def test_greetings_and_seating_are_not_blockages(self):
        self.order(0)
        self.actor['speaking']=True
        self.order(15)
        self.actor.update(speaking=False,motion='seated')
        self.order(30)
        self.actor['motion']='travel'
        self.order(32)
        self.assertNotIn('bypass',j.read(self.db,'test',self.p)[1])

    def test_persistent_obstruction_never_cancels_expedition(self):
        targets={tuple(self.order(t)[1]) for t in range(0,100,9)}
        self.assertGreater(len(targets),2)
        self.assertEqual(j.read(self.db,'test',self.p)[0]['step'],89)
        self.assertLessEqual(len(j.read(self.db,'test',self.p)[1]['tried']),4)

    def test_different_floor_does_not_block_lane(self):
        self.assertFalse(j.obstructs(self.start,self.right[0],(-21145,-17804,504)))
        self.assertTrue(j.obstructs(self.start,self.right[0],(-21145,-17804,865)))

    def test_backing_off_a_wall_avoids_the_actual_obstruction(self):
        wall=(-26389,-13252,1271)
        goal=(-27136,-12800,1432)
        edge=(-26315,-13360,1270)
        ramp=(-26062,-13355,1105)
        lower=(-25641,-13352,960)
        self.cat.roads.paths[-4,-2]={edge:{ramp},ramp:{lower,edge},lower:{ramp}}
        self.actor.update(cell='#-4,-2',pos=wall)
        state={'path':[goal],'leg':0,'fix':['#-4,-2',wall,0]}
        point=j.recover(self.cat,self.p,self.actor,goal,'walk',state,15,None)
        self.assertEqual(point,edge)
        self.assertEqual(state['bypass'],[edge,ramp,lower])
        self.assertIn(wall,state['avoid'])
        self.assertIn(goal,state['avoid'])

    def test_terrain_targets_do_not_snap_to_closed_ends_of_ramps(self):
        edge=(-26315,-13360,1270)
        ramp=(-26062,-13355,1105)
        self.cat.roads.paths[-4,-2]={edge:{ramp},ramp:{edge}}
        terrain=(-26624,-13312,1192)
        self.assertEqual(self.cat.roads.walkway(terrain,()),terrain)
        self.assertEqual(self.cat.roads.walkway(edge,()),edge)

    def test_rough_country_uses_a_lateral_land_sample_then_tries_the_other_side(self):
        pos=(-28049,-12194,1797)
        goal=(-28672,-12544,2088)
        self.cat.roads.decoded[-4,-2]=({(-111,-46):(1936,0),(-109,-50):(1896,0),
                                        (-112,-48):(2500,0),(-110,-45):(0,0)}, {}, {})
        def target(tried):
            return j.sidestep(self.cat,'#-4,-2',pos,goal,[],tried,self.leader,1,overland=True)[0]
        first=target([])
        self.assertEqual({first,target([first])},{(-28416,-11776,1936),(-27904,-12800,1896)})

    def test_repeat_stalls_widen_the_approach_without_blocking_the_door(self):
        state={'goal':['#-5,-2',-36491,-11360,93]}
        j.remember_barrier(state,(-28030,-12210,1795),(-28672,-12544,2088))
        self.assertEqual(state['barrier'],[-28351,-12377,0])
        j.remember_barrier(state,(-27840,-12402,1814),(-28160,-12544,1944))
        self.assertEqual(state['barrier'],[-28351,-12377,1750])
        j.remember_barrier(state,(-27497,-13403,1919),(-27904,-13824,2104))
        self.assertEqual(state['barrier'][2],2850)
        for _ in range(2):
            j.remember_barrier(state,(-36000,-11360,93),(-36491,-11360,93))
        self.assertEqual(state['barrier'][2],0)

    def test_road_search_can_leave_a_failed_area_and_reuses_the_only_pass_if_needed(self):
        r=Roads()
        start,end=(3840,3840,128),(7424,3840,128)
        r.tiles[0,0]=(b'\0\0\x80A'+bytes(4228),bytes([1])*256)
        direct=r.route(start,end)
        detour=r.route(start,end,barrier=(4608,3840,1280))
        self.assertNotEqual(detour,direct)
        self.assertTrue(any(abs(p[1]-3840)>=1200 for p in detour))
        self.assertEqual(r.route(start,end),direct)
        one=Roads()
        one.decoded[0,0]=({(i,15):(128,1) for i in range(15,30)}, {}, {})
        self.assertTrue(one.route(start,end,barrier=(4608,3840,1280)))

    def test_interior_without_grid_uses_walk_only_and_respects_player(self):
        self.p.update(location='Inn',pos='[1000,0,0]',activity='delivery')
        self.actor.update(cell='Inn',pos=(0,0,0))
        self.order(0)
        crowd=j.crowd_plan(self.actors,[],set(),(0,180,0))
        cell,q,mode,_=j.command(self.world,self.db,'test',self.p,self.actor,28275,16,crowd)
        self.assertEqual((cell,mode),('Inn','walk'))
        self.assertFalse(j.close(q,(0,180,0),90))
        self.assertLessEqual(abs(q[0])+abs(q[1]),360)

    def test_saved_party_keeps_its_contract_and_approach(self):
        self.db.executescript(expeditions.SCHEMA)
        self.db.execute('CREATE TABLE fa_actor(c,id,location,pos,activity,story,due,step)')
        route=[[self.cell,list(self.start)],['#-4,-3',list(self.dest)],['#-4,-2',[-26484,-11417,960]],
               ['#-5,-2',[-36491,-11360,93]],['Andrethi Ancestral Tomb',[2623,1198,-810]]]
        self.db.execute('INSERT INTO fa_trip VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        ('test',self.leader,'partner',route[-1][0],'At the port',json.dumps(route),1,28303,1,14,0))
        for who in (self.leader,'partner'):
            self.db.execute('INSERT INTO fa_actor VALUES(?,?,?,?,?,?,?,?)',
                            ('test',who,'#-4,-3',json.dumps(self.dest),'trail','old',28303,89))
        original=self.cat.roads.request
        for result in (j.PENDING,None):
            self.cat.roads.request=lambda *args,**kw:result
            expeditions.guide_party(self.db,'test',self.cat,self.actors)
            self.assertEqual(json.loads(expeditions.active(self.db,'test',self.leader)['route']),route)
        self.cat.roads.request=original
        for _ in range(2):
            expeditions.guide_party(self.db,'test',self.cat,self.actors)
        updated=expeditions.active(self.db,'test',self.leader)
        self.assertEqual(json.loads(updated['route']),[route[0],*route[-2:]])
        self.assertEqual(tuple(updated[k] for k in ('leg','joined','wage','earned','due')),(1,1,14,0,28303))
        party=self.db.execute('SELECT location,step FROM fa_actor').fetchall()
        self.assertEqual([tuple(a) for a in party],[('#-5,-2',90)]*2)


if __name__=='__main__':
    unittest.main()
