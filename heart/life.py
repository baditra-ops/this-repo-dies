"""The repo's one life, as plain rules on a state dict. No network here; run.py does the GitHub side.

The rules, exactly (the README repeats them):
- Puzzle N opens at a fixed time (midnight UTC in the real run) and must be solved within one period (24 h),
  counted from when the robot really posts it (GitHub's timer can be late).
  Puzzle 1 gets a longer launch window so the first rescuers can find it.
- The first correct answer saves the repo. The time left at that moment is recorded next to the rescuer's name.
  Puzzle N+1 then opens at the next opening time, so there is one puzzle a day, never more.
- Launch week: puzzles 2 to `grace` (7) get two periods instead of one, so a quiet day early on can't kill it
  before people find it.
- One save per account per cooldown (3 days in the real run), so no single person or bot can hold it up, yet a
  small crowd of 3 regulars can still keep it alive.
- Wrong answers do nothing. Answers after the deadline do nothing. Each account gets 5 tries per puzzle, so
  nobody can just post every number until one works.
- If the robot itself didn't run for more than 90 minutes before a deadline (GitHub down or late), it can't
  be sure people could reach it, so that deadline moves to one hour after the robot is back, once per puzzle.
- If the deadline passes with the puzzle unsolved, the repo dies. Dying is final: every rule below refuses to
  run on a dead state, and nothing brings it back.
- If puzzle 100 is solved, the letter opens.
"""
import copy

LETTER_DAY = 100
MAX_TRIES = 5
OUTAGE = 90 * 60     # no heartbeat for this long before a deadline means the robot was down, not the players
EXTRA = 60 * 60      # the time it gives back, once per puzzle


class Dead(Exception):
    pass


def new(now, period=86400, launch=3 * 86400, cooldown=3 * 86400, grace=7):
    opens = now
    return {"period": period, "cooldown": cooldown, "born": now, "day": 1, "opens": opens,
            "deadline": opens + launch, "start_left": launch, "solved": False, "saves": [],
            "died_day": None, "died_at": None, "letter_open": False, "now": now, "grace": grace,
            "beat": now}


def next_open(t, period):
    """The next opening time strictly after t: the next midnight UTC when period is a day."""
    return (int(t) // period + 1) * period


def alive(state):
    return state["died_day"] is None


def tick(state, now):
    """Move the clock forward. Returns (new state, list of events): 'died', 'opened', 'letter', 'extended'."""
    s = copy.deepcopy(state)
    s["now"] = now
    last_beat, s["beat"] = s.get("beat"), now
    if not alive(s):
        return s, []
    if s["letter_open"]:
        return s, []
    ev = []
    if not s["solved"] and now >= s["deadline"]:
        if last_beat is not None and s["deadline"] - last_beat > OUTAGE and s.get("extended") != s["day"]:
            s["extended"], s["deadline"] = s["day"], now + EXTRA
            return s, ["extended"]
        s["died_day"], s["died_at"] = s["day"], s["deadline"]
        return s, ["died"]
    if s["solved"]:
        if s["day"] >= LETTER_DAY:
            s["letter_open"] = True
            return s, ["letter"]
        nxt = next_open(s["saves"][-1]["at"], s["period"])
        if now >= nxt:
            s["day"] += 1
            window = s["period"] * (2 if s["day"] <= s.get("grace", 0) else 1)
            # GitHub's timer can run late. The clock starts when the puzzle is really posted, so a late robot
            # never eats into anyone's time.
            s["opens"], s["deadline"], s["solved"] = now, now + window, False
            ev.append("opened")
    return s, ev


def answer(state, now, user, correct):
    """Someone answered today's puzzle. Returns (new state, verdict).

    verdicts: 'saved', 'wrong', 'late' (past the deadline), 'solved' (already saved today), 'cooldown',
    'dead', 'not-open' (puzzle not open yet)."""
    s = copy.deepcopy(state)
    if not alive(s):
        return s, "dead"
    if s["solved"]:
        return s, "solved"
    if now < s["opens"]:
        return s, "not-open"
    if now >= s["deadline"]:
        return s, "late"
    if not correct:
        return s, "wrong"
    last = [v for v in s["saves"] if v["user"].lower() == user.lower()]
    if last and now - last[-1]["at"] < s["cooldown"]:
        return s, "cooldown"
    s["saves"].append({"day": s["day"], "user": user, "left": int(s["deadline"] - now), "at": int(now)})
    s["solved"] = True
    s["now"] = now
    return s, "saved"
