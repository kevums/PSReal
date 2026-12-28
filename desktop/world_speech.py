"""Prepare one low-priority local-model line at a time. Restrict audio tickets to the paired player and NPC life."""
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as FutureTimeout
from base64 import b64encode, b64decode
import atexit
import ambient_preparation
import greeting_audio
import sqlite3
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import time
from urllib.request import Request, urlopen

from full_access import ACTIONS, WEATHER, clean, seed
from voice import console_wave, speech_tempo


# Keep the Windows voice loaded between short lines. One request owns stdin/stdout at a time.
_system_lock = threading.Lock()
_system_process = None
_SYSTEM_SCRIPT = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
 while ($null -ne ($request=[Console]::ReadLine())) {
  $stream=New-Object System.IO.MemoryStream
  try {
   $line=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($request))
   $s.SetOutputToWaveStream($stream)
   $s.Speak($line)
   $s.SetOutputToNull()
   [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
  } catch { [Console]::WriteLine('ERROR') } finally { $stream.Dispose() }
 }
} finally { $s.Dispose() }
"""


def close_system_voice():
    global _system_process
    with _system_lock:
        if _system_process is not None:
            _system_process.stdin.close()
            try:_system_process.wait(timeout=1)
            except subprocess.TimeoutExpired:_system_process.kill();_system_process.wait()
            _system_process.stdout.close();_system_process=None


atexit.register(close_system_voice)


def system_voice(line):
    global _system_process
    if os.name!='nt':raise ValueError('Select NPC voice and configure a voice engine on this host.')
    with _system_lock:
        if _system_process is None or _system_process.poll() is not None:
            _system_process=subprocess.Popen(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive',
                '-EncodedCommand',b64encode(_SYSTEM_SCRIPT.encode('utf-16-le')).decode('ascii')],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        worker=_system_process
        timer=threading.Timer(9,worker.kill)
        timer.daemon=True;timer.start()
        try:
            worker.stdin.write(b64encode(line.encode('utf-8'))+b'\n');worker.stdin.flush()
            data=worker.stdout.readline(6_000_000).strip()
            if not data or data==b'ERROR':raise ValueError('System voice could not render this line.')
            return console_wave(b64decode(data,validate=True))
        finally:timer.cancel()


class WorldSpeech:
    def __init__(self,app):
        self.app=app
        self.lock=threading.Lock()
        self.drafting=threading.Lock()
        self.audio_slot=threading.Lock()
        self.tickets=OrderedDict()
        self.clips=OrderedDict()
        self.next=0
        self.next_idle=0

    def observe(self,client,c,data,body):
        if not body.startswith('ON'):return body
        world=self.app.world
        people={p['id'].casefold():p for p in data.get('actors',[])}
        if not people:return body
        with world.db() as db:
            opts=world.settings(db)
            if opts['prepare_idle'] and opts['model']:ambient_preparation.remember(db,client[0],c,people,time.time())
            output=[]
            for line in body.splitlines():
                if line.startswith(('S ','C ')) and opts['voice'] and data.get('voice',True):
                    parts=line.split();key,words=parts[1],parts[-1]
                    aid=bytes.fromhex(key).decode().casefold();entry=db.execute('SELECT token FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                    if entry:
                        ticket='world.'+secrets.token_hex(12)
                        npc=dict(people.get(aid,{}),base_id=aid.rsplit('@',1)[0])
                        line_text=bytes.fromhex(words).decode()
                        cache_key=(client[0],c,aid,entry[0],line_text,greeting_audio.signature(self.app.voice,npc,opts['voice'],opts['speech_rate']))
                        with self.lock:
                            future=self.clips.get(cache_key)
                            if future is None or (future.done() and future.exception() is not None):
                                future=Future()
                                saved=greeting_audio.lookup(db,cache_key)
                                if saved is not None:future.set_result(saved)
                                elif self.audio_slot.acquire(False):
                                    threading.Thread(target=self._render,args=(future,npc,line_text,opts['voice'],opts['speech_rate'],cache_key),daemon=True).start()
                                else:future.set_exception(ValueError('Ambient speech engine is busy'))
                                self.clips[cache_key]=future
                                while len(self.clips)>4:self.clips.popitem(last=False)
                            else:self.clips.move_to_end(cache_key)
                            self.tickets[ticket]=(time.monotonic(),client[0],c,aid,entry[0],line_text,future)
                            while len(self.tickets)>16:self.tickets.popitem(last=False)
                        line+=' '+ticket
                output.append(line)
            conversation=next((row.split() for row in output if row.startswith('C ')),None)
            if opts['model'] and conversation and time.monotonic()>=self.next and self.drafting.acquire(False):
                try:
                    first,second=(bytes.fromhex(value).decode().casefold() for value in conversation[1:3])
                    token=conversation[3]
                    pending=db.execute('SELECT * FROM fa_exchange WHERE c=? AND speaker=? AND listener=? AND token=?',
                                       (c,second,first,token)).fetchone()
                    if pending and pending['line']!="I'll remember that if anyone asks about the delivery.":
                        people_in_scene=[dict(db.execute('SELECT name,job,activity FROM fa_actor WHERE c=? AND id=?',(c,k)).fetchone()) for k in (first,second)]
                        for who in people_in_scene:who['plans']=ACTIONS[who.pop('activity')]
                        facts=dict(place=clean(data.get('place')),speaker=people_in_scene[0],listener=people_in_scene[1],
                                   opening=bytes.fromhex(conversation[4]).decode(),reply_context=pending['line'])
                        facts['recent']=[r[0] for r in db.execute('SELECT line FROM fa_line WHERE c=? AND id=? ORDER BY n DESC LIMIT 4',(c,second))]
                        self.next=time.monotonic()+20
                        threading.Thread(target=self._draft_reply,args=(c,second,token,facts),daemon=True).start()
                    else:self.drafting.release()
                except BaseException:
                    self.drafting.release();raise
            if opts['model'] and time.monotonic()>=self.next and self.drafting.acquire(False):
                try:
                    for aid in people:
                        p=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',(c,aid)).fetchone()
                        if not p:continue
                        scene=world.scene(p,data)
                        if db.execute('SELECT 1 FROM fa_draft WHERE c=? AND id=? AND scene=?',(c,aid,scene)).fetchone():continue
                        previous=[r[0] for r in db.execute('SELECT line FROM fa_line WHERE c=? AND id=? ORDER BY n DESC LIMIT 3',(c,aid))]
                        facts={k:p[k] for k in ('name','job','race','faction','personality','story')}
                        source=world.variants.get(tuple(f.casefold() for f in data.get('files',[])),world).catalog
                        facts.update(place=clean(data.get('place')),recent=previous)
                        topics=[('planned activity',ACTIONS[p['activity']]),('trade',p['job']),('locality',facts['place'])]
                        background=source.background.get(aid.rsplit('@',1)[0],'')
                        if background:topics.append(('background',background))
                        weather=data.get('weather')
                        if str(data.get('cell','')).startswith('#') and isinstance(weather,int) and 0<=weather<len(WEATHER):
                            topics.append(('weather',WEATHER[weather]))
                        if p['job'].casefold() in {'smith','armorer','merchant','trader'} and data.get('appearance'):
                            topics.append(('visible item',clean(data['appearance'])))
                        topic,fact=topics[seed(aid,p['step'],previous)%len(topics)]
                        facts['subject']={topic:fact}
                        worker=threading.Thread(target=self._draft,args=(c,aid,p['token'],scene,facts),daemon=True)
                        worker.start();break
                    else:self.drafting.release()
                except BaseException:
                    self.drafting.release();raise
                self.next=time.monotonic()+20
        return '\n'.join(output)

    def _model_line(self,prompt,facts,timeout=4):
        payload={'model':self.app.engine.model,'max_tokens':48,'temperature':0.85,'stream':False,
                 'chat_template_kwargs':{'enable_thinking':False},'messages':[
                     {'role':'system','content':prompt},{'role':'user','content':json.dumps(facts,ensure_ascii=False)}]}
        req=Request(self.app.engine.url,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=timeout) as response:answer=json.loads(response.read(16384))
        raw=answer['choices'][0]['message']['content']
        if not isinstance(raw,str) or '\n' in raw.strip():return ''
        line=clean(raw,250).strip('"')
        return line if 3<=len(line)<=180 and '<' not in line and line[-1] in '.!?' else ''

    def _draft_reply(self,c,actor,token,facts):
        try:
            if not self.app.turn_slot.acquire(False):return
            try:
                prompt=('You are the listener in a conversation between two Morrowind residents. Answer the opening directly in one brief spoken line. '
                        'Use the provided reply context and activities as facts. Address the other resident. Omit names of speakers, stage directions and narration. '
                        'Keep any stated destination accurate. Avoid invented events, weather effects, quest facts and repeating recent lines. Under 22 words.')
                line=self._model_line(prompt,facts)
            finally:self.app.turn_slot.release()
            if not line or line in facts['recent']:return
            world=self.app.world
            with world.db() as db:
                db.execute('BEGIN IMMEDIATE')
                if not world.settings(db)['model']:return
                if db.execute('SELECT 1 FROM fa_muted WHERE c=? AND id=? AND line=?',(c,actor,line)).fetchone():return
                db.execute('UPDATE fa_exchange SET line=? WHERE c=? AND speaker=? AND token=?',(line,c,actor,token))
        except (ValueError,OSError,KeyError,IndexError,TypeError,RuntimeError):
            pass
        finally:self.drafting.release()

    def _draft(self,c,aid,token,scene,facts):
        try:
            if not self.app.turn_slot.acquire(False):return
            try:line=self._model_line('You are this Morrowind resident. Write one brief, natural, spoken comment to a passing stranger, in character. Speak about the one supplied subject. Treat cloud cover as ordinary. Never infer equipment performance, discomfort or travel difficulty from weather. Describe planned activities as intentions. Speak only from observed facts. Give only the line, under 28 words. Do not repeat recent remarks, invent quest facts or address the visitor by name.',facts)
            finally:self.app.turn_slot.release()
            if not line or line in facts.get('recent',[]):return
            world=self.app.world
            with world.db() as db:
                db.execute('BEGIN IMMEDIATE')
                if world.settings(db)['enabled'] and db.execute('SELECT 1 FROM fa_actor WHERE c=? AND id=? AND token=?',(c,aid,token)).fetchone():
                    db.execute('INSERT OR REPLACE INTO fa_draft(c,id,token,scene,line) VALUES(?,?,?,?,?)',(c,aid,token,scene,line))
        except (ValueError,OSError,KeyError,IndexError,TypeError,RuntimeError):
            pass
        finally:self.drafting.release()

    def audio(self,client,key):
        with self.lock: ticket=self.tickets.get(key)
        if ticket is None or ticket[1]!=client[0] or time.monotonic()-ticket[0]>20:raise ValueError('Ambient line expired')
        _,_,c,aid,token,line,future=ticket
        def live():
            with self.app.world.db() as db:
                return self.app.world.settings(db)['enabled'] and db.execute('SELECT 1 FROM fa_actor a JOIN fa_line l ON a.c=l.c AND a.id=l.id WHERE a.c=? AND a.id=? AND a.token=? AND l.line=? AND NOT EXISTS (SELECT 1 FROM fa_muted WHERE c=a.c AND id=a.id AND line=l.line)',(c,aid,token,line)).fetchone()
        if not live():raise ValueError('Ambient line reset')
        try:clip=future.result(timeout=14)
        except FutureTimeout as exc:raise ValueError('Ambient voice timed out') from exc
        if not live():raise ValueError('Ambient line reset')
        return clip

    def prepare_idle(self):
        ambient_preparation.tick(self)

    def synthesize(self,npc,line,mode,speed):
        if mode==2:
            if not self.app.voice_slot.acquire(False):raise ValueError('Speech engine busy')
            try:clip=self.app.voice.synthesize(npc,line)
            finally:self.app.voice_slot.release()
        else:clip=system_voice(line)
        return speech_tempo(clip,speed)

    def _render(self,future,npc,line,mode,speed,cache_key):
        try:
            result=self.synthesize(npc,line,mode,speed)
            try:greeting_audio.retain(self.app.world,cache_key,result)
            except (OSError,sqlite3.Error):pass
            future.set_result(result)
        except Exception as exc:future.set_exception(exc)
        finally:self.audio_slot.release()
