"""Approximate outdoor obstacles from the player's placed statics and TES3 meshes.

The host only needs a footprint for planning. The console still owns collision.
Read the directory of a BSA once, never load the whole archive or extract a mesh.
"""
from collections import defaultdict
import math
from pathlib import Path
import re
import struct


def directory(path):
    with path.open('rb') as f:
        version, size, count = struct.unpack('<3I',f.read(12))
        if version != 0x100 or count>500000 or not count*12<=size<=32*1024*1024:
            return
        data = f.read(size)
        base = 12 + size + count*8
        for i in range(count):
            offset = 12*count + struct.unpack_from('<I',data,8*count+4*i)[0]
            end = data.find(b'\0',offset,offset+256)
            if end<0:
                continue
            name = data[offset:end].lower()
            if name.startswith(b'meshes\\') and b'rock' in name:
                length,at = struct.unpack_from('<II',data,8*i)
                yield name[7:].decode('cp1252','replace'),(path,base+at,length)


def mesh_bounds(blob):
    """TES3 NiTriShapeData. Use the collision subtree when supplied.
    Transform the rock's shape vertices into local model space before measuring.
    Ignore unsupported models instead of making assumptions about their layout.
    """
    if not blob.startswith(b'NetImmerse File Format, Version 4.0.0.2'):
        return
    blocks=[]
    for m in re.finditer(rb'[\x05-\x40]\0\0\0(?=Ni|RootCollisionNode|AvoidNode)',blob):
        end=m.end()+blob[m.start()]
        name=blob[m.end():end]
        if name.isalnum():
            blocks.append((name,end))
    count=struct.unpack_from('<I',blob,blob.index(b'\n')+5)[0]
    if not blocks or len(blocks)!=count:
        return
    root=next((i for i,(tag,_) in enumerate(blocks) if tag==b'RootCollisionNode'),0)
    seen=set()
    vertices=[]
    def visit(index,chain):
        if index in seen or not 0<=index<count or len(chain)>12:
            return
        seen.add(index)
        tag,at=blocks[index]
        if tag not in (b'NiNode',b'RootCollisionNode',b'NiTriShape'):
            return
        p=at+14+struct.unpack_from('<I',blob,at)[0]
        transform=struct.unpack_from('<13f',blob,p)
        p+=64
        p+=4+4*struct.unpack_from('<I',blob,p)[0]
        p+=4+64*bool(struct.unpack_from('<I',blob,p)[0])
        n=struct.unpack_from('<I',blob,p)[0]
        chain=[transform,*chain]
        if tag!=b'NiTriShape':
            if n<=count:
                for child in struct.unpack_from(f'<{n}i',blob,p+4):
                    visit(child,chain)
        elif n<count and blocks[n][0]==b'NiTriShapeData':
            at=blocks[n][1]
            length,present=struct.unpack_from('<HI',blob,at)
            if not present or length>10000:
                return
            for i in range(length):
                x,y,z=struct.unpack_from('<3f',blob,at+6+i*12)
                for a,b,c,d,e,f,g,h,j,k,l,m,s in chain:
                    x,y,z=a+s*(d*x+e*y+f*z), b+s*(g*x+h*y+j*z), c+s*(k*x+l*y+m*z)
                vertices.append((x,y,z))
    visit(root,[])
    if vertices and all(abs(t)<4096 for p in vertices for t in p):
        return tuple((min(axis),max(axis)) for axis in zip(*vertices))


def read_bounds(folder,files,models):
    index={}
    for name in files:
        archive=Path(folder)/(Path(name).stem+'.bsa')
        if archive.is_file():
            try:
                index.update(directory(archive))
            except (OSError,struct.error,ValueError):
                continue
    out={}
    for model in set(models):
        if not re.fullmatch(r'[\w \\.-]+\.nif',model) or '..' in model or model.startswith('\\'):
            continue
        try:
            path=Path(folder)/'Meshes'/Path(model.replace('\\','/'))
            if path.is_file():
                source=(path,0,path.stat().st_size)
            else:
                source=index.get(model)
            if not source or not 0<source[2]<=2000000:
                continue
            with source[0].open('rb') as f:
                f.seek(source[1])
                bounds=mesh_bounds(f.read(source[2]))
            if bounds:
                out[model]=bounds
        except (OSError,ValueError,OverflowError,struct.error,IndexError):
            continue
    return out


class Rocks:
    def __init__(self):
        self.buckets=defaultdict(list)

    def place(self,pt,scale,bounds):
        if not 0<scale<=10 or not all(math.isfinite(x) for x in pt):
            return
        x,y,z,rx,ry,rz=pt
        u,v,w=((lo+hi)*scale*.5 for lo,hi in bounds)
        # Most rocks are vertical, with a random yaw. Rotate the center and
        # account for tilted oblong rocks in the horizontal and vertical spans.
        a,b,c=[(hi-lo)*scale*.5 for lo,hi in bounds]
        for angle in (rx,ry,rz):
            co,si=math.cos(angle),math.sin(angle)
            u,v,w=v*co+w*si,w*co-v*si,u
            a,b,c=math.hypot(b*co,c*si),math.hypot(c*co,b*si),a
        x+=u
        y+=v
        z+=w
        # Collision bounds include isolated tips. Use the inner mass for
        # hard exclusion and charge a shoulder cost in the remaining band.
        radius=min(2400,max(a,b)*.83)
        c*=.88
        if radius<22 or c<22:
            return
        reach=radius+112
        item=(x,y,z,radius,c)
        for i in range(math.floor((x-reach)/512),math.floor((x+reach)/512)+1):
            for j in range(math.floor((y-reach)/512),math.floor((y+reach)/512)+1):
                self.buckets[i,j].append(item)

    def margin(self,x,y,z):
        """Signed space to the nearest rock, including the walker's width."""
        result=69
        for u,v,w,r,h in self.buckets.get((int(x//512),int(y//512)),()):
            dz=max(0,z+24-w,w-z-155)
            if dz>=h:
                continue
            d=(x-u)**2+(y-v)**2
            if d>(r+112)**2:
                continue
            outer=r*math.sqrt(1-(dz/h)**2)
            result=min(result,math.sqrt(d)-outer-43)
        return result

    def clearance(self,x,y,z):
        margin=self.margin(x,y,z)
        return 0 if margin<0 else 1 if margin<69 else 2
