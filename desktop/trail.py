"""Costed overland walks on the full 128-unit LAND grid and TES3 path links."""
import heapq
import math


class Trail:
    def __init__(self, roads, avoid, barrier):
        self.roads=roads
        self.avoid=avoid
        self.barrier=barrier
        self.ground={}
        self.margins={}

    def land(self,i,j):
        key=(i,j)
        if key not in self.ground:
            cell=(i//64,j//64)
            if cell not in self.roads.heights:
                self.roads.tile(cell)
            data=self.roads.heights.get(cell)
            self.ground[key]=data[(j%64)*64+i%64] if data else (0,0)
        return self.ground[key]

    def margin(self,p):
        if p not in self.margins:
            self.margins[p]=self.roads.rocks.margin(*p)
        return self.margins[p]

    def grid(self,p):
        return self.roads.paths.get((p[0]//8192,p[1]//8192),{})

    def anchor(self,point):
        i,j=(round(v/128) for v in point[:2])
        options=[]
        for a in range(i-5,i+6):
            for b in range(j-5,j+6):
                z,road=self.land(a,b)
                if z<=0 or abs(z-point[2])>350:
                    continue
                p=(a*128,b*128,z)
                score=math.dist(p,point)+abs(z-point[2])*1.4
                if score<300 or self.margin(p)>=0:
                    options.append((score-35*road+max(0,-self.margin(p))*.8,p))
        for p,road in self.roads.around(i//2,j//2,3):
            if road and p in self.grid(p) and abs(p[2]-point[2])<350:
                options.append((math.dist(p,point)+abs(p[2]-point[2])-220,p))
        return min(options)[1] if options else None

    def nearby(self,p):
        i,j=p[0]//128,p[1]//128
        for a in (i-1,i,i+1):
            for b in (j-1,j,j+1):
                h,road=self.land(a,b)
                if h>0 and h<192000:
                    yield (a*128,b*128,h),road
        if self.roads.paths:
            for a in range(i//2-1,i//2+2):
                for b in range(j//2-1,j//2+2):
                    near=self.roads.tile((a//32,b//32))[2]
                    for q in near.get((a,b),()):
                        yield q,True

    def search(self,first,last):
        if first==last:
            return [first]
        fronts=[([(0,p)],{p:0},{p:None},set()) for p in (first,last)]
        # Across many cells, bias the frontier toward the other end to
        # avoid flooding entire valleys on both sides of a mountain range.
        long=math.dist(first,last)>32000
        bias=10.0 if long else 3.35
        turn=0
        while fronts[0][0] and fronts[1][0] and turn<(92000 if long else 52000):
            direction=turn&1
            queue,cost,parent,closed=fronts[direction]
            other=fronts[1-direction][2]
            dest=first if direction else last
            _,p=heapq.heappop(queue)
            if p in closed:
                continue
            if p in other:
                q=p
                points=[]
                while p:
                    points.append(p)
                    p=parent[p]
                points.reverse()
                q=other[q]
                while q:
                    points.append(q)
                    q=other[q]
                return points[::-1] if direction else points
            closed.add(p)
            turn+=1
            grid=self.grid(p)
            edges=grid.get(p,())
            margin=self.margin(p)
            x,y,z=p
            neighbors=list(self.nearby(p))
            neighbors.extend((q,True) for q in edges)
            for q,road in neighbors:
                if q in closed:
                    continue
                width=math.hypot(x-q[0],y-q[1])
                dz=abs(z-q[2])
                linked=q in edges
                if not linked and (width>275 or dz>max(32,width*.6)):
                    continue
                if self.avoid and q!=dest and any(math.dist(q,v)<210 for v in self.avoid):
                    continue
                if self.barrier:
                    cx,cy,r=self.barrier
                    d=(q[0]-cx)**2+(q[1]-cy)**2
                    if d<r*r and (direction or d<=(x-cx)**2+(y-cy)**2):
                        continue
                if linked:
                    # Keep authored bridges and stairs even high over LAND.
                    weight=width+dz*.65
                else:
                    height=self.margin(q)
                    # A fix on a boulder may already be in its estimated
                    # footprint. Only let that endpoint back out toward air.
                    if height<0 and height<=margin:
                        continue
                    mid=((x+q[0])*.5,(y+q[1])*.5,(z+q[2])*.5)
                    clearance=self.margin(mid)
                    if clearance<min(0,margin)-4:
                        continue
                    surface=1.32 if road else 3.85 if grid else 2.38
                    weight=width*surface+dz*3+max(0,dz-.23*width)*10
                    if min(height,clearance)<69:
                        weight+=max(0,69-min(height,clearance))*2
                    if len(edges)==1 or len(grid.get(q,()))==1:
                        weight+=1700
                    # Do not bridge a diagonal ravine or cut across a ridge.
                    if abs(x-q[0])==128 and abs(y-q[1])==128:
                        a=self.land(x//128,q[1]//128)[0]
                        b=self.land(q[0]//128,y//128)[0]
                        if min(a,b)<=0 or abs(a+b-z-q[2])>145:
                            continue
                        weight+=max(0,abs(a-b)-95)*4
                score=cost[p]+weight
                if score>=cost.get(q,math.inf):
                    continue
                cost[q]=score
                parent[q]=p
                heapq.heappush(queue,(score+bias*math.dist(q,dest),q))

    def straight(self,a,b):
        """Never smooth through an obstacle or across a connected bend."""
        edges=self.grid(a).get(a,())
        if b in edges:
            return True
        width=math.dist(a[:2],b[:2])
        if width>850 or abs(a[2]-b[2])>max(55,width*.6):
            return False
        count=max(1,math.ceil(width/55))
        last=self.margin(a)
        prev=a[2]
        for i in range(1,count+1):
            t=i/count
            x,y,z=(u+t*(v-u) for u,v in zip(a,b))
            gx,gy=x/128,y/128
            ix,iy=math.floor(gx),math.floor(gy)
            dx,dy=gx-ix,gy-iy
            ground=((1-dy)*((1-dx)*self.land(ix,iy)[0]+dx*self.land(ix+1,iy)[0])+
                    dy*((1-dx)*self.land(ix,iy+1)[0]+dx*self.land(ix+1,iy+1)[0]))
            if ground<=0 or abs(ground-z)>70 or abs(ground-prev)>max(42,width/count*.6):
                return False
            prev=ground
            clearance=self.roads.rocks.margin(x,y,ground)
            if clearance<0 and clearance<=last:
                return False
            last=clearance
            if self.avoid and any(math.dist((x,y,z),v)<195 for v in self.avoid):
                return False
            if self.barrier:
                cx,cy,r=self.barrier
                if math.hypot(x-cx,y-cy)<min(r,math.hypot(a[0]-cx,a[1]-cy)):
                    return False
        return True

    def simplify(self,start,raw,end):
        points=[tuple(start),*raw,tuple(end)]
        out=[]
        i=0
        while i<len(points)-1:
            best=i+1
            length=0
            for j in range(i+1,min(i+10,len(points))):
                a,b=points[j-1],points[j]
                length+=math.dist(a,b)
                if j>i+1 and (length>955 or length>math.dist(points[i],b)*1.1+8):
                    break
                if self.straight(points[i],b):
                    best=j
                if b in self.grid(b) and j>1:
                    break
            if best<len(points)-1 and math.dist(points[i],points[best])>55:
                out.append(points[best])
            i=best
        return tuple(out)


def plan(roads,start,end,avoid,barrier):
    key=(tuple(map(round,start)),tuple(map(round,end)),tuple(map(tuple,avoid)),tuple(barrier))
    if key in roads.recent:
        return roads.recent[key]
    t=Trail(roads,avoid,barrier)
    first,last=t.anchor(start),t.anchor(end)
    result=None
    if first and last:
        raw=t.search(first,last)
        if not raw and barrier:
            t.barrier=()
            raw=t.search(first,last)
        if raw:
            result=t.simplify(start,raw,end)
    if len(roads.recent)>=192:
        roads.recent.pop(next(iter(roads.recent)))
    roads.recent[key]=result
    return result
