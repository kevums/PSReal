"""Store a bounded set of console-ready speech clips alongside their NPC's greeting history."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

FILE_LIMIT=64*1024*1024
LIMIT=56*1024*1024
MAX_CLIPS=768
SCHEMA="""
CREATE TABLE IF NOT EXISTS fa_audio(profile TEXT,c TEXT,id TEXT,token TEXT,line TEXT,voice TEXT,
    used REAL,size INTEGER,clip BLOB,PRIMARY KEY(profile,c,id,token,line,voice));
CREATE INDEX IF NOT EXISTS fa_audio_lru ON fa_audio(used);
CREATE INDEX IF NOT EXISTS fa_audio_actor ON fa_audio(c,id,line);
CREATE TRIGGER IF NOT EXISTS fa_audio_forget_actor AFTER DELETE ON fa_actor BEGIN
    DELETE FROM fa_audio WHERE c=OLD.c AND id=OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS fa_audio_forget_line AFTER DELETE ON fa_line
WHEN NOT EXISTS(SELECT 1 FROM fa_line WHERE c=OLD.c AND id=OLD.id AND line=OLD.line) BEGIN
    DELETE FROM fa_audio WHERE c=OLD.c AND id=OLD.id AND line=OLD.line;
END;
CREATE TRIGGER IF NOT EXISTS fa_audio_edit AFTER UPDATE OF line ON fa_line WHEN OLD.line!=NEW.line BEGIN
    DELETE FROM fa_audio WHERE c=OLD.c AND id=OLD.id AND line=OLD.line;
END;
"""
MATCH="profile=? AND c=? AND id=? AND token=? AND line=? AND voice=?"

def stamp(raw):
    if not raw:return ''
    path=Path(raw).expanduser()
    try:
        stat=path.stat()
        return [str(path.resolve()),stat.st_size,stat.st_mtime_ns]
    except OSError:return str(path)

def signature(engine,npc,mode,rate):
    setup=['ambient-pcm-v1',mode,rate]
    if mode==1 and os.name=='nt':
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive,r'Software\Microsoft\Speech\Voices') as voices:
                    setup.append(winreg.QueryValueEx(voices,'DefaultTokenId')[0])
                    break
            except OSError:pass
    if mode==2:
        mapping=getattr(engine,'voice_map','')
        setup.extend([str(npc.get(k,'')).casefold() for k in ('base_id','race','sex')])
        setup.extend(stamp(getattr(engine,k,'')) for k in ('voice_map','piper_cli','pocket_cli','data_files'))
        if mapping:
            try:
                path=Path(mapping);entries=json.loads(path.read_text(encoding='utf-8-sig'))
                keys=['id:'+setup[3],setup[4]+'/'+setup[5],'default']
                voice=next((entries[k] for k in keys if k in entries),{})
                if isinstance(voice,dict):
                    setup.extend(stamp(path.parent/voice[k]) for k in ('model','reference') if voice.get(k))
            except (OSError,ValueError,TypeError):pass
    return hashlib.sha256(json.dumps(setup,ensure_ascii=False).encode()).hexdigest()

def bank(db):
    if any(r[1]=='voicebank' for r in db.execute('PRAGMA database_list')):return
    path=Path(db.execute('PRAGMA database_list').fetchone()[2])
    db.execute('ATTACH DATABASE ? AS voicebank',(str(path.with_name(path.stem+'-greetings.sqlite3')),))
    db.execute('PRAGMA voicebank.journal_mode=MEMORY')
    page=db.execute('PRAGMA voicebank.page_size').fetchone()[0]
    db.execute('PRAGMA voicebank.max_page_count='+str(FILE_LIMIT//page))
    db.execute('CREATE TABLE IF NOT EXISTS voicebank.waveforms(digest BLOB PRIMARY KEY, data BLOB NOT NULL)')

def lookup(db,key):
    row=db.execute('SELECT clip FROM fa_audio WHERE '+MATCH,key).fetchone()
    if not row:return None
    bank(db)
    wave=db.execute('SELECT data FROM voicebank.waveforms WHERE digest=?',(row[0],)).fetchone()
    if wave:
        db.execute('UPDATE fa_audio SET used=? WHERE '+MATCH,(time.time(),*key))
        return wave[0]

def retain(world,key,clip):
    if not clip or len(clip)>min(LIMIT,3*1024*1024):return
    _,c,actor,token,line,_=key
    with world.db() as db:
        bank(db)
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("""SELECT 1 FROM fa_actor a JOIN fa_line l ON a.c=l.c AND a.id=l.id
            WHERE a.c=? AND a.id=? AND a.token=? AND l.line=?
            AND NOT EXISTS(SELECT 1 FROM fa_muted WHERE c=a.c AND id=a.id AND line=l.line)""",(c,actor,token,line)).fetchone():return
        write_clip(db,key,clip)

def write_clip(db,key,clip):
    digest=hashlib.sha256(clip).digest()
    db.execute('INSERT OR REPLACE INTO fa_audio VALUES(?,?,?,?,?,?,?,?,?)',(*key,time.time(),len(clip),digest))
    total,count=db.execute('SELECT SUM(size),COUNT(*) FROM fa_audio').fetchone()
    if total>LIMIT or count>MAX_CLIPS:
        victims=[]
        for rowid,size in db.execute('SELECT rowid,size FROM fa_audio ORDER BY used,rowid'):
            victims.append((rowid,));total-=size;count-=1
            if total<=LIMIT and count<=MAX_CLIPS:break
        db.executemany('DELETE FROM fa_audio WHERE rowid=?',victims)
    db.execute('DELETE FROM voicebank.waveforms WHERE digest NOT IN (SELECT clip FROM fa_audio)')
    db.execute('INSERT OR IGNORE INTO voicebank.waveforms VALUES(?,?)',(digest,clip))

# Automatic history is bounded across all saves. Edited lines remain under the player's control.
HISTORY="""
CREATE TABLE IF NOT EXISTS fa_warm(c TEXT,id TEXT,profile TEXT,token TEXT,sex TEXT,seen REAL,attempt REAL DEFAULT 0,
 ready REAL DEFAULT 0,PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_warm_budget(day TEXT PRIMARY KEY, made INTEGER);
CREATE INDEX IF NOT EXISTS fa_line_auto ON fa_line(custom,n);
CREATE TRIGGER IF NOT EXISTS fa_bound_lines AFTER INSERT ON fa_line WHEN NEW.custom=0 BEGIN
 DELETE FROM fa_line WHERE n IN (SELECT n FROM fa_line WHERE custom=0 ORDER BY n DESC LIMIT -1 OFFSET 8192);
END;
CREATE TRIGGER IF NOT EXISTS fa_bound_drafts AFTER INSERT ON fa_draft BEGIN
 DELETE FROM fa_draft WHERE rowid IN (SELECT rowid FROM fa_draft ORDER BY rowid DESC LIMIT -1 OFFSET 256);
END;
CREATE TRIGGER IF NOT EXISTS fa_warm_forget AFTER DELETE ON fa_actor BEGIN
 DELETE FROM fa_warm WHERE c=OLD.c AND id=OLD.id;
END;
"""
