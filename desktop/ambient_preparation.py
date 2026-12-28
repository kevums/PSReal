"""Prepare a small rotating bank of locally voiced greetings during companion idle time."""
import sqlite3
from itertools import islice
import re
import time
import threading

import greeting_audio

def remember(db,profile,c,people,now):
    nearby=((actor,info) for actor,info in people.items() if info.get('near'))
    for actor,info in islice(nearby,8):
        db.execute('''INSERT INTO fa_warm(c,id,profile,token,sex,seen)
            SELECT c,id,?,token,?,? FROM fa_actor WHERE c=? AND id=?
            ON CONFLICT(c,id) DO UPDATE SET profile=excluded.profile,sex=excluded.sex,seen=excluded.seen,
            token=excluded.token WHERE fa_warm.seen<excluded.seen-300 OR fa_warm.token!=excluded.token
            OR fa_warm.sex!=excluded.sex OR fa_warm.profile!=excluded.profile''',
            (profile,str(info.get('sex','')),now,c,actor))
    db.execute('DELETE FROM fa_warm WHERE rowid IN (SELECT rowid FROM fa_warm ORDER BY seen DESC LIMIT -1 OFFSET 128)')

def idle(db,now,delay):
    row=db.execute('SELECT MAX(seen) FROM fa_session').fetchone()
    return row[0] is not None and now-row[0]>=delay

def claim(world,now):
    clock=time.localtime(now)
    overnight=3<=clock.tm_hour<5
    day=time.strftime('%Y-%m-%d',clock)
    delay=600 if overnight else 1800
    with world.db() as db:
        db.execute('BEGIN IMMEDIATE')
        opts=world.settings(db)
        if not (opts['enabled'] and opts['model'] and opts['prepare_idle'] and idle(db,now,delay)):return
        db.execute('DELETE FROM fa_warm_budget WHERE day!=?',(day,))
        row=db.execute('SELECT made FROM fa_warm_budget WHERE day=?',(day,)).fetchone()
        if row and row[0]>=(12 if overnight else 2):return
        ready_before=now-(20 if overnight else 48)*3600
        p=db.execute('''SELECT a.*,w.profile,w.sex FROM fa_warm w JOIN fa_actor a
            ON a.c=w.c AND a.id=w.id AND a.token=w.token
            WHERE w.seen>=? AND w.attempt<? AND w.ready<? ORDER BY w.ready,w.seen DESC LIMIT 1''',
            (now-14*86400,now-1800,ready_before)).fetchone()
        if not p:return
        db.execute('UPDATE fa_warm SET attempt=? WHERE c=? AND id=?',(now,p['c'],p['id']))
        recent=[r[0] for r in db.execute('SELECT line FROM fa_line WHERE c=? AND id=? ORDER BY n DESC LIMIT 12',(p['c'],p['id']))]
        return dict(p),opts,day,delay,recent

SITUATIONAL=re.compile(r"\b(?:town|village|city|tavern|shop here|tonight|today|morning|evening|rain|fog|overcast|snow|armor|"
                       r"right now|just now|heading|on patrol|on my way|about to|you look|you seem|you['’]re|you are|you seek|"
                       r"you need|your quest|looking for|let['’]s|follow me|come with me|intel|mission|I hear you|I heard you)\b",re.I)

def suitable(line,name,recent):
    if not line or len(line.split())>22 or SITUATIONAL.search(line):return False
    folded=line.casefold()
    return (not name or name.casefold() not in folded) and all(old.casefold()!=folded for old in recent)

def run(media,now=None):
    now=time.time() if now is None else now
    world=media.app.world
    work=claim(world,now)
    if not work:return False
    p,opts,day,delay,recent=work
    if not media.app.turn_slot.acquire(False):return False
    try:
        facts=dict(trade=p['job'],race=p['race'],personality=p['personality'],recent=recent)
        prompt=("Give a stranger a short piece of advice or a personal belief you hold as a Morrowind resident. "
                "Use the trade and personality provided. This recording will play days later, anywhere. "
                "Speak in the habitual present tense. Omit any current plans, tasks, surroundings, named people, "
                "time, weather, greetings and assumptions about the stranger. No requests, offers or quests. "
                "Style examples: a smith might say A hinge tells me more about the smith than a sword. "
                "A scout might say I count my steps twice in country I do not know. Write an original line under 22 words.")
        for attempt in range(2):
            line=media._model_line(prompt,facts,timeout=12)
            if suitable(line,p['name'],recent):break
            prompt+=" Give a timeless observation about your trade."
        else:return False
    finally:media.app.turn_slot.release()
    npc=dict(base_id=p['id'].rsplit('@',1)[0],race=p['race'],sex=p['sex'])
    with world.db() as db:
        if not idle(db,now,delay):return False
    clip=None;key=None
    if opts['voice']:
        if not media.audio_slot.acquire(False):return False
        try:
            key=(p['profile'],p['c'],p['id'],p['token'],line,
                 greeting_audio.signature(media.app.voice,npc,opts['voice'],opts['speech_rate']))
            clip=media.synthesize(npc,line,opts['voice'],opts['speech_rate'])
        finally:media.audio_slot.release()
        if not clip or len(clip)>3*1024*1024:return False
    with world.db() as db:
        if clip:greeting_audio.bank(db)
        db.execute('BEGIN IMMEDIATE')
        current=world.settings(db)
        if (not current['enabled'] or not current['model'] or not current['prepare_idle'] or not idle(db,now,delay)
            or (current['voice'],current['speech_rate'])!=(opts['voice'],opts['speech_rate'])):return False
        if not db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id=? AND token=?',(p['c'],p['id'],p['token'])).fetchone():return False
        if db.execute('SELECT 1 FROM fa_muted WHERE c=? AND id=? AND line=?',(p['c'],p['id'],line)).fetchone():return False
        scene=world.resident_scene(p)
        db.execute('INSERT INTO fa_line(c,id,line,stamp,scene) VALUES(?,?,?,0,?)',(p['c'],p['id'],line,scene))
        db.execute('''DELETE FROM fa_line WHERE n IN (SELECT n FROM fa_line WHERE c=? AND id=? AND scene=? AND custom=0
                   ORDER BY n DESC LIMIT -1 OFFSET 2)''',(p['c'],p['id'],scene))
        db.execute("DELETE FROM fa_line WHERE c=? AND id=? AND custom=0 AND scene LIKE 'scene-%' AND stamp<?",
                   (p['c'],p['id'],now-7*86400))
        world._trim(db,p['c'],p['id'],opts['memory'])
        if clip:greeting_audio.write_clip(db,key,clip)
        db.execute('UPDATE fa_warm SET ready=? WHERE c=? AND id=?',(now,p['c'],p['id']))
        db.execute('INSERT INTO fa_warm_budget VALUES(?,1) ON CONFLICT(day) DO UPDATE SET made=made+1',(day,))
    return True

def tick(media):
    now=time.monotonic()
    if now<media.next_idle or not media.drafting.acquire(False):return
    media.next_idle=now+90
    def worker():
        try:run(media)
        except (OSError,ValueError,KeyError,IndexError,TypeError,RuntimeError,sqlite3.Error):pass
        finally:media.drafting.release()
    threading.Thread(target=worker,daemon=True,name='PSReal idle greeting').start()
