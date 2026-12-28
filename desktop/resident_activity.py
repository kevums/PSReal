"""Relate a resident's plan to movement witnessed in the loaded game."""
import json
import math
import time


def next_leg(catalog, cell, position, destination, point):
    if cell.casefold() == destination.casefold():
        return destination, point
    if not cell.startswith('#'):
        exit_door = catalog.doors.get(cell.casefold())
        if exit_door:
            return exit_door[0], exit_door[1]
        link=catalog.interior_exit(cell,destination)
        if link:return link
    elif not destination.startswith('#'):
        entrance = catalog.doors.get(destination.casefold())
        if entrance and (entrance[0] != cell or math.dist(position, entrance[1]) > 180):
            return entrance[0], entrance[1]
    return destination, point


def observe(db, campaign, actor, cell, point, previous, package, now):
    successive = previous and (cell == previous['cell'] or (cell.startswith('#') and previous['cell'].startswith('#'))) and 0 < now - previous['seen'] < 20
    if package in ('hunting','seated'):
        state = package
    elif successive:
        moved = math.dist(point, json.loads(previous['pos'])) >= 16
        state = ('traveling' if package == 'travel' else 'moving') if moved else 'stationary'
    else:
        state = 'unconfirmed'
    db.execute('INSERT OR REPLACE INTO fa_motion VALUES(?,?,?,?)', (campaign, actor, state, now))


def recent(db, identity):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fa_motion'").fetchone():
        return 'unconfirmed'
    row = db.execute('SELECT state FROM fa_motion WHERE c=? AND id=? AND seen BETWEEN ? AND ?',
                     (*identity, time.time()-20, time.time()+1)).fetchone()
    return row[0] if row else 'unconfirmed'


def account(day):
    state = day.get('observed', 'unconfirmed')
    if state == 'seated':
        return "I've taken a seat for a little while."
    if state == 'hunting':
        return "I've found some game. I'm in the middle of the hunt."
    if day.get('journey'):
        return day['journey']
    if day.get('visit'):
        return day['visit']
    activity = day.get('planned_activity', day.get('activity', ''))
    plan = {
        'looking for a place to sit': "I'd like to find a seat for a little while.",
        'hunting': "I plan to look for game.",
        'collecting plants': "I'm hoping to find some plants.",
        'searching for treasure': "I want to search the area for valuables.",
        'traveling to hunt for treasure': "There's a place I want to search for treasure.",
        'exploring a cave': "I have a cave in mind to explore.",
        'traveling by boat': "I'm planning to take a boat.",
        'taking a silt strider': "I'm planning to take a silt strider.",
        'staying home': "I'm planning to stay home.",
    }.get(activity, f"My plan for the day is {activity}." if activity else "")
    lead = {'stationary':"I've stopped here for a bit.", 'traveling':"I was on my way when we spoke.",
            'moving':"I've been moving about."}.get(state, '')
    return ' '.join(part for part in (lead, plan, day.get('earlier_visit', '')) if part)
