"""Verified, save-scoped statements from residents who witnessed a crossing or assault."""
import re

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_watch(c TEXT, token TEXT, witness TEXT, subject TEXT, name TEXT,
 town TEXT, action TEXT, other TEXT, minute INTEGER, PRIMARY KEY(c,token));
CREATE TABLE IF NOT EXISTS fa_watch_cursor(c TEXT,boot TEXT,sequence INTEGER,PRIMARY KEY(c,boot));
CREATE INDEX IF NOT EXISTS fa_watch_person ON fa_watch(c,witness,minute);
"""
ACTIONS={'arrived','departed','watched','raised_alarm','intervened','investigated','answered_backup'}
ID=re.compile(r'.{1,145}@-?\d{1,10}\.\d{1,10}\Z')
TOKEN=re.compile(r'\d{1,22}\.\d{1,10}\Z')

def receive(db,c,minute,rows):
    if not isinstance(rows,list) or len(rows)>12:return
    changed=False
    for row in rows:
        if not isinstance(row,list) or len(row)!=7 or not all(isinstance(x,str) for x in row):continue
        key,witness,subject,name,town,action,other=row
        if not TOKEN.fullmatch(key) or not ID.fullmatch(witness) or not (subject=='player' or ID.fullmatch(subject)):continue
        if not name or action not in ACTIONS or any(len(v)>150 or any(ord(ch)<32 for ch in v) for v in (name,town,other)):continue
        boot,sequence=key.split('.')
        # Keep delivery cursors through NPC resets so the next heartbeat cannot replay erased memories.
        seen=db.execute('SELECT sequence FROM fa_watch_cursor WHERE c=? AND boot=?',(c,boot)).fetchone()
        if seen and seen[0]>=int(sequence):continue
        db.execute('INSERT INTO fa_watch_cursor VALUES(?,?,?) ON CONFLICT(c,boot) DO UPDATE SET sequence=excluded.sequence',(c,boot,int(sequence)))
        added=db.execute('INSERT OR IGNORE INTO fa_watch VALUES(?,?,?,?,?,?,?,?,?)',
                         (c,key,witness.casefold(),subject.casefold(),name,town,action,other,minute)).rowcount
        if added:
            changed=True
            db.execute('DELETE FROM fa_watch WHERE c=? AND witness=? AND rowid NOT IN '
                       '(SELECT rowid FROM fa_watch WHERE c=? AND witness=? ORDER BY rowid DESC LIMIT 24)',
                       (c,witness.casefold(),c,witness.casefold()))
    if changed:
        db.execute('DELETE FROM fa_watch_cursor WHERE c=? AND rowid NOT IN (SELECT rowid FROM fa_watch_cursor WHERE c=? ORDER BY rowid DESC LIMIT 8)',(c,c))
        db.execute('DELETE FROM fa_watch WHERE c=? AND rowid IN (SELECT rowid FROM fa_watch WHERE c=? ORDER BY rowid DESC LIMIT -1 OFFSET 2048)',(c,c))

def statements(db,c,actor,limit=8):
    results=[]
    for name,town,action,other in db.execute('SELECT name,town,action,other FROM fa_watch WHERE c=? AND witness=? ORDER BY rowid DESC LIMIT ?',(c,actor,limit)):
        place=town or 'here'
        line={'arrived':f'I saw {name} enter {place}.','departed':f'I saw {name} leave {place}.',
              'watched':f'I kept an eye on {name} in {place}.','raised_alarm':f'I called for help when {name} went after {other}.',
              'intervened':f'I stepped in to protect {other} from {name}.','investigated':f'I went to investigate a report about {name}.','answered_backup':f'I answered a call for help against {name}.',
              }[action]
        results.append(dict(action=action,line=line))
    return results

def answer(records,text):
    if not re.search(r"\b(who|anyone|anybody|someone|visitors|watching|on watch|keeping an eye)\b",text,re.I):return ''
    if re.search(r"\b(leaving|left|exited|departed|heading out)\b",text,re.I):wanted={'departed'}
    elif re.search(r"\b(entered|arrived|entering|arrivals|visitors|newcomers|came|come|coming)\b",text,re.I):wanted={'arrived'}
    elif re.search(r"\b(watching|watch|keeping an eye)\b",text,re.I):wanted={'watched','raised_alarm','intervened','investigated','answered_backup'}
    else:return ''
    lines=list(dict.fromkeys(row['line'] for row in records if row['action'] in wanted))
    return ' '.join(lines[:2]) if lines else "I haven't seen anything like that lately."
