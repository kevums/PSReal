"""Read placed TES3 residents, safe arrival points and actual transport links from Morrowind.esm."""
from collections import defaultdict, deque
from pathlib import Path
import re
import struct
from fieldwork import PLANTS
from errands import worship
from roads import Roads
import obstacles


def fields(data):
    pos = 0
    while pos + 8 <= len(data):
        tag, size = struct.unpack_from('<4sI', data, pos)
        pos += 8
        if size > len(data) - pos:
            raise ValueError("Truncated TES3 subrecord")
        yield tag, data[pos:pos + size]
        pos += size


def string(data):
    return data.rstrip(b'\0').decode('cp1252', 'replace').strip()


def exterior(x, y):
    return f'#{int(x // 8192)},{int(y // 8192)}'


def category(name):
    text = name.casefold()
    if worship(name): return 'temple'
    if re.search(r'\b(?:tavern|club|inn|cornerclub|tradehouse|eight plates|council club)\b',text): return 'tavern'
    if any(x in text for x in ('trader', 'outfitter', 'smith', 'pawnbroker', 'market', 'alchemist', 'clothier', 'bookseller', 'armorer')): return 'shop'
    if any(x in text for x in ('cave','mine','tomb','grotto','cavern','stronghold')): return 'cave'
    return 'interior'


class Catalog:
    def __init__(self, folder=None, files=None):
        self.folder=folder
        self.people, self.places = {}, {}
        self.routes = defaultdict(list)
        self.roads = Roads(background=bool(folder))
        self.rock_models,self.rock_refs={},{}
        self.carriers = defaultdict(list)
        self.arrival_yaw = {}
        self.stations = defaultdict(list)
        self.station_ids = {}
        self.prisons = {}
        self.stops=defaultdict(list)
        self.doors, self.trails, self.items, self.path_nodes = {}, {}, {}, {}
        self.houses,self.background,self.definitions = {},{},{}
        self.patches=defaultdict(list)
        self.plant_refs={}
        self.exits={}
        self.interior_links=defaultdict(dict)
        self.files=tuple(('morrowind.esm',) if files is None else files)
        self.revisions=[]
        if folder and Path(folder).is_dir():
            available={p.name.casefold():p for p in Path(folder).iterdir() if p.suffix.lower() in ('.esm','.esp','.omwaddon','.omwgame') and p.is_file()}
            for index,name in enumerate(self.files):
                if name in available:
                    path=available[name];stat=path.stat()
                    self.revisions.append((name,stat.st_size,stat.st_mtime_ns))
                    self.read(path,index)
            bounds=obstacles.read_bounds(folder,self.files,self.rock_models.values())
            for base,point,scale in self.rock_refs.values():
                box=bounds.get(self.rock_models.get(base))
                if box:
                    self.roads.rocks.place(point,scale,box)
            self.rock_refs.clear()
            for (file_index,ref),(cell,base,herb,point) in self.plant_refs.items():
                self.patches[cell].append((f'{base}@{file_index}.{ref}',herb,point))
            self.plant_refs.clear()
            # A later plugin can change the NPC record without placing a new reference.
            for actor,p in list(self.people.items()):
                base=self.definitions.get(actor.rsplit('@',1)[0])
                if base is None:
                    del self.people[actor];continue
                p.update(stock=base['stock'],job=base['job'],name=base['name'],race=base['race'],faction=base['faction'])
                if base['personality'] is not None:p['personality']=base['personality']
                p['available_for_work']=base.get('available_for_work', True)
                p['guard']=p['guard'] or base['guard'] or 'guard' in base['job'].casefold()
                p['law']=p['law'] and not base['guard'] and 'guard' in base['job'].casefold()

    def interior_exit(self,cell,destination):
        # Some miners live several doors inside the works. Give the game the next real doorway.
        start=cell.casefold()
        queue=deque([(start,None)])
        seen={start}
        while queue:
            here,first=queue.popleft()
            for name,link in self.interior_links.get(here,{}).items():
                if name in seen:continue
                if name==destination.casefold() or name.startswith('#'):return first or link
                seen.add(name)
                queue.append((name,first or link))
        return None

    def read(self, path, index):
        npcs, refs, essential_quest, cells, entrances = self.definitions, [], set(), {}, {}
        masters=[]
        road_textures=set()
        topic=''
        with path.open('rb') as stream:
            if stream.read(4)!=b'TES3':return
            stream.seek(0)
            while header := stream.read(16):
                tag, size, _, _ = struct.unpack('<4sIII', header)
                if tag==b'TES3':
                    masters=[string(v).casefold() for k,v in fields(stream.read(size)) if k==b'MAST']
                    continue
                item_record=tag in (b'WEAP',b'ARMO',b'CLOT',b'INGR',b'ALCH',b'BOOK',b'MISC',b'APPA',b'LOCK',b'PROB',b'REPA',b'LIGH')
                if not item_record and tag not in (b'NPC_', b'CELL', b'INFO',b'DIAL',b'PGRD',b'LTEX',b'LAND',b'STAT'):
                    stream.seek(size, 1)
                    continue
                pairs = list(fields(stream.read(size)))
                if tag==b'STAT':
                    data=dict(pairs)
                    base=string(data.get(b'NAME',b'')).casefold()
                    model=string(data.get(b'MODL',b'')).casefold().replace('/','\\')
                    if 'rock' in model and b'DELE' not in data:
                        self.rock_models[base]=model
                    else:
                        self.rock_models.pop(base,None)
                elif tag==b'LTEX':
                    texture=dict(pairs)
                    if b'INTV' in texture and re.search(b'road|cobble|trail|footpath',texture.get(b'NAME',b'')+texture.get(b'DATA',b''),re.I):
                        road_textures.add(int.from_bytes(texture[b'INTV'],'little')+1)
                elif tag==b'LAND':
                    self.roads.land(dict(pairs),road_textures)
                elif item_record:
                    data=dict(pairs)
                    if b'NAME' in data and b'FNAM' in data:
                        self.items[string(data[b'NAME']).casefold()]=string(data[b'FNAM'])
                elif tag==b'PGRD':
                    data=dict(pairs)
                    if len(data.get(b'DATA',b''))<12:continue
                    x,y=struct.unpack_from('<ii',data[b'DATA'])
                    points=data.get(b'PGRP',b'')
                    label=string(data.get(b'NAME',b''))
                    if len(points)%16:continue
                    local=list(struct.iter_unpack('<iii4x',points))
                    # Exterior pathgrid coordinates are local to their 8192-unit cell.
                    if x or y or not label:
                        key=f'#{x},{y}';nodes=[(x*8192+a,y*8192+b,z) for a,b,z in local if 0<=a<8192 and 0<=b<8192]
                        self.roads.grid(x,y,points,data.get(b'PGRC',b''))
                        if nodes:self.trails[key]=min(nodes,key=lambda v:(v[0]-x*8192-4096)**2+(v[1]-y*8192-4096)**2)
                    else:key=label.casefold();nodes=local
                    if nodes:self.path_nodes[key]=nodes[::max(1,(len(nodes)+63)//64)]
                elif tag==b'DIAL':
                    topic=string(dict(pairs).get(b'NAME',b'')).casefold()
                elif tag == b'INFO':
                    d = dict(pairs)
                    if topic=='my background' and d.get(b'ONAM') and d.get(b'NAME'):
                        self.background.setdefault(string(d[b'ONAM']).casefold(),string(d[b'NAME'])[:220])
                    if b'ONAM' in d and re.search(rb'\b(journal|addtopic|startscript)\b', d.get(b'BNAM', b''), re.I):
                        essential_quest.add(string(d[b'ONAM']).casefold())
                elif tag == b'NPC_':
                    d = dict(pairs)
                    if b'DELE' in d:
                        self.definitions.pop(string(d.get(b'NAME',b'')).casefold(),None);continue
                    get = lambda key: string(d.get(key, b''))
                    flags = int.from_bytes(d.get(b'FLAG', b'')[:4], 'little')
                    ai = d.get(b'AIDT', bytes(12))
                    services = int.from_bytes(ai[8:12], 'little')
                    stats=d.get(b'NPDT',b'')
                    destinations = []
                    for i,(key,val) in enumerate(pairs):
                        if key != b'DODT' or len(val) < 12: continue
                        point = struct.unpack_from('<3f', val)
                        dest = string(pairs[i+1][1]) if i+1<len(pairs) and pairs[i+1][0]==b'DNAM' else exterior(*point[:2])
                        if len(val)>=24:
                            self.arrival_yaw[dest.casefold(),point]=struct.unpack_from('<f',val,20)[0]
                        destinations.append((dest, point))
                    npcs[get(b'NAME').casefold()] = dict(wire=get(b'NAME'),name=get(b'FNAM'), race=get(b'RNAM'), job=get(b'CNAM'),
                        faction=get(b'ANAM'), guard=bool(flags & 2 or get(b'SCRI') or services or destinations),
                        available_for_work=(not any(k in d for k in (b'AI_T',b'AI_F',b'AI_E')) and (len(ai)<2 or ai[1]<80)
                                            and (len(stats)!=52 or int.from_bytes(stats[38:40],'little')>0)),
                        routes=destinations,personality=stats[8] if len(stats)==52 else None,
                        stock=[(string(v[4:]).casefold(),struct.unpack_from('<i',v)[0]) for k,v in pairs if k==b'NPCO' and len(v)>=5])
                else:
                    d = {}
                    def finish(r):
                        if b'FRMR' in r:
                            raw=int.from_bytes(r[b'FRMR'],'little')
                            parent=raw>>24
                            master=masters[parent-1] if 0<parent<=len(masters) else ''
                            key=(self.files.index(master) if master in self.files else index,raw&0xffffff)
                            plant=string(r.get(b'NAME',b'')).casefold()
                            if parent:
                                self.plant_refs.pop(key,None)
                                self.rock_refs.pop(key,None)
                            if (cell.startswith('#') and plant in self.rock_models and b'DELE' not in r
                                    and len(r.get(b'DATA',b''))==24):
                                scale=r.get(b'XSCL',b'')
                                self.rock_refs[key]=(plant,struct.unpack('<6f',r[b'DATA']),
                                                     struct.unpack('<f',scale)[0] if len(scale)==4 else 1.)
                            if cell.startswith('#') and not any(k in r for k in (b'DELE',b'ANAM',b'BNAM',b'CNAM',b'FLTV')) and len(r.get(b'DATA',b''))==24:
                                for herb,prefix in enumerate(PLANTS):
                                    if plant.startswith(prefix):
                                        self.plant_refs[key]=(cell,plant,herb,struct.unpack_from('<3f',r[b'DATA']))
                                        break
                        if b'FRMR' not in r or len(r.get(b'DATA',b'')) != 24 or b'DELE' in r: return
                        base = string(r.get(b'NAME',b'')).casefold()
                        ref = int.from_bytes(r[b'FRMR'],'little')
                        pos = struct.unpack_from('<3f',r[b'DATA'])
                        if base in npcs: refs.append((base,ref,cell,pos))
                        if b'DODT' in r:
                            target = struct.unpack_from('<3f', r[b'DODT'])
                            dest = string(r.get(b'DNAM',b'')) or exterior(*target[:2])
                            if base == 'prisonmarker':
                                if cell.startswith('#') and not dest.startswith('#'):
                                    self.prisons[(cell,ref)] = (pos,dest,target)
                                return
                            if not cell.startswith('#'):
                                self.interior_links[cell.casefold()][dest.casefold()]=(dest,target)
                            if not cell.startswith('#') and dest.startswith('#'):
                                self.exits[cell.casefold()]=(dest,target)
                            entrances.setdefault(dest.casefold(), (dest,target,cell))
                            if cell.startswith('#') and not dest.startswith('#'):
                                self.doors[dest.casefold()]=(cell,pos,dest,target)
                    cell = None
                    for k,v in pairs:
                        if k==b'FRMR':
                            if cell is None:
                                flags,x,y=struct.unpack('<Iii',d[b'DATA'])
                                label=string(d.get(b'NAME',b''))
                                cell=label if flags & 1 else f'#{x},{y}'
                                cells[cell.casefold()]=label or cell
                            else: finish(d)
                            d={}
                        d[k]=v
                    if cell is not None: finish(d)
        for key,(cell,xyz,parent) in entrances.items():
            name=cells.get(key,cell)
            region=(cells.get(parent.casefold(),parent) if cell[0]!='#' else name).split(',')[0].casefold()
            self.places[key]=dict(cell=cell,pos=xyz,region=region,kind='outdoors' if cell.startswith('#') else category(name),name=name)
        for base,ref,cell,pos in refs:
            info=npcs.get(base)
            if not info or not info['name'] or ref>>24: continue
            key=cell.casefold()
            place=self.places.setdefault(key, dict(cell=cell,pos=pos,region=cells.get(key,cell).split(',')[0].casefold(),
                                                 kind='outdoors' if cell.startswith('#') else category(cell),name=cells.get(key,cell)))
            if not cell.startswith('#') and info['guard']:
                self.stations[key].append((pos,info['job'],base))
                if info['job'].casefold()=='publican':
                    place['kind']='tavern'
                self.station_ids[key,base]=f'{base}@{index}.{ref}'
            if info['routes']:
                travel='strider' if 'caravan' in info['job'].lower() else 'boat' if any(word in info['job'].lower() for word in ('ship','boat','gondolier')) else 'passage'
                if travel in ('boat','strider') and cell.startswith('#'):
                    stop_type='docks' if travel=='boat' else 'strider port'
                    label=(info['name']+"'s "+stop_type) if place['name'].startswith('#') else ('the '+stop_type+' at '+place['name'])
                    self.stops[place['region']].append((cell,(pos[0]+80,pos[1],pos[2]),label))
                for dest,point in info['routes']:
                    self.routes[place['region']].append((travel,dest,point))
                    self.carriers[travel,dest.casefold()].append((cell,pos,point,f'{base}@{index}.{ref}',place['region']))
            actor=f'{base}@{index}.{ref}'
            self.people[actor]=dict(id=actor,name=info['name'],job=info['job'],race=info['race'],faction=info['faction'],
                law='guard' in info['job'].casefold() and not info['guard'] and base not in essential_quest,
                guard=info['guard'] or 'guard' in info['job'].casefold() or base in essential_quest,cell=cell,pos=pos,wire_id=f'{info["wire"]}@{index}.{ref}',stock=info['stock'])
        for person in self.people.values():
            if not person['cell'].startswith('#'): continue
            region=self.places[person['cell'].casefold()]['region']
            name=person['name'].casefold()
            house=next((v for v in self.places.values() if v['region']==region and name in v['name'].casefold()
                        and ('house' in v['name'].lower() or 'manor' in v['name'].lower())),None)
            if house: self.houses[person['id']]=house
