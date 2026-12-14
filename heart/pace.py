"""The pacemaker: how long to wait before the next heartbeat is due.

GitHub's 15-minute timer can be late or, on a new repo, silent for hours. The game can't depend on it, so the
heartbeat also keeps itself going: after every beat, a small waiter sleeps until the next thing that has to
happen (a deadline or a puzzle opening), then starts the next beat. Only one waiter ever runs; a newer one
replaces it. When the repo is dead or the letter is open, nothing is due and the chain stops.

    python -m heart.pace STATE_JSON      prints the seconds to wait, or nothing when the chain should stop
"""
import json
import sys
import time

from heart import life

MAX_WAIT = 50 * 60   # a job may run at most 6 h; short waits also catch a missed beat quickly
MIN_WAIT = 60
WARN = 3 * 3600   # same as run.WARN: the Deathwatch warning time


def wait(state, now):
    if not life.alive(state) or state.get("letter_open"):
        return None
    if state["solved"]:
        due = life.next_open(state["saves"][-1]["at"], state["period"])
    else:
        due = state["deadline"]
        warn_at = state["deadline"] - WARN
        if state.get("warned") != state["day"] and warn_at > now:
            due = warn_at  # wake in time to send the Deathwatch warning

    return int(min(MAX_WAIT, max(MIN_WAIT, due - now + 30)))


def until_birth(cfg, now):
    """No state yet: wait for the start time (in steps of at most MAX_WAIT), then beat."""
    return int(min(MAX_WAIT, max(MIN_WAIT, cfg.get("start", 0) - now + 30)))


if __name__ == "__main__":
    if sys.argv[1] == "--birth":
        print(until_birth(json.load(open(sys.argv[2], encoding="utf-8")), time.time()))
        sys.exit()
    w = wait(json.load(open(sys.argv[1], encoding="utf-8")), time.time())
    if w is not None:
        print(w)
