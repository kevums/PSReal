"""A direct passerby line is the NPC's own previous remark, never a player turn."""
import json
import re
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS fa_opening(
 c TEXT,id TEXT,life TEXT,line TEXT,issued REAL,heard REAL,trip TEXT,answered INTEGER,
 PRIMARY KEY(c,id));
CREATE TABLE IF NOT EXISTS fa_pending_line(
 c TEXT,id TEXT,life TEXT,line TEXT,issued REAL,trip TEXT,PRIMARY KEY(c,id));
"""
YES = re.compile(r"^(?:yes(?: please)?|yeah|yep|sure|absolutely|of course|ok(?:ay)?|count me in|deal|sounds good|i accept|i['’]?m in|i will|i['’]?ll (?:help|join|go|come|take it)|let['’]?s go|i(?: would|['’]d) (?:like|love) to (?:join|come|go|help))(?:[,.! ]+(?:i['’]?ll (?:come|join|go|help)|let['’]?s go|count me in|i accept|i will|i['’]?m in|please|with you|you|along|on the (?:hunt|trip)|to the (?:egg )?mine))*[.?! ]*$", re.I)
NO = re.compile(r"^(?:no(?: thanks| thank you)?|i decline|maybe later|not now|nope)[.! ]*$",re.I)
REPEAT = re.compile(r"\b(?:what (?:did you (?:just )?(?:say|ask|offer)|was that|were you saying|do you mean by that)|repeat (?:that|yourself)|say that again|pardon|come again)\b",re.I)
TERMS = re.compile(r"\b(?:how much|where (?:is (?:it|that|the mine)|(?:are|do|should|will|would) (?:we|i|you) (?:go|head|meet|look|find))|which mine|what mine|payment|pay|wage|your offer|my share|we going|job|tell me more|eggs?|expedition|mine|what (?:do|would|will) (?:we|i) (?:get|do))\b|^where(?: to)?[.!? ]*$",re.I)
ACCEPT = re.compile(r"^(?:(?:yeah|yes|sure|okay|ok|absolutely)[,.! ]+)?(?:i(?:['’]ll| will| can| want to| would like to|['’]d like to|['’]d love to) (?:join|come with|go with|help) you|i accept (?:the|your|that) offer|i['’]m coming with you|take me with you|let['’]?s (?:go|do it))(?: (?:to|and|on|look|search|find|with|out)\b[^?]*)?[.!, ]*$",re.I)


def trip_key(db,c,actor):
    row=db.execute('''SELECT t.leader,t.partner,t.site,t.wage,d.at FROM fa_trip t
        LEFT JOIN fa_departure d ON t.c=d.c AND t.leader=d.actor
        WHERE t.c=? AND (t.leader=? OR t.partner=?)''',(c,actor,actor)).fetchone()
    return json.dumps(list(row)) if row else ''


def issue(db,c,p,line,now):
    # Only S (direct) lines come here. A C line is addressed to another NPC.
    key=trip_key(db,c,p['id']) if 'Your share would be' in line or 'join the hunt?' in line else ''
    # A later greeting can be dropped because of line of sight, an interrupted
    # sound or a menu. Keep the previous confirmed line until delivery.
    db.execute('INSERT OR REPLACE INTO fa_pending_line VALUES(?,?,?,?,?,?)',
               (c,p['id'],p['token'],line,now,key))


def confirm(db,c,aid,line,now=None):
    now=time.time() if now is None else now
    applied=db.execute('''INSERT OR REPLACE INTO fa_opening
        SELECT p.c,p.id,p.life,p.line,p.issued,?,p.trip,0 FROM fa_pending_line p
        JOIN fa_actor a ON a.c=p.c AND a.id=p.id AND a.token=p.life
        WHERE p.c=? AND p.id=? AND p.line=? AND p.issued BETWEEN ? AND ? AND a.due!=2147483647''',
        (now,c,aid,line,now-90,now+1)).rowcount
    if applied:
        db.execute('DELETE FROM fa_pending_line WHERE c=? AND id=?',(c,aid))
        return True
    # Text and audio can both acknowledge a single line.
    return bool(db.execute('''SELECT 1 FROM fa_opening WHERE c=? AND id=? AND line=?
        AND heard BETWEEN ? AND ?''',(c,aid,line,now-90,now+1)).fetchone())


def current(db,identity,now=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_opening'").fetchone():
        return None
    now=time.time() if now is None else now
    row=db.execute('''SELECT o.line,o.heard,o.trip,o.answered FROM fa_opening o JOIN fa_actor a
        ON a.c=o.c AND a.id=o.id AND a.token=o.life WHERE o.c=? AND o.id=? AND a.due!=2147483647
        AND EXISTS(SELECT 1 FROM fa_options WHERE k='enabled' AND v=1)''',identity).fetchone()
    if not row or row[1] is None or not -1<=now-row[1]<=900:
        return None
    return dict(line=row[0],stamp=row[1],trip=row[2],answered=row[3],
                active=bool(row[2] and row[2]==trip_key(db,*identity)),recent=now-row[1]<=180)


def response(opening,text):
    if not opening:
        return ''
    text=text.strip()
    if opening['trip']:
        _,_,site,gold,_=json.loads(opening['trip'])
        if NO.fullmatch(text) and opening['answered']<2:
            return "All right. I'll leave you to it."
        if YES.fullmatch(text) or ACCEPT.fullmatch(text):
            if not opening['active'] or not opening['recent'] or opening['answered']==2:
                return f"That offer was for {site}. Let's check our plans again before setting out."
            return 'join'
        if REPEAT.search(text) or TERMS.search(text) or re.search(rf"\b{gold}\s*gold\b",text,re.I):
            if not opening['active']:
                return f"I offered {gold} gold for a trip to {site}. That outing is over."
            return f"We're going to {site}. Your share is {gold} gold if you come and help with the search."
    if REPEAT.search(text):
        return 'I said, “'+opening['line']+'”'
    return ''
