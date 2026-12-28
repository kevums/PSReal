"""Commit watched plans on evidence from the game. Keep journeys scoped to one save."""
import hashlib
import json
import math
import time

import errands
from roads import PENDING

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_journey(c TEXT,id TEXT,step INTEGER,cell TEXT,pos TEXT,seen REAL,
 minute INTEGER,phase TEXT,state TEXT,PRIMARY KEY(c,id));
CREATE INDEX IF NOT EXISTS fa_wayfarer ON fa_journey(c,cell);
"""
RIDES = ('boat','strider','passage')
SPECIAL = ('delivery','forage','trail','search','inquiry','supper','accused','scheme','argument','jailed','released')
SERVICES = ('trade','buy','pray','drink','social','supper','visit')
DEFER = ('buy','trade','drink','eat','pray','home','sit','shelter','visit',*RIDES)
DEAD = 2147483647


def exterior(point):
    return f'#{math.floor(point[0]/8192)},{math.floor(point[1]/8192)}'


def destination_name(cat,cell):
    name=cat.places.get(cell.casefold(),{}).get('name') or cell
    return '' if name.startswith('#') else name.split(',')[0].strip()[:78]


def close(first, second, distance, height=195):
    return abs(first[2]-second[2]) <= height and math.dist(first[:2],second[:2]) <= distance


def outside(cat, cell, pos):
    if cell.startswith('#'):
        return cell,pos
    key = cell.casefold()
    door = cat.doors.get(key)
    return cat.exits.get(key,door[:2] if door else None)


def slot(actor):
    return int.from_bytes(hashlib.blake2s(actor.encode(),digest_size=4).digest(),'little')


def stand(cat, cell, origin, actor, low, high, attempt=0):
    """A stable, separated walkable point, away from a door or transport spawn."""
    choices = sorted((math.dist(p,origin),p) for p in cat.path_nodes.get(cell.casefold(),())
                     if low <= math.dist(p[:2],origin[:2]) <= high and abs(p[2]-origin[2]) <= 265
                     and (not cell.startswith('#') or p[2]>0))
    if not choices:
        return origin
    return choices[(slot(actor)+attempt)%min(len(choices),5)][1]


def leave_platform(cat,cell,point,aid,attempt):
    target=stand(cat,cell,point,aid,285,1400,attempt)
    if target!=point or not cell.startswith('#'):
        return target
    # A stair can descend several hundred units before the next grid node.
    # Use the full authored grid, including points omitted from the UI sample.
    yaw=cat.arrival_yaw.get((cell.casefold(),tuple(point)))
    forward=(math.sin(yaw),math.cos(yaw)) if yaw is not None and math.isfinite(yaw) else None
    choices=[]
    for q in cat.roads.paths.get(tuple(map(int,cell[1:].split(','))),{}):
        dx,dy,dz=(a-b for a,b in zip(q,point))
        width=math.hypot(dx,dy)
        if not (q[2]>0 and 210<=width<=1350 and -min(720,width+140)<=dz<=190):
            continue
        alignment=(dx*forward[0]+dy*forward[1])/width if forward else 0
        choices.append((abs(width-440)+.25*abs(dz)-220*alignment,q))
    if choices:
        choices.sort()
        return choices[attempt%len(choices)][1]
    if forward:
        # Some docks have no grid. Walk in the service's arrival direction.
        # The local pathfinder still decides whether the ground is usable.
        for distance in (360,275,210):
            q=(point[0]+distance*forward[0],point[1]+distance*forward[1],point[2])
            if exterior(q)==cell:return q
    return point


def venue(cat, p, attempt=0):
    cell = p['location']
    point = json.loads(p['pos'])
    activity = p['activity']
    aid = p['id']
    partner = ''
    if activity in RIDES:
        point = leave_platform(cat,cell,point,aid,attempt)
    elif activity in SERVICES or (activity in ('home','shelter') and cell != p['origin']):
        stations = cat.stations.get(cell.casefold(),())
        if stations and activity in ('trade','buy','pray','drink'):
            counter,_,base = min(stations,key=lambda x:(not any(w in x[1].lower() for w in
                ('priest','monk','publican','merchant','trader','smith','pawnbroker')),math.dist(point,x[0])))
            partner = cat.station_ids.get((cell.casefold(),base),'')
            # Pick an accessible counter-side point instead of the vendor's own position.
            point = stand(cat,cell,counter,aid,82,315,attempt)
            if point == counter:
                point = stand(cat,cell,json.loads(p['pos']),aid,180,640,attempt)
        else:
            point = stand(cat,cell,point,aid,205,850,attempt)
    elif activity in ('hunt','herbs','explore','roam','search'):
        point = stand(cat,cell,point,aid,280,1400,attempt)
    elif activity=='trail' and cell.startswith('#'):
        region=cat.places.get(cell.casefold(),{}).get('region','')
        if any(stop==cell and close(point,spot,130) for stop,spot,_ in cat.stops.get(region,())):
            # An expedition meets near its carrier, with the platform itself
            # left free for paying passengers.
            point=stand(cat,cell,point,aid,125,325,attempt)
    elif activity=='rest' and cell.startswith('#'):
        point = stand(cat,cell,point,aid,95,225,attempt)
    return cell,point,partner


def walking_venues(cat):
    """Include settlements without a directly accessible inn or tavern."""
    venues=[v for k,v in cat.places.items() if v['kind']=='tavern' and k in cat.doors]
    covered={v['region'] for v in venues}
    for k,v in cat.places.items():
        if not k.startswith('#') or v['region'] in covered or v['name'].startswith('#'):
            continue
        if not (cat.stops.get(v['region']) or any(place['region']==v['region'] and
                place['kind'] in ('shop','temple','tavern') for place in cat.places.values())):
            continue
        candidates=[p for p in cat.path_nodes.get(k,()) if p[2]>0 and not any(
            stop==k and close(p,spot,600,400) for stop,spot,_ in cat.stops.get(v['region'],()))]
        if not candidates:
            continue
        venues.append(dict(v,pos=min(candidates,key=lambda p:math.dist(p,v['pos']))))
        covered.add(v['region'])
    return venues


def destinations(world, p, choices, rng):
    """Pick a walkable destination from installed venues, independent of sightings."""
    here = outside(world.catalog,p['location'],json.loads(p['pos']))
    if not here:
        return []
    candidates = []
    for place in choices:
        end = outside(world.catalog,place['cell'],place['pos'])
        if not end:
            continue
        length = math.dist(here[1],end[1])
        if 1500 < length <= 105000:
            candidates.append((length,place))
    candidates.sort(key=lambda option:option[0])
    # Prefer a neighboring settlement for a day trip, leaving longer routes possible.
    pool = candidates[:5] if rng.random()<.85 else candidates
    return [p for _,p in pool]


def save(db, c, p, cell, point, seen, minute, phase, state):
    db.execute('INSERT OR REPLACE INTO fa_journey VALUES(?,?,?,?,?,?,?,?,?)',
               (c,p['id'],p['step'],cell,json.dumps(point),seen,minute,phase,json.dumps(state,separators=(',',':'))))


def read(db,c,p):
    row = db.execute('SELECT * FROM fa_journey WHERE c=? AND id=? AND step=?',(c,p['id'],p['step'])).fetchone()
    return (row,json.loads(row['state'])) if row else (None,{})


def clear(db,c,aid):
    db.execute('DELETE FROM fa_journey WHERE c=? AND id=?',(c,aid))


def hold(db, c, p, minute, ctx):
    if not ctx.get('journeys') or p['guard'] or p['activity'] in SPECIAL or p['activity']=='duty':
        return False
    row,state = read(db,c,p)
    now = ctx.get('observed_at')
    if row and row['phase']=='done':
        return False
    if row and row['phase']=='road':
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?',(minute+3,c,p['id']))
        return True
    if now is not None:
        recent = db.execute('SELECT 1 FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                            (c,p['id'],now-24,now+1)).fetchone()
        if recent and (row or p['step']):
            if ctx.get('shelter') and p['activity'] not in ('shelter','home') and not (row and row['phase']=='boarding'):
                return False
            db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?',(minute+3,c,p['id']))
            return True
    return False


def settle(db,c,p,minute,state):
    """Apply a deferred meal, purchase, sale or fare once, after arrival."""
    if not state.pop('pending',False):
        return
    aid,kind,cell = p['id'],p['activity'],p['location']
    gold = p['purse']
    goods = json.loads(p['goods'])
    hunger,rest,company = json.loads(p['needs'])
    story = p['story']
    if kind in ('buy','trade','drink'):
        partner = db.execute("""SELECT * FROM fa_actor a WHERE c=? AND location=? COLLATE NOCASE AND id!=? AND due!=?
              AND NOT EXISTS(SELECT 1 FROM fa_journey j WHERE j.c=a.c AND j.id=a.id AND j.phase!='done')
              ORDER BY CASE WHEN a.id=? THEN 0 WHEN guard THEN 1 ELSE 2 END,id LIMIT 1""",
              (c,cell,aid,DEAD,state.get('partner',''))).fetchone()
        if kind in ('buy','drink'):
            price = 3 if kind=='buy' else 1
            if gold>=price:
                gold -= price
                if partner:
                    db.execute('UPDATE fa_actor SET purse=purse+? WHERE c=? AND id=?',(price,c,partner['id']))
                if kind=='buy':
                    goods['rations'] = goods.get('rations',0)+1
                    story = 'Bought provisions at '+cell+'.'
                    errands.remember(db,c,aid,'shop',cell,minute)
                else:
                    company=max(0,company-25)
                    story='Stopped for a drink at '+cell+'.'
        elif partner and partner['purse']>=2 and any(goods.values()):
            item=next(k for k in goods if goods[k]>0)
            stock=json.loads(partner['goods'])
            stock[item]=stock.get(item,0)+1
            goods[item]-=1
            gold+=2
            db.execute('UPDATE fa_actor SET purse=purse-2,goods=? WHERE c=? AND id=?',(json.dumps(stock),c,partner['id']))
            story='Sold '+item+' to '+partner['name']+'.'
    elif kind=='pray':
        rest=max(0,rest-20)
        company=max(0,company-10)
        story='Stopped to pray at '+cell+'.'
        errands.remember(db,c,aid,'temple',cell,minute)
    elif kind=='eat':
        food=next((k for k in ('rations','game meat','kwama egg','local herbs') if goods.get(k,0)),None)
        if food:
            goods[food]-=1
            hunger=max(0,hunger-65)
            story='Ate '+food+' from my pack.'
    elif kind in ('home','shelter','sit'):
        rest=max(0,rest-50)
    elif kind in RIDES:
        gold=max(0,gold-4)
        story='Arrived by '+{'boat':'boat','strider':'silt strider','passage':'guild guide'}[kind]+'.'
    elif kind=='visit':
        story='Reached '+cell+' on foot.'
    db.execute('UPDATE fa_actor SET purse=?,goods=?,needs=?,story=? WHERE c=? AND id=?',
               (gold,json.dumps(goods),json.dumps([hunger,rest,company]),story,c,aid))


def begin(db,c,p,minute,ctx,previous):
    """Reserve the route before the next decision, even in an unexplored cell."""
    if not ctx.get('journeys') or p['guard'] or p['activity'] in SPECIAL:
        return
    aid=p['id']
    live=ctx.get('observed_at')
    seen=db.execute('SELECT cell,pos,seen FROM fa_observation WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                    (c,aid,live-24,live+1)).fetchone() if live is not None else None
    if not seen and p['activity']!='visit':
        return
    cell,point=(seen[0],json.loads(seen[1])) if seen else (previous['location'],json.loads(previous['pos']))
    state={'pending':bool(seen and p['activity'] in DEFER)}
    save(db,c,p,cell,point,seen[2] if seen else 0,minute,'going' if seen else 'road',state)


def advance(world,db,c,minute,ctx,now):
    """Spread long-distance planning over updates. Simulated travelers occupy
    intermediate road cells, so they can be encountered anywhere en route."""
    if not ctx.get('journeys'):
        return
    cat=world.catalog
    db.execute("""DELETE FROM fa_journey WHERE c=? AND NOT EXISTS(
        SELECT 1 FROM fa_actor a WHERE a.c=fa_journey.c AND a.id=fa_journey.id AND a.step=fa_journey.step
        AND a.guard=0 AND a.due!=2147483647)""",(c,))
    db.execute("DELETE FROM fa_journey WHERE c=? AND phase='done' AND seen<?",(c,now-45))
    # A route may have started in a different cell. Never advance time past
    # the latest physical fix while the game can still see the resident.
    rows=db.execute("""SELECT j.* FROM fa_journey j WHERE j.c=? AND phase!='done' AND minute<? AND
        NOT EXISTS(SELECT 1 FROM fa_observation o WHERE o.c=j.c AND o.id=j.id AND o.seen BETWEEN ? AND ?)
        ORDER BY minute,id LIMIT 96""",(c,minute,now-24,now+1)).fetchall()
    started=time.monotonic()
    for row in rows:
        if time.monotonic()-started>.22:
            break
        p=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,row['id'])).fetchone()
        state=json.loads(row['state'])
        if p['activity'] in SPECIAL:
            clear(db,c,p['id'])
            continue
        if p['activity']=='visit':
            start=outside(cat,row['cell'],json.loads(row['pos']))
            end=outside(cat,p['location'],json.loads(p['pos']))
            if 'path' not in state and start and end:
                route=cat.roads.request(start[1],end[1])
                if route is PENDING:
                    continue
                state['path']=route
            if not start or not end or state.get('path') is None:
                abandon(db,c,p,row['cell'],json.loads(row['pos']),minute)
                continue
            path=state['path']
            leg=state.get('leg',0)
            point=start[1]
            budget=(minute-row['minute'])*225
            while leg<len(path) and budget>0:
                dest=path[leg]
                distance=math.dist(point,dest)
                if distance>budget:
                    point=[x+(y-x)*budget/distance for x,y in zip(point,dest)]
                    break
                budget-=distance
                point=dest
                leg+=1
            if leg<len(path):
                state['leg']=leg
                save(db,c,p,exterior(point),point,row['seen'],minute,'road',state)
                db.execute('UPDATE fa_actor SET due=max(due,?) WHERE c=? AND id=?',(minute+10,c,p['id']))
                continue
            db.execute('UPDATE fa_actor SET due=max(due,?) WHERE c=? AND id=?',(minute+25,c,p['id']))
        settle(db,c,p,minute,state)
        clear(db,c,p['id'])


def abandon(db,c,p,cell,pos,minute):
    clear(db,c,p['id'])
    db.execute("""UPDATE fa_actor SET activity='rest',location=?,pos=?,step=step+1,
               due=?,story='I could not get through. I stopped to choose another route.' WHERE c=? AND id=?""",
               (cell,json.dumps(pos),minute+6,c,p['id']))


def aim(cat,cell,pos,destination,point,state):
    """Use the real connecting door. Separate approach, crossing and activity."""
    target=destination
    goal=point
    if cell.casefold()!=destination.casefold():
        if not cell.startswith('#'):
            link=cat.interior_links.get(cell.casefold(),{}).get(destination.casefold())
            if not link:
                link=outside(cat,cell,pos) or cat.interior_exit(cell,destination)
            return (*link,'door') if link else (cell,pos,'wait')
        if not destination.startswith('#'):
            door=cat.doors.get(destination.casefold())
            if not door:
                return cell,pos,'wait'
            target,goal=outside(cat,destination,point)
            if door[0]==cell and (close(pos,goal,320,330) or close(pos,door[1],320,460)):
                return destination,point,'door'
    if cell.startswith('#') and target.startswith('#'):
        marker=[target,*map(round,goal)]
        if state.get('goal')!=marker or (cat.roads.tiles and state.get('planner')!=2):
            for k in ('path','leg','avoid','request_start','barrier'):
                state.pop(k,None)
            state['goal']=marker
            state['planner']=2
        distance=math.dist(pos,goal)
        # A narrow approach is often the hardest part. Even within the same
        # cell, check the walk to the return spawn rather than the door pivot.
        if distance>(320 if cat.roads.tiles else 3250) or 'path' in state:
            if 'path' not in state:
                origin=state.setdefault('request_start',pos)
                barrier=state.get('barrier')
                extra={'barrier':barrier} if barrier and barrier[2] else {}
                route=cat.roads.request(origin,goal,state.get('avoid',()),watched=True,**extra)
                if route is PENDING:
                    return cell,pos,'wait'
                state.pop('request_start',None)
                state['path']=route
                state['leg']=0
            path=state['path']
            if path is None and distance>(850 if cat.roads.tiles else 5200):
                return cell,pos,'wait'
            if path:
                leg=state.get('leg',0)
                # The local pathfinder can round an inaccessible waypoint
                # and already be at the next turn when the console reports.
                for ahead in range(leg,min(leg+4,len(path))):
                    if close(pos,path[ahead],105 if cat.roads.tiles else 245,145 if cat.roads.tiles else 220):
                        leg=ahead+1
                state['leg']=leg
                if leg<len(path):
                    return exterior(path[leg]),path[leg],'walk'
    return target,goal,'act' if destination.casefold()==target.casefold() else 'walk'


def crowd_plan(witnesses,party,lingering,player=None):
    """One walk target per resident. Give a followed party first choice of exits."""
    return dict(actors=witnesses, priority=set(party or ()), slow=lingering,
                player=player, reserved=[], yield_to={})


def neighbors(crowd,cell,pos,aid):
    if not crowd:
        return {}
    points={}
    for other,raw in crowd['actors'].items():
        if other==aid or not (raw['cell']==cell or
                (cell.startswith('#') and raw['cell'].startswith('#'))):
            continue
        if close(pos,raw['pos'],1050,550):
            points[other]=raw['pos']
    if crowd['player'] is not None:
        points[None]=crowd['player']
    return points


def obstructs(start,end,other):
    """Distance to the walking corridor, including its height on a stair.
    Allow movement out of an existing overlap when facing away from it.
    """
    dx,dy=end[0]-start[0],end[1]-start[1]
    t=((other[0]-start[0])*dx+(other[1]-start[1])*dy)/max(1,dx*dx+dy*dy)
    if t<=0:
        return False
    q=[a+min(t,1)*(b-a) for a,b in zip(start,end)]
    return close(q,other,77,138)


def sidestep(cat,cell,pos,goal,blocked,previous,aid,attempt,overland=False):
    """Pick a clear branch on this level. Keep following a stair past its
    first bend so the next path request doesn't lead back to the same landing.
    The console still has to walk every point with normal collision enabled.
    """
    graph={}
    if cell.startswith('#'):
        graph=cat.roads.paths.get(tuple(map(int,cell[1:].split(','))),{})
    def clear(a,b):
        return not any(close(b,q,92,150) or obstructs(a,b,q) for q in blocked)
    def score(p):
        repeat=any(close(p,q,120,125) for q in previous)
        return (repeat,math.dist(pos,p)+.55*math.dist(p,goal)+abs(p[2]-pos[2]),tuple(p))
    def valid(q):
        distance=math.dist(q[:2],pos[:2])
        return (124<=distance<=685 and abs(q[2]-pos[2])<=min(205,distance*.65)
                and (not cell.startswith('#') or q[2]>0) and clear(pos,q))
    nearby=[p for p in (graph or cat.path_nodes.get(cell.casefold(),())) if valid(p)]
    if nearby and any(not score(q)[0] for q in nearby):
        first=min(nearby,key=score)
        path=[first]
        # Only extend along actual links, never to a point under the platform.
        for _ in range(2):
            last=path[-1]
            onward=[q for q in graph.get(tuple(last),()) if q not in path and
                    math.dist(q,last)<=530 and abs(q[2]-last[2])<=230 and
                    math.dist(q,pos)>math.dist(last,pos)+75 and clear(last,q)]
            if not onward:
                break
            path.append(min(onward,key=score))
        return path
    dx,dy=goal[0]-pos[0],goal[1]-pos[1]
    length=math.hypot(dx,dy)
    if length<1:
        dx,dy,length=0,1,1
    if overland and cell.startswith('#'):
        # In open country a short sidestep can leave the walker on the same
        # side of a boulder. Pick a lateral target at a comparable elevation
        # from the road worker's already decoded terrain. Never start a tile
        # load or change its cache in the game-facing thread.
        tile=cat.roads.decoded.get(tuple(map(int,cell[1:].split(','))))
        if tile:
            x,y=round(pos[0]/256),round(pos[1]/256)
            sides=[]
            for i in range(x-3,x+4):
                for k in range(y-3,y+4):
                    z,_=tile[0].get((i,k),(0,0))
                    if z<=0 or abs(z-pos[2])>205:continue
                    q=(i*256,k*256,z)
                    width=math.dist(q[:2],pos[:2])
                    forward=((q[0]-pos[0])*dx+(q[1]-pos[1])*dy)/length
                    if not (480<=width<=810 and abs(forward)<width*.53 and clear(pos,q)):continue
                    if any(close(q,p,285,210) for p in previous):continue
                    sides.append((abs(width-635)+abs(z-pos[2])-.45*forward,q))
            if sides:
                return [min(sides)[1]]
    # Interiors and modded areas sometimes have no path grid. Use short,
    # alternating local walk requests. Never transfer the actor to the target.
    sign=1 if (slot(aid)+attempt)%2 else -1
    candidates=[]
    for side,forward in ((sign,0),(-sign,0),(0,-1),(sign,-1),(-sign,-1)):
        q=(pos[0]+(dx*forward-dy*side)*180/length,
           pos[1]+(dy*forward+dx*side)*180/length,pos[2])
        if (not cell.startswith('#') or exterior(q)==cell) and clear(pos,q):
            candidates.append(q)
    candidates.sort(key=lambda p:any(close(p,x,90) for x in previous))
    return candidates[:1]


def remember_barrier(state,pos,target):
    """Widen a failed outdoor approach only after more than one physical stall."""
    barrier=state.get('barrier')
    if not barrier or math.dist(pos[:2],barrier[:2])>max(1850,barrier[2]+620):
        state['barrier']=[round((x+y)/2) for x,y in zip(pos[:2],target[:2])]+[0]
        return
    # Do not fence off the destination itself or the final door approach.
    limit=round(math.dist(barrier[:2],state['goal'][1:3]))-750
    barrier[2]=max(0,min(4600,limit,barrier[2]+1100 if barrier[2] else 1750))


def recover(cat,p,raw,goal,mode,state,now,crowd):
    """Track a physical fix, separately from the scheduled trip and its payment."""
    aid,cell,pos=p['id'],raw['cell'],raw['pos']
    yielding=crowd and not state.get('bypass') and crowd['yield_to'].get(aid)
    if raw.get('speaking') or raw.get('motion')=='seated' or raw.get('guard'):
        state['fix']=[cell,pos,now]
        return
    others=neighbors(crowd,cell,pos,aid)
    blocked=list(others.values())+(crowd['reserved'] if crowd else [])
    path=state.get('bypass',[])
    # The old single-point detour may be present in an existing campaign.
    if not path and state.get('detour'):
        path=[state.pop('detour')]
    last=state.get('fix')
    if not last or last[0]!=cell or now<last[2] or now-state.get('observed',now)>30:
        state['fix']=[cell,pos,now]
        state['observed']=now
        state.pop('bypass',None)
        path=[]
        if not yielding:
            return
    elif math.dist(pos,last[1])>=90:
        # Crossing a spot repeatedly can otherwise reset a stalled trip forever.
        if (not state.get('towards') or not close(goal,state['towards'],80) or
                math.dist(pos,goal)+35<math.dist(last[1],goal)):
            state['fix']=[cell,pos,now]
    state['observed']=now
    state['towards']=goal
    if not path and not yielding and ((mode=='wait' and 'request_start' in state) or
            (mode in ('act','walk') and close(pos,goal,155 if mode=='act' else 90,170))):
        state['fix']=[cell,pos,now]
        return
    while path and close(pos,path[0],108,120):
        path.pop(0)
        state['fix']=[cell,pos,now]
        if not path:
            state.pop('bypass',None)
            state.pop('request_start',None)
            state.pop('attempt',None)
            return
    contact=[a for a,q in others.items() if close(q,pos,175,140)]
    elapsed=now-state['fix'][2]
    if not yielding and elapsed < (7 if contact or path or (crowd and aid in crowd['priority']) else 14):
        if path:
            state['bypass']=path
            return path[0]
        return
    if not yielding and crowd:
        for other in contact:
            if not other or other in crowd['priority'] or other not in crowd['slow']:
                continue
            if aid in crowd['priority'] or aid<other:
                crowd['yield_to'].setdefault(other,pos)
    tries=state.get('attempt',0)+1
    state.update(attempt=tries,fix=[cell,pos,now])
    if tries>=4 and p['activity'] not in SPECIAL and not yielding:
        state.pop('bypass',None)
        return
    old=state.pop('path',None)
    leg=state.pop('leg',0)
    state.pop('request_start',None)
    if old and leg<len(old):
        state['avoid']=(state.get('avoid',[])+[old[leg]])[-4:]
        if not contact and not yielding and cell.startswith('#') and state.get('goal'):
            remember_barrier(state,pos,old[leg])
    elif cell.startswith('#') and state.get('goal') and not contact and not yielding:
        # Preserve the safe doorstep. Fence the approach that failed instead
        # of the destination itself, even when this was the very last leg.
        if math.dist(pos,goal)>250:
            state['avoid']=(state.get('avoid',[])+[pos])[-4:]
    if yielding:
        goal=[2*x-y for x,y in zip(pos,yielding)]
    previous=state.get('tried',[])
    path=sidestep(cat,cell,pos,goal,blocked,previous,aid,tries,
                  overland=bool(old and leg<len(old) and not contact and not yielding))
    # The wall may be well before the target. After backing away, avoid
    # returning to the same obstruction via a different distant waypoint.
    if (path and not contact and not yielding and old and leg<len(old) and
            math.dist(pos,old[leg])>290 and math.dist(pos,path[-1])>380):
        state['avoid']=(state['avoid']+[pos])[-4:]
    state['bypass']=path
    if path:
        state['tried']=(previous+path[:1])[-4:]
        return path[0]


def command(world,db,c,p,raw,minute,now,crowd=None,*,ticket=None,transient=None):
    """An expedition ticket borrows the ordinary boarding sequence, without
    replacing the mission, settling a second activity or moving its clock.
    Return None to hand control back after clearing the dock or a failed ticket.
    """
    cat=world.catalog
    cell,pos=raw['cell'],raw['pos']
    aid,kind,step=p['id'],p['activity'],p['step']
    if transient is None:
        row,state=read(db,c,p)
        phase=row['phase'] if row else 'going'
    else:
        # An engine escort has no scheduled resident activity to settle.
        assert ticket
        state=transient
        phase=state.get('_phase','going')
    def record(status):
        if transient is not None:state['_phase']=status
        else:save(db,c,p,cell,pos,now,minute,status,state)
    if phase=='road':
        phase='going'
        state.pop('path',None)
        state.pop('leg',None)
    dest,goal,partner=venue(cat,p,state.get('attempt',0))
    state['partner']=partner
    if kind=='visit':
        state['destination']=destination_name(cat,dest) if dest.startswith('#') else dest
    if kind in RIDES:
        state['destination']=destination_name(cat,dest)
        landing=json.loads(p['pos'])
        arrived=phase in ('clear','done') or (cell.casefold()==dest.casefold() and close(pos,landing,2400,700))
        if arrived:
            if phase not in ('clear','done'):
                for key in ('fix','attempt','detour','avoid','path','leg','goal','request_start','waiting','since'):
                    state.pop(key,None)
                dest,goal,partner=venue(cat,p)
            phase='clear' if phase!='done' else phase
            if ticket and close(pos,goal,150,160):
                return
        else:
            links=cat.carriers.get((kind,dest.casefold()),())
            options=[a for a in links if math.dist(a[2],landing)<5 and (not ticket or a[3]==ticket['master'])]
            if not options:
                if ticket:return
                abandon(db,c,p,cell,pos,minute)
                return cell,pos,'wait',''
            vicinity=outside(cat,cell,pos)
            def distance(stop):
                if stop[0].casefold()==cell.casefold():
                    return math.dist(stop[1],pos)
                location=outside(cat,*stop[:2])
                return 1e6 if not location or not vicinity else 4000+math.dist(location[1],vicinity[1])
            master=min(options,key=distance)
            stop,operator,_,partner,_=master
            if cell.casefold()==stop.casefold() and close(pos,operator,218,150):
                if raw.get('speaking') or now<state.get('waiting',now):
                    state['waiting']=now
                if now-state.setdefault('waiting',now)>35:
                    # A missing operator, changed route or obstructed boarding
                    # must not strand a passenger or charge them a fare.
                    if ticket:return
                    abandon(db,c,p,cell,pos,minute)
                    return cell,pos,'wait',''
                if raw.get('boarding')==step:
                    state.setdefault('since',now)
                    mode='ride' if now-state['since']>=6 else 'board'
                else:
                    state.pop('since',None)
                    mode='board'
                record('boarding')
                if mode=='ride':
                    return dest,landing,mode,partner
                return stop,operator,mode,partner
            dest=stop
            state.pop('waiting',None)
            state.pop('since',None)
            goal=stand(cat,stop,operator,aid,65,165)
            if goal==operator:
                dx,dy=pos[0]-operator[0],pos[1]-operator[1]
                scale=96/max(1,math.hypot(dx,dy))
                goal=(operator[0]+dx*scale,operator[1]+dy*scale,operator[2])
            phase='going'
    at_goal=cell.casefold()==p['location'].casefold()
    if not ticket and kind not in SPECIAL and phase!='done' and at_goal and raw.get('arrived')==step and (kind not in RIDES or phase=='clear'):
        settle(db,c,p,minute,state)
        phase='done'
        # A traveler should move on promptly once clear of the landing.
        wait=6 if kind in RIDES else 20 if kind=='visit' else 12
        db.execute('UPDATE fa_actor SET due=? WHERE c=? AND id=?',
                   (minute+wait if kind in RIDES else max(min(p['due'],minute+65),minute+wait),c,aid))
    bypass=bool(state.get('bypass')) and not raw.get('speaking')
    if kind in RIDES and phase in ('clear','done') and not bypass and cell.casefold()==dest.casefold():
        # The operator's exit is a short, authored move off a platform or
        # dock. A LAND anchor could be below the boarding surface.
        target,point,mode=dest,goal,'act'
    elif bypass:
        target,point,mode=cell,state['bypass'][0],'walk'
    else:
        target,point,mode=aim(cat,cell,pos,dest,goal,state)
    if phase!='done' or (crowd and aid in crowd['yield_to']) or state.get('bypass'):
        side=recover(cat,p,raw,point,mode,state,now,crowd)
        if side is not None:
            if crowd:
                crowd['reserved'].append(side)
            record(phase if phase in ('done','clear') else 'detour')
            return cell,side,'walk',''
        if state.get('attempt',0)>=4 and kind not in SPECIAL and not state.get('bypass') and phase!='done':
            if ticket:return
            abandon(db,c,p,cell,pos,minute)
            return cell,pos,'wait',''
        if bypass and not state.get('bypass'):
            target,point,mode=aim(cat,cell,pos,dest,goal,state)
    if kind in RIDES and (phase=='going' or ticket) and mode=='act':
        mode='walk'
    if phase not in ('done','clear'):
        phase={'walk':'walking','door':'door','wait':'blocked','act':'going'}[mode]
    record(phase)
    return target,point,mode,partner


def report(db,c,actor):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_journey'").fetchone():
        return ''
    r=db.execute('''SELECT j.phase,j.state,a.location,a.activity FROM fa_journey j
        JOIN fa_actor a USING(c,id,step) WHERE j.c=? AND j.id=?''',(c,actor)).fetchone()
    if not r:
        return ''
    phase,data,destination,kind=r
    if kind in SPECIAL:
        return ''
    place=json.loads(data).get('destination') or (destination if not destination.startswith('#') else '')
    if phase=='done':
        if kind in RIDES:
            return "I've arrived"+(' in '+place if place else '')+"."
        if kind in ('buy','trade','pray','drink','eat','shelter','home'):
            return {'buy':"I stopped here for supplies.",'trade':"I came here to trade.",
                    'pray':"I stopped here to pray.",'drink':"I stopped here for a drink.",
                    'eat':"I stopped for a meal.",'shelter':"I've found shelter.",
                    'home':"I've come home."}[kind]
        return 'I reached '+place+'.' if place else "I've reached my stop."
    if phase=='boarding':
        which={'boat':'boat','strider':'silt strider','passage':'guild guide'}[kind]
        return "I'm taking the "+which+(" to "+place if place else "")+"."
    if phase=='clear':
        return "I've arrived. I'm leaving the stop now."
    if phase in ('blocked','detour'):
        return "I'm looking for a way around."
    if kind in RIDES:
        return "I'm heading to the "+{'boat':'docks','strider':'silt strider','passage':'guild guide'}[kind]+(" for a trip to "+place if place else "")+'.'
    if place:
        return "I'm on my way to "+place+(' on foot.' if kind=='visit' else '.')
    return ''
