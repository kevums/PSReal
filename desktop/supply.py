"""Discover short overland food trades from loaded game records and current residents."""
import hashlib
import json
import math
from collections import defaultdict, deque

EGG = 'small kwama egg'
DEAD = 2147483647


def fraction(*parts):
    data='|'.join(map(str,parts)).encode()
    return int.from_bytes(hashlib.blake2s(data,digest_size=4).digest(),'big')/2**32


def cell_paths(start,end,points):
    """At most two shortest local corridors, through cells with a ground waypoint."""
    paths=[]
    for x_first in (False,True):
        queue=deque([(start,[start])])
        visited={start}
        while queue:
            cell,path=queue.popleft()
            if cell==end:
                if path not in paths:paths.append(path)
                break
            if len(path)>=6:continue
            x,y=map(int,cell[1:].split(','))
            choices=[(x,y+1),(x,y-1),(x+1,y),(x-1,y)]
            if x_first:choices=choices[2:]+choices[:2]
            for a,b in choices:
                nxt=f'#{a},{b}'
                if nxt in points and nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt,path+[nxt]))
    return paths


def discover(cat):
    points=defaultdict(list)
    for cell,nodes in cat.path_nodes.items():
        if cell.startswith('#'):
            for xyz in nodes:
                if xyz[2]>=0:points[cell].append((xyz,''))
    for cell,door,place,_ in cat.doors.values():
        ext,approach=cat.exits.get(place.casefold(),(cell,door))
        if ext==cell and approach[2]>=0 and math.dist(door,approach)<1400:
            # Use a named outdoor landmark where the traveler really can be found.
            name=place if ',' not in place else ''
            points[cell].append((approach,name))
    mines=[v for v in cat.doors.values() if v[2].lower().endswith('egg mine')]
    buyers=[(p,cat.doors[p['cell'].casefold()]) for p in cat.people.values()
            if p['job'].casefold()=='publican' and p['cell'].casefold() in cat.doors]
    lanes=[]
    for mine_cell,mouth,mine,_ in mines:
        workers=[p['id'] for p in cat.people.values() if p['job'].casefold()=='miner'
                 and p.get('available_for_work',True) and (p['cell'].split(',')[0].casefold()==mine.casefold()
                 or (p['cell']==mine_cell and math.dist(p['pos'],mouth)<3800))]
        if not workers:continue
        mine_exit=cat.exits.get(mine.casefold(),(mine_cell,mouth))
        start=mine_exit[1] if mine_exit[0]==mine_cell else mouth
        for buyer,(street,door,inn,_) in buyers:
            if math.dist(start,door)>36000:continue
            paths=cell_paths(mine_cell,street,points)
            for path in paths:
                legs=[(mine_cell,start,'outside '+mine)]
                for i,cell in enumerate(path[1:-1],1):
                    ideal=[start[j]+(door[j]-start[j])*i/(len(path)-1) for j in range(3)]
                    xyz,name=min(points[cell],key=lambda p:math.dist(p[0],ideal)-(1700 if p[1] else 0))
                    if name:label='beside the entrance to '+name
                    else:
                        region=cat.places.get(cell,{}).get('name','')
                        ns='north' if xyz[1]>door[1] else 'south'
                        ew='east' if xyz[0]>door[0] else 'west'
                        label='on the road '+ns+ew+' of '+inn.split(',')[0]
                        if region and not region.startswith('#') and region.casefold()!=inn.split(',')[0].casefold():label+=' in '+region
                    legs.append((cell,xyz,label))
                arrival=cat.exits.get(inn.casefold(),(street,door))
                step=arrival[1] if arrival[0]==street else door
                legs.extend([(street,step,'outside '+inn),(inn,(buyer['pos'][0]-75,buyer['pos'][1]-65,buyer['pos'][2]),'inside '+inn)])
                lanes.append((mine,tuple(workers),buyer['id'],legs))
    return lanes


def at_mine(row,mine,legs):
    cell,point,_=legs[0]
    return (row['location'].split(',')[0].casefold()==mine.casefold()
            or (row['location']==cell and math.dist(json.loads(row['pos']),point)<3800))


def shelf(db,c,actor):
    stock=json.loads(actor['goods']).get(EGG,0)
    base=db.execute('SELECT baseline FROM fa_shelf WHERE c=? AND actor=?',(c,actor['id'])).fetchone()
    if base:return stock+base[0]
    seen=db.execute('SELECT seen FROM fa_bag WHERE c=? AND id=?',(c,actor['id'])).fetchone()
    source='observed' if seen and seen[0] is not None else 'starting'
    row=db.execute("SELECT qty FROM fa_item WHERE c=? AND id=? AND ref='food_kwama_egg_01' AND source=?",(c,actor['id'],source)).fetchone()
    return stock+(row[0] if row else 0)


def demand(db,c,buyer):
    diners=db.execute('SELECT count(*) FROM fa_actor WHERE c=? AND location=? AND id!=? AND due!=? AND purse>=3',(c,buyer['origin'],buyer['id'],DEAD)).fetchone()[0]
    target=min(24,8+4*diners)
    return min(12,max(0,target-shelf(db,c,buyer)),buyer['purse']//2)


def choose(world,db,c,minute):
    """A feasible sale must beat staying home. Reject busy carriers and cash-poor or stocked inns."""
    available={}
    buyers={}
    staffed={}
    options=[]
    for mine,ids,keeper,legs in world.supply_lanes:
        if mine not in staffed:
            workers=[]
            for aid in ids:
                a=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                if a and a['due']!=DEAD and at_mine(a,mine,legs):workers.append(a)
            supply=db.execute('SELECT stock,stamp FROM fa_mine_stock WHERE c=? AND mine=?',(c,mine)).fetchone()
            if supply:
                stock,stamp=supply
                shifts=max(0,(minute-stamp)//180)
                if shifts:
                    stock=min(48,stock+min(shifts,48)*len(workers)*2)
                    db.execute('UPDATE fa_mine_stock SET stock=?,stamp=? WHERE c=? AND mine=?',(stock,stamp+180*shifts,c,mine))
            else:
                stock=min(36,len(workers)*12)
                db.execute('INSERT INTO fa_mine_stock VALUES(?,?,?,?)',(c,mine,stock,minute))
            staffed[mine]=stock
            available[mine]=[]
            for a in workers:
                if a['guard'] or a['activity'] in ('supper','delivery','forage','inquiry','shelter','fight','flee'):continue
                if db.execute('SELECT 1 FROM fa_cast WHERE c=? AND actor=? AND active=1 UNION ALL SELECT 1 FROM fa_trip WHERE c=? AND (leader=? OR partner=?)',(c,a['id'],c,a['id'],a['id'])).fetchone():continue
                hunger,fatigue,_=json.loads(a['needs'])
                if max(hunger,fatigue)<90:available[mine].append(a)
        if keeper not in buyers:
            b=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,keeper)).fetchone()
            buyers[keeper]=demand(db,c,b) if b and b['due']!=DEAD and b['location']==b['origin'] else 0
        qty=min(buyers[keeper],staffed[mine])
        if qty<3:continue
        distance=sum(math.dist(a[1],b[1]) for a,b in zip(legs[:-2],legs[1:-1]))
        for a in available[mine]:
            fatigue=json.loads(a['needs'])[1]
            interest=6*fraction(c,minute//90,a['id'],keeper,tuple(x[0] for x in legs))
            score=qty+interest+(100-fatigue)/35-distance/12000+min(3,max(0,55-a['purse'])/20)
            pickup=legs[0]
            if a['location']==pickup[0]:
                pickup=(pickup[0],json.loads(a['pos']),pickup[2])
            options.append((score,a['id'],keeper,mine,[pickup,*legs[1:]],qty))
    return max(options,key=lambda x:x[0]) if options else None


def spill_risk(batch,leg,legs,load,fatigue,weather):
    if load<3 or leg>=len(legs)-2:return False
    a,b=legs[leg-1][1],legs[leg][1]
    grade=abs(b[2]-a[2])/max(150,math.dist(a[:2],b[:2]))
    chance=.006+min(.08,grade*.3)+.0025*max(0,load-5)+.001*max(0,fatigue-50)
    if weather in (4,5,6,7,9):chance+=.12
    return fraction(batch,leg,'footing')<chance
