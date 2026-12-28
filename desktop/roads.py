"""Overland itineraries from TES3 heightfields, painted roads and authored path grids.

Only the companion does long distance planning. OpenMW remains responsible for
walking and collision around buildings, trees and other actors on each leg.
"""
from collections import defaultdict, OrderedDict
import heapq
import math
import struct
import threading
from obstacles import Rocks

PENDING=object()


class Roads:
    def __init__(self,background=False):
        self.background=background
        self.lock=threading.Lock()
        self.queue=OrderedDict()
        self.results=OrderedDict()
        self.busy=None
        self.tiles = {}
        self.paths = {}
        self.decoded = {}
        self.recent = {}
        self.rocks = Rocks()
        self.heights = {}

    def request(self,start,end,avoid=(),*,watched=False,barrier=()):
        """Keep long searches outside SQLite transactions and console timeouts."""
        if not self.background:
            return self.route(start,end,avoid,barrier)
        key=(tuple(map(round,start)),tuple(map(round,end)),tuple(tuple(p) for p in avoid),tuple(barrier))
        with self.lock:
            if key in self.results:
                self.results.move_to_end(key)
                return self.results[key]
            if key!=self.busy:
                if key not in self.queue and len(self.queue)>=(36 if watched else 16):
                    return PENDING
                self.queue[key]=None
                if watched:self.queue.move_to_end(key,last=False)
            if self.busy is None:
                self.busy=key
                self.queue.pop(key,None)
                threading.Thread(target=self._work,daemon=True,name="PSReal routes").start()
        return PENDING

    def _work(self):
        while True:
            key=self.busy
            try:
                result=self.route(*key)
            except (ValueError,OverflowError,struct.error,IndexError):
                result=None
            with self.lock:
                self.results[key]=result
                if len(self.results)>512:self.results.popitem(last=False)
                if not self.queue:
                    self.busy=None
                    return
                self.busy,_=self.queue.popitem(last=False)

    def land(self, data, roads):
        if len(data.get(b'INTV', b'')) != 8:
            return
        key = struct.unpack('<ii', data[b'INTV'])
        if b'DELE' in data:
            self.tiles.pop(key, None)
            return
        height, paint = self.tiles.get(key, (None, bytes(256)))
        if len(data.get(b'VHGT', b'')) >= 4229:
            height = data[b'VHGT']
        if len(data.get(b'VTEX', b'')) == 512:
            # TES3 stores textures as sixteen 4x4 blocks, indexed from 1.
            paint = bytes(n in roads for n in struct.unpack('<256H', data[b'VTEX']))
        if height:
            self.tiles[key] = (height, paint)

    def grid(self, x, y, points, links):
        # Preserve authored crossings even when the terrain below is underwater.
        if len(links) % 4:
            return
        local = list(struct.iter_unpack('<iii x B xx', points))
        indices = iter(struct.iter_unpack('<I', links))
        graph = defaultdict(set)
        for i, (a, b, z, count) in enumerate(local):
            for _ in range(count):
                j, = next(indices, (len(local),))
                if j >= len(local) or i == j:
                    continue
                u, v, w, _ = local[j]
                if min(z,w) < 0 or not all(0 <= k < 8192 for k in (a,b,u,v)):
                    continue
                one = (a+x*8192, b+y*8192, z)
                two = (u+x*8192, v+y*8192, w)
                if math.dist(one,two) <= 2200:
                    graph[one].add(two)
                    graph[two].add(one)
        self.paths[x,y] = graph

    def tile(self, key):
        if key in self.decoded:
            return self.decoded[key]
        # One lattice point every 256 world units. Heights are delta encoded
        # on a 65x65 grid, including the next cell's first row and column.
        x,y = key
        nodes = {}
        if key in self.tiles:
            raw, paint = self.tiles[key]
            full=[]
            height = struct.unpack_from('<f', raw)[0]
            delta = memoryview(raw)[4:].cast('b')
            if math.isfinite(height):
                for j in range(64):
                    height += delta[65*j]
                    h = height
                    for i in range(64):
                        if i:
                            h += delta[65*j+i]
                        u,v = i//4,j//4
                        road = paint[64*(v//4)+16*(u//4)+4*(v%4)+u%4]
                        full.append((int(h*8),road))
                        if j & 1 or i & 1 or h < 1 or h > 24000:
                            continue
                        nodes[x*32+i//2,y*32+j//2] = (int(h*8),road)
            if full:self.heights[key]=full
        grid = self.paths.get(key,{})
        nearby = defaultdict(list)
        for point in grid:
            nearby[point[0]//256,point[1]//256].append(point)
        if len(self.decoded) >= 160:
            expired=next(iter(self.decoded))
            self.decoded.pop(expired)
            self.heights.pop(expired,None)
        self.decoded[key] = nodes,grid,nearby
        return nodes,grid,nearby

    def around(self, a, b, radius=1):
        for x in range(a-radius,a+radius+1):
            for y in range(b-radius,b+radius+1):
                terrain,_,near = self.tile((x//32,y//32))
                entry = terrain.get((x,y))
                if entry:
                    yield (x*256,y*256,entry[0]),entry[1]
                for p in near.get((x,y),()):
                    yield p,True

    def anchor(self, point):
        a,b = (round(t/256) for t in point[:2])
        candidates = [(math.dist(point,p)+abs(point[2]-p[2])-(60 if road else 0),p)
                      for p,road in self.around(a,b,3) if abs(p[2]-point[2]) < 430]
        return min(candidates)[1] if candidates else None

    def walkway(self, p, avoid):
        # A LAND sample can be inside a house or below a platform. Favor an
        # authored walking node on that level for the engine's actual goal.
        grid=self.paths.get((p[0]//8192,p[1]//8192))
        if not grid or p in grid:
            return p
        choices=((math.dist(p,q)+abs(p[2]-q[2]),q) for q in grid
                 if len(grid[q])!=1 and abs(p[2]-q[2])<185 and math.dist(p,q)<590 and
                 not any(math.dist(q,blocked)<290 for blocked in avoid))
        return min(choices,default=(0,p))[1]

    def route(self, start, end, avoid=(), barrier=()):
        """Return successive walking targets, excluding the exact endpoint.
        None means that no credible connected overland route was found.
        """
        if self.tiles:
            from trail import plan
            return plan(self,start,end,avoid,barrier)
        first,last = self.anchor(start),self.anchor(end)
        if not first or not last:
            return None
        key = first,last,tuple(tuple(p) for p in avoid),tuple(barrier)
        if key in self.recent:
            return self.recent[key]
        raw=self.search(first,last,avoid,barrier)
        if not raw and barrier:
            # A pass or bridge may be the only connection to the destination.
            barrier=()
            raw=self.search(first,last,avoid)
        result=None
        if raw:
            # Preserve corners and bridge approaches without pausing at
            # every terrain sample. Leave the exact endpoint to the caller.
            result=[]
            origin=start
            for i in range(1,len(raw)):
                q=raw[i]
                if math.dist(origin,q)>1050 or (i>1 and math.dist(origin,raw[i-1])>355 and
                        math.dist(origin,raw[i-1])+math.dist(raw[i-1],q)-math.dist(origin,q)>44):
                    origin=raw[i-1]
                    result.append(origin)
            if math.dist(origin,end)>450:
                result.append(last)
            targets=[]
            for index,point in enumerate(result):
                target=self.walkway(point,avoid)
                previous=targets[-1] if targets else start
                if barrier and math.dist(target[:2],barrier[:2])<min(barrier[2],math.dist(previous[:2],barrier[:2])):
                    target=point
                following=result[index+1] if index+1<len(result) else end
                if max(math.dist(previous,target),math.dist(target,following))>2150:
                    target=point
                if math.dist(previous,target)>175:
                    targets.append(target)
            result=tuple(targets)
        if len(self.recent)>=192:
            self.recent.pop(next(iter(self.recent)))
        self.recent[key] = result
        return result

    def search(self, first, last, avoid, barrier=()):
        # Search from both ends. A valley may be easy to leave through its
        # one pass, yet very expensive to find by flooding the other side.
        if first==last:
            return [first]
        fronts = []
        for p in (first,last):
            fronts.append(([(0,p)],{p:0},{p:None},set()))
        turn = 0
        while fronts[0][0] and fronts[1][0] and turn<48000:
            direction = turn&1
            queue,score,parent,closed = fronts[direction]
            other=fronts[1-direction][2]
            goal=first if direction else last
            _,p=heapq.heappop(queue)
            if p in closed:
                continue
            if p in other:
                left=[]
                while p:
                    left.append(p)
                    p=parent[p]
                p=other[left[0]]
                left.reverse()
                while p:
                    left.append(p)
                    p=other[p]
                return left[::-1] if direction else left
            turn+=1
            closed.add(p)
            a,b,z=p
            _,grid,_=self.tile((a//8192,b//8192))
            edges=grid.get(p,())
            neighbors=list(self.around(a//256,b//256))
            neighbors.extend((q,True) for q in edges)
            if barrier:
                cx,cy,radius=barrier
                # The traveler may be inside the failed area. Let the start
                # search back out, but never let the reverse search lead in.
                inside=(a-cx)**2+(b-cy)**2
            for q,road in neighbors:
                if q in closed:
                    continue
                dz=abs(z-q[2])
                width=math.hypot(a-q[0],b-q[1])
                if q not in edges and (width>400 or dz>max(42,width*.52)):
                    continue
                if avoid and q!=goal and any(math.dist(q,v)<290 for v in avoid):
                    continue
                if barrier:
                    radial=(q[0]-cx)**2+(q[1]-cy)**2
                    if radial<radius**2 and (direction or radial<=inside):
                        continue
                surface=1 if road else 2.65 if grid else 1.85
                cost=score[p]+width*surface+dz*(1 if road else 2)
                # A leaf on a platform or stair often ends at a wall. Prefer
                # a connected exit over guessing an onward step onto LAND.
                # Keep the link available if it's the only way through.
                if q not in edges and (len(edges)==1 or len(grid.get(q,()))==1):
                    cost+=1900
                if cost>=score.get(q,math.inf):
                    continue
                score[q]=cost
                parent[q]=p
                heapq.heappush(queue,(cost+2.6*math.dist(q,goal),q))
        return None
