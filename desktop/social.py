"""Permission-based introductions and private, player-declared promises."""
import re
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS introductions (
    campaign TEXT, npc TEXT, source TEXT, source_name TEXT, alias TEXT, seq INTEGER PRIMARY KEY,
    UNIQUE(campaign,npc,source));
CREATE TABLE IF NOT EXISTS pending_introduction (
    campaign TEXT PRIMARY KEY, source TEXT, target TEXT, name TEXT, alias TEXT, offer TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS personal_favor (
    campaign TEXT, npc TEXT, promise TEXT, PRIMARY KEY(campaign,npc));
"""


def source(db, identity):
    return db.execute("SELECT source_name,alias FROM introductions WHERE campaign=? AND npc=? "
                      "ORDER BY seq DESC LIMIT 1",identity).fetchone()


def favor(db, identity):
    row = db.execute("SELECT promise FROM personal_favor WHERE campaign=? AND npc=?",identity).fetchone()
    return row[0] if row else ""


def parse(text):
    clean = text.strip().rstrip(".!?")
    line = clean.casefold().replace("’","'")
    if line in ("who introduced me", "who introduced us", "who told you my name", "how do you know my name"):
        return "source", None
    if line in ("who can you introduce me to", "who do you know", "who do you know here",
                "who are your acquaintances", "list acquaintances"):
        return "list", None
    if line in ("yes, introduce me","yes introduce me","confirm introduction") and "?" not in text:
        return "confirm", None
    if line in ("cancel introduction","don't introduce me","do not introduce me"):
        return "cancel", None
    request = re.fullmatch(r"(?:please )?introduce me to (.+?) as (.+)",clean,re.I)
    if request:
        return "offer", request.groups()
    if re.search(r"\bintroduce me\b",line):
        return "help", None
    if line in ("what favor do i owe you","do i owe you a favor","what favour do i owe you","what did i promise you"):
        return "balance", None
    if "?" not in text:
        if line in ("we're even","settle our favor","settle our favour","i've repaid my favor"):
            return "settle", None
        pledge = re.fullmatch(r"i owe you a favou?r(?:[.,: ]+(.+))?",clean,re.I)
        if pledge:
            return "pledge", pledge[1] or "a favor"
    return None


def contacts(context, speaker):
    rows=context.get("contacts",[])
    if not isinstance(rows,list) or len(rows)>16:
        raise ValueError("Invalid nearby contacts.")
    people={}
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError("Invalid contact.")
        actor, name = row.get("id"), row.get("name")
        if (not isinstance(actor,str) or len(actor)>150 or not actor.isprintable()
                or not re.fullmatch(r".+@-?\d+\.[1-9]\d*",actor)
                or not isinstance(name,str) or not name.strip() or not name.isprintable()
                or len(name.encode())>100 or actor.casefold() in people):
            raise ValueError("Invalid contact identity.")
        if actor.casefold()!=speaker:
            people[actor.casefold()]=(name.strip(),row.get("guild") is True)
    return people


def apply(db, identity, npc, context, turn_id, intent, visitor_name):
    """Called in the same write transaction as the deduplicated turn."""
    campaign,speaker=identity
    kind,args=intent
    if kind=="source":
        row=source(db,identity)
        if row:
            return f"{row[0]} introduced you as {row[1]}."
        return f"You gave me the name {visitor_name}." if visitor_name else "Nobody has introduced us."
    owed=favor(db,identity)
    if kind=="balance":
        return f"You promised me {owed}." if owed else "You owe me nothing."
    if kind=="cancel":
        db.execute("DELETE FROM pending_introduction WHERE campaign=? AND source=?",identity)
        return "I won't share a name."
    if kind=="help":
        return "I haven't shared anything. Say 'Introduce me to' followed by a name and 'as' followed by your chosen name."
    if context is None:
        return "Enable NPC actions to arrange introductions or favors."
    if kind=="settle":
        db.execute("DELETE FROM personal_favor WHERE campaign=? AND npc=?",identity)
        return "We're even."
    if kind=="pledge":
        if owed:
            return f"You already promised me {owed}. Say 'Settle our favor' when we're even."
        if not args.isprintable() or len(args.encode())>170:
            return "Tell me the favor in a few words."
        db.execute("INSERT INTO personal_favor VALUES(?,?,?)",(*identity,args))
        return f"I'll remember your promise of {args}."
    if context.get("crowded"):
        return "It's too crowded here. Let's move closer to them somewhere quieter."
    if "contacts" not in context:
        return "I can't see who's nearby. Check NPC actions and the game update."
    people=contacts(context,speaker)
    if kind=="list":
        if not people:
            return "I can't see anyone to introduce you to here."
        line="I can introduce you to "
        for i,(name,guild) in enumerate(people.values()):
            part=(", " if i else "")+name+(" (guild)" if guild else "")
            if len((line+part).encode())>340:
                line+=", and others"
                break
            line+=part
        return line+". Say 'Introduce me to' their name and 'as' the name to share."
    if kind=="offer":
        requested,alias=args
        if (len(alias.encode())>64 or len(alias.split())>4 or
                not re.fullmatch(r"[^\W\d_]+(?:[ ’'-][^\W\d_]+)*",alias)
                or re.search(r"\b(?:and|but|not|if|or|please)\b",alias,re.I)):
            return "Which single name should I share?"
        guild=requested.casefold() in ("your guild contact","your guildmate")
        found=[k for k,(name,same) in people.items()
               if (same if guild else name.casefold()==requested.casefold())]
        if not found:
            return "I can't see that person here. Ask who I can introduce you to."
        target=found[0]
        name=people[target][0]
        if len(found)!=1 or sum(n.casefold()==name.casefold() for n,_ in people.values())!=1:
            return "I can't tell which person you mean. Use their full name or come closer to one of them."
        db.execute("INSERT OR REPLACE INTO pending_introduction VALUES(?,?,?,?,?,?,?)",
                   (*identity,target,name,alias,turn_id,int(time.time())))
        return f"Shall I introduce you to {name} as {alias}? Say 'Yes, introduce me' to share only that name."
    pending=db.execute("SELECT target,name,alias,offer,at FROM pending_introduction "
                       "WHERE campaign=? AND source=?",identity).fetchone()
    latest=db.execute("SELECT turn_id FROM turns WHERE campaign=? ORDER BY seq DESC LIMIT 1",(campaign,)).fetchone()
    db.execute("DELETE FROM pending_introduction WHERE campaign=? AND source=?",identity)
    if not pending or latest!=(pending[3],) or not 0<=time.time()-pending[4]<=300:
        return "Please tell me whom to introduce you to and what name to share again."
    target,name,alias=pending[:3]
    if (people.get(target,("",))[0]!=name or sum(n.casefold()==name.casefold() for n,_ in people.values())!=1):
        return "I can no longer tell that they're here. I haven't shared anything."
    introducer=npc.get("name")
    if not isinstance(introducer,str) or not introducer.strip() or not introducer.isprintable() or len(introducer.encode())>120:
        return "I can't make the introduction."
    db.execute("INSERT OR REPLACE INTO introductions(campaign,npc,source,source_name,alias) VALUES(?,?,?,?,?)",
               (campaign,target,speaker,introducer,alias))
    return f"{name}, meet {alias}."
