"""Persist observed NPC deaths and expire their local memories after a full UTC day."""

import re
import sqlite3
import time
from contextlib import closing


DAY = 86400
_DEATH_ID = re.compile(r"[A-Za-z0-9_.:-]{1,100}\Z")


def ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS npc_deaths (
        campaign TEXT NOT NULL, npc TEXT NOT NULL, death_id TEXT NOT NULL,
        dead_at INTEGER NOT NULL, processed INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(campaign,npc,death_id))""")
    db.execute("""CREATE INDEX IF NOT EXISTS npc_deaths_due ON npc_deaths(dead_at)
        WHERE processed=0""")
    db.execute("""CREATE TABLE IF NOT EXISTS retired_turns (
        campaign TEXT NOT NULL, npc TEXT NOT NULL, turn_id TEXT NOT NULL,
        PRIMARY KEY(campaign,turn_id))""")


def epoch(db, campaign, npc):
    row = db.execute("""SELECT death_id FROM npc_deaths
        WHERE campaign=? AND npc=? AND processed=1 ORDER BY dead_at DESC, death_id DESC LIMIT 1""",
        (campaign, npc)).fetchone()
    return row[0] if row else None


def _due(db, now, campaign, npc):
    where, args = ["processed=0", "dead_at<=?"], [now - DAY]
    if campaign is not None:
        where.append("campaign=?")
        args.append(campaign)
    if npc is not None:
        where.append("npc=?")
        args.append(npc)
    return db.execute("SELECT campaign,npc,dead_at,death_id FROM npc_deaths WHERE "
                      + " AND ".join(where) + " ORDER BY dead_at,death_id", args).fetchall()


def _expire(db, now, campaign, npc):
    changed = set()
    for scope, actor, stamp, death in _due(db, now, campaign, npc):
        key = (scope, actor)
        last = db.execute("""SELECT dead_at,death_id FROM npc_deaths
            WHERE campaign=? AND npc=? AND processed=1 ORDER BY dead_at DESC,death_id DESC LIMIT 1""", key).fetchone()
        if last is None or (stamp, death) > tuple(last):
            db.execute("""INSERT OR IGNORE INTO retired_turns(campaign,npc,turn_id)
                SELECT campaign,npc,turn_id FROM turns WHERE campaign=? AND npc=?""", key)
            # Older installations may have only the original conversation/relationship tables.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='action_offers'").fetchone():
                db.execute("DELETE FROM action_offers WHERE campaign=? AND npc=?", key)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='introductions'").fetchone():
                db.execute("DELETE FROM introductions WHERE campaign=? AND (npc=? OR source=?)", (*key,actor))
                db.execute("DELETE FROM pending_introduction WHERE campaign=? AND (target=? OR source=?)", (*key,actor))
                db.execute("DELETE FROM personal_favor WHERE campaign=? AND npc=?",key)
            db.execute("DELETE FROM turns WHERE campaign=? AND npc=?", key)
            db.execute("DELETE FROM relationships WHERE campaign=? AND npc=?", key)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fa_actor'").fetchone():
                from full_access import erase_actor
                erase_actor(db,*key)
            changed.add(key)
        db.execute("UPDATE npc_deaths SET processed=1 WHERE campaign=? AND npc=? AND death_id=?", (*key, death))
    return sorted(changed)


def expire(db_path, campaign=None, npc_id=None, *, now=None):
    now = int(time.time() if now is None else now)
    with closing(sqlite3.connect(db_path, timeout=10)) as db:
        ensure(db)
        if not _due(db, now, campaign, npc_id):
            return []
        with db:
            db.execute("BEGIN IMMEDIATE")
            return _expire(db, now, campaign, npc_id)


def report(db_path, campaign, npc_id, death_id, dead_at, *, now=None):
    now = int(time.time() if now is None else now)
    if (not isinstance(death_id, str) or not _DEATH_ID.fullmatch(death_id)
            or type(dead_at) is not int or not 1 <= dead_at <= now + 300):
        raise ValueError("Invalid NPC death identifier or UTC timestamp")
    stamp = int(dead_at)
    with closing(sqlite3.connect(db_path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        ensure(db)
        first_report=db.execute("""INSERT OR IGNORE INTO npc_deaths(campaign,npc,death_id,dead_at)
            VALUES(?,?,?,?)""", (campaign, npc_id, death_id, stamp)).rowcount
        recorded = db.execute("SELECT dead_at FROM npc_deaths WHERE campaign=? AND npc=? AND death_id=?",
                              (campaign, npc_id, death_id)).fetchone()[0]
        if recorded != stamp:
            raise ValueError("NPC death identifier already has a different timestamp")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_age'").fetchone() and db.execute(
                "SELECT 1 FROM npc_deaths WHERE campaign=? AND npc=? AND processed=0",(campaign,npc_id)).fetchone():
            db.execute('UPDATE fa_age SET ended=coalesce(ended,(SELECT clock FROM fa_world WHERE c=?)) WHERE c=? AND id=?',(campaign,campaign,npc_id))
            db.execute('UPDATE fa_lifetime SET ended=coalesce(ended,(SELECT seconds FROM fa_hostclock WHERE c=?)) WHERE c=? AND id=?',(campaign,campaign,npc_id))
            from expeditions import stop
            stop(db,campaign,npc_id)
            if first_report:
                lost=db.execute('SELECT name FROM fa_actor WHERE c=? AND id=?',(campaign,npc_id)).fetchone()
                if lost:
                    db.execute("""UPDATE fa_actor SET activity='cry',story=?,step=step+1,
                        due=(SELECT clock+45 FROM fa_world WHERE c=?) WHERE c=? AND guard=0
                        AND due!=2147483647 AND activity NOT IN ('trail','search') AND id IN (
                        SELECT CASE WHEN a=? THEN b ELSE a END FROM fa_social
                        WHERE c=? AND (a=? OR b=?) AND visits>=3 AND affinity>=16)""",
                        ('Grieving for '+lost[0]+'.',campaign,campaign,npc_id,campaign,npc_id,npc_id))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fa_actor'").fetchone():
            db.execute("UPDATE fa_actor SET due=2147483647 WHERE c=? AND id=? AND EXISTS "
                       "(SELECT 1 FROM npc_deaths WHERE campaign=? AND npc=? AND processed=0)",(campaign,npc_id,campaign,npc_id))
        return _expire(db, now, campaign, npc_id)
