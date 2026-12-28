"""Player-targeted OpenMW Escort and Follow packages, including PSReal hires.

Keep these separate from fa_actor. A script owns this NPC's destination, time
limit, travel through doors, and completion. The host can suggest a short leg.
"""
import json
import math
import directions
import journeys


def respond(db,identity,mission,kind,now):
    role,stored=mission
    state=json.loads(stored)
    if kind in ('boat','strider','either'):
        if role=='follow':
            service={'boat':'boat','strider':'silt strider','either':'boat or silt strider'}[kind]
            return f"Yes. Keep me close when you book the {service}. The operator will include my fare."
        ticket=directions.select_service(state.get('offers',{}),kind)
        if isinstance(ticket,str):return ticket
        if state.get('ticket'):
            return "We're already taking a ride. Say 'go on foot' to cancel."
        state.update(ticket=ticket,expires=now+300,plan={})
        state.pop('trail',None)
        reply=directions.boarding_reply(ticket)
    elif kind=='run':
        state['pace']=1
        reply="I'll run. Say 'slow down' when you need a break."
    elif kind=='walk':
        state['pace']=0
        state.pop('ticket',None)
        state.pop('plan',None)
        reply="All right. We'll walk."
    else:
        state.pop('ticket',None)
        state.pop('plan',None)
        if kind=='resume':
            state.pop('trail',None)
            reply="I'll take the lead again." if role=='escort' else "I'll keep pace with you as before."
        else:
            state['trail']=[]
            reply="I'll follow your steps. Stay close and show me the way."
    db.execute("UPDATE fa_mission SET state=? WHERE c=? AND id=?",(json.dumps(state),*identity))
    return reply


def steer(world,db,c,actor,state,crowd,minute,now):
    aid,pos,cell,goal=actor['id'],actor['pos'],actor['cell'],actor['goal']
    player=crowd['player']
    leading=actor['kind']=='escort'
    if leading and goal and cell.startswith('#'):
        state['offers']=directions.shortcuts(world.catalog,pos,goal)
    else:
        state.pop('offers',None)

    side=directions.aside(db,c,aid,actor,crowd,now)
    if side and side!='hold':
        crowd['reserved'].append(side)
        return 'aside',side,''
    if side:return 'wait',pos,''
    ticket=state.get('ticket')
    if ticket:
        if leading and goal and now<=state['expires']:
            p=dict(id=aid,activity=ticket['kind'],step=actor['serial'],
                   location=ticket['dest'],pos=json.dumps(ticket['landing']))
            report=dict(actor,guard=False)
            order=journeys.command(world,db,c,p,report,minute,now,crowd,ticket=ticket,transient=state['plan'])
            if order:
                target,point,mode,partner=order
                extra=''
                if mode in ('board','ride'):
                    extra=' '+' '.join((target.encode().hex(),ticket['kind'],partner.encode().hex(),ticket['label'].encode().hex()))
                return mode,point,extra
        state.pop('ticket',None)
        state.pop('plan',None)
    if 'trail' in state:
        if player and not (leading and goal and journeys.close(pos,goal,195,125)):
            step=directions.footstep(state['trail'],pos,player,goal)
            if step is False:return 'wait',pos,''
            if step is not None:return 'guide',step,''
        state.pop('trail',None)
    if leading and goal and cell.startswith('#') and math.dist(goal,pos)>320:
        # Leave the original package in charge of the last stretch. Its own
        # arrival radius, script and timeout apply even if steering expires.
        plan=state.setdefault('plan',{})
        if player and math.dist(pos,player)<=500:
            _,target,mode=journeys.aim(world.catalog,cell,pos,journeys.exterior(goal),goal,plan)
            side=journeys.recover(world.catalog,dict(id=aid,activity='trail'),actor,target,mode,plan,now,crowd)
            if side is not None:return 'walk',side,''
            if mode=='walk':return mode,target,''
            if mode=='wait' and 'request_start' in plan:return 'wait',pos,''
        else:
            plan.pop('fix',None)
    return 'native',pos,''


def sync(world,db,c,records,ctx,witnesses,minute,now,valid_id,position):
    if not isinstance(records,list) or len(records)>8:
        raise ValueError('Invalid escort list')
    db.execute("DELETE FROM fa_mission WHERE c=? AND (seen<? OR seen>?)",(c,now-300,now+1))
    # Keep movement state briefly through combat and door loads, but never
    # accept new orders for a package absent from the latest report.
    db.execute("UPDATE fa_mission SET active=0 WHERE c=? AND active=1",(c,))
    active={}
    for raw in records:
        if not isinstance(raw,dict) or not isinstance(raw.get('id'),str) or not valid_id(raw['id']):
            raise ValueError('Invalid escort reference')
        aid,serial=raw['id'].casefold(),raw.get('serial')
        cell=raw.get('cell')
        if (not isinstance(cell,str) or len(cell)>240 or not cell or
            (cell!=ctx['cell'] and not (cell.startswith('#') and ctx['outside'])) or
            type(serial)!=int or not 0<serial<2**32 or raw.get('kind') not in ('escort','follow')):
            raise ValueError('Invalid escort report')
        if aid in witnesses or aid in active:continue
        active[aid]=dict(raw,id=aid,pos=position(raw.get('pos')),
                         goal=position(raw['goal']) if raw.get('goal') is not None else None)
    crowd=journeys.crowd_plan({**witnesses,**active},active,set(),ctx.get('player_pos'))
    rows=[]
    for aid,actor in active.items():
        serial,role,cell=actor['serial'],actor['kind'],actor['cell']
        old=db.execute("SELECT state,seen FROM fa_mission WHERE c=? AND id=? AND serial=? AND kind=?",
                       (c,aid,serial,role)).fetchone()
        state=json.loads(old[0]) if old else {}
        if old and (now-old[1]>45 or state.get('cell')!=cell):
            if not (cell.startswith('#') and state.get('cell','').startswith('#') and now-old[1]<=45):
                state.pop('trail',None)
                state.pop('plan',None)
                if 'ticket' in state:state['plan']={}
        state['cell']=cell
        mode,point,extra=steer(world,db,c,actor,state,crowd,minute,now)
        db.execute("INSERT OR REPLACE INTO fa_mission VALUES(?,?,?,?,?,?,1)",
                   (c,aid,serial,role,now,json.dumps(state,separators=(',',':'))))
        # Match the original spelling of the console reference.
        wire=next(r['id'] for r in records if r['id'].casefold()==aid)
        x,y,z=point
        pace=0 if mode=='aside' else state.get('pace',-1)
        rows.append(f'Q {wire.encode().hex()} {serial} {cell.encode().hex()} {pace} {mode} {x:.2f} {y:.2f} {z:.2f}{extra}')
    return rows
