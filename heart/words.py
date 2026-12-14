"""Everything the robot says, in one place, in plain words."""
import os
from datetime import datetime, timezone

from heart import life, puzzles


REPO = "https://github.com/" + os.environ.get("GITHUB_REPOSITORY", "connabyss/this-repo-dies")


OWNER = os.environ.get("GITHUB_REPOSITORY", "connabyss/this-repo-dies").split("/")[0]


def at(user):
    """@name pings a person. The owner is never pinged by his own robot: his mentions are his to-do list."""
    return user if user.lower() == OWNER.lower() else f"@{user}"


def hm(secs):
    secs = max(0, int(secs))
    h, m = divmod(secs // 60, 60)
    if h >= 48:
        return f"{h // 24} d {h % 24} h"
    return (f"{h} h {m:02d} m" if m else f"{h} h") if h else f"{m} min"


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%b %-d, %H:%M UTC")


def window(s, day):
    return s["period"] * (2 if day <= s.get("grace", 0) else 1)


def rescuers(s):
    """Everyone who ever saved it, in order of their first save."""
    seen = []
    for v in s["saves"]:
        if v["user"] and v["user"] not in seen:
            seen.append(v["user"])
    return seen


def closest(s):
    return min(s["saves"], key=lambda v: v["left"]) if s["saves"] else None


def days(secs):
    d = round(secs / 86400)
    return "day" if d == 1 else f"{d} days" if d else hm(secs)


def puzzle_line(seed, day):
    terms, ans, why = puzzles.make(seed, day)
    if day == puzzles.LAST_DAY and puzzles.plan(seed):
        return f"puzzle {day}, the last one. The answer was **{ans}**: {why}."
    return f"puzzle {day}: `{puzzles.text(terms)}`. The answer was **{ans}** ({why})."


def issue_title(s):
    if s["day"] == puzzles.LAST_DAY and s.get("final"):
        return f"Puzzle {s['day']}, the last one: solve it by {utc(s['deadline'])} and my letter opens"
    return f"Puzzle {s['day']}: solve it by {utc(s['deadline'])} or this repo dies"


def final_body(s, seed):
    """Puzzle 100. Its question was sealed with the plan (FINAL.enc), so it stayed locked until today."""
    return f"""*{mood(s)}*

{puzzles.plan(seed)["final_body"]}

- **Deadline: {utc(s['deadline'])}.** If it's solved by then, **this repo lives and its letter opens.**
  If not, it dies with its letter unread.
- You get {life.MAX_TRIES} tries. One save per account every {days(s['cooldown'])}, as always.
- Pull requests work too: add `saves/day-{s['day']}.txt` with your answer.

How the rules work, exactly: [README]({REPO}#the-rules)."""


def out_of_tries(s, user):
    return (f"{at(user)}, that's {life.MAX_TRIES} tries on puzzle {s['day']}, the most one account gets, so "
            f"I won't check more answers from you today. It keeps people from posting every number until one works.")


def extended(s):
    return (f"My robot didn't run for a while before this deadline (GitHub was down or late), so I can't be sure "
            f"you could reach me. One more hour: **the new deadline is {utc(s['deadline'])}.** This happens at "
            f"most once per puzzle.")


WATCH_TITLE = "Deathwatch: subscribe here to hear when this repo is about to die"


def watch_body(s):
    return f"""Subscribe to this issue (the **Subscribe** button on the right, or **Notifications > Subscribe** on the
phone) and you'll get one notification each time a puzzle is down to its last 3 hours and nobody has saved it.

That's the only thing posted here. Nobody gets @mentioned, so only people who chose to watch hear about it.

- The puzzle: [today's puzzle]({REPO}/issues?q=is%3Aissue+is%3Aopen+label%3Apuzzle)
- The rules: [README]({REPO}#the-rules)"""


def warn(s, now):
    return (f"**Puzzle {s['day']} has {hm(s['deadline'] - now)} left and nobody has saved it.** It dies at "
            f"{utc(s['deadline'])}. Solve it here: #{s['issue']}")


def watch_death(s):
    return f"It died on day {s['died_day']}, at {utc(s['died_at'])}. The last thing it said is on #{s['issue']}."


def watch_letter(s):
    return f"Puzzle 100 was solved. It lived, and its letter is open: #{s['issue']}."


def mood(s):
    """The repo's first line when a puzzle opens. Only facts from the state."""
    if s["day"] == 1:
        return f"Day 1. I was born {utc(s['born'])}. Nobody has saved me yet."
    n, c = len(rescuers(s)), closest(s)
    who = "1 person has" if n == 1 else f"{n} people have"
    line = f"Day {s['day']}. Still alive. {who} kept me going so far."
    if c and c["left"] < s["period"] / 24:
        line += f" Closest call: day {c['day']}, {hm(c['left'])} left. I think about it a lot."
    return line


def issue_body(s, terms):
    return f"""*{mood(s)}*

**What comes next?**

## `{puzzles.text(terms)}`

A hidden rule made these whole numbers. Reply with the next one.{" A `?` is a number we hid; you don't need it." if None in terms else ""}

- **Deadline: {utc(s['deadline'])}**, {hm(s['deadline'] - s['opens'])} after this puzzle opened. The picture on the
  [front page]({REPO}) always shows the time left. If nobody gets it by then, this repo dies, for good.
- **First right answer saves it** and puts your name on the Wall, next to how close it came.
- Wrong answers do nothing (you'll get a 😕). You get {life.MAX_TRIES} tries per puzzle.
- One save per account every {days(s['cooldown'])}, so it can't be one person's job.
- Want a warning before it dies? Subscribe to the [Deathwatch]({REPO}/issues?q=label%3Adeathwatch) issue.
- Want it in your GitHub contributions too? Save it with a pull request instead: add the file
  `saves/day-{s['day']}.txt` with your answer in it. The robot merges it if it's right.

How the rules work, exactly: [README]({REPO}#the-rules)."""


CLOSERS = ["Don't get attached.", "I'm not saying thank you. (Thank you.)",
           "The puzzles don't get easier. I checked.", "See you tomorrow. Probably."]


def saved(s):
    """The repo's reply to a save, in its own voice, from the state only. `bought` is the real time until the
    next deadline: the wait for the next puzzle plus that puzzle's window."""
    v = s["saves"][-1]
    nxt = life.next_open(v["at"], s["period"])
    bought = nxt + window(s, s["day"] + 1) - v["at"]
    mine = sum(1 for x in s["saves"] if x["user"].lower() == v["user"].lower())
    had = hm(v["left"])
    now_have = f"safe until {utc(v['at'] + bought)}**, {hm(bought)} from now"
    if len(s["saves"]) == 1:
        first = f"{at(v['user'])} is my first rescuer. I had **{had}** left. Now I'm **{now_have}. Don't get attached."
    elif v["left"] < s["period"] / 24:
        first = (f"{at(v['user'])} got here with **{had}** on the clock. I saw the light. "
                 f"Now I'm **{now_have}.")
    else:
        first = (f"{at(v['user'])} saved me with **{had}** left. Now I'm **{now_have}. "
                 f"{CLOSERS[s['day'] % len(CLOSERS)]}")
    extra = f" That's your save number {mine}." if mine > 1 else ""
    return (f"{first}{extra}\n\nPuzzle {s['day'] + 1} opens in {hm(nxt - v['at'])} ({utc(nxt)}), "
            f"and then the clock starts again. It will be a little harder.")


def cooldown(s, user):
    last = [v for v in s["saves"] if v["user"].lower() == user.lower()][-1]
    return (f"{at(user)}, you already saved it on day {last['day']}, and it's one save per account every "
            f"{days(s['cooldown'])}, "
            f"so this answer doesn't count either way. Someone else has to save it this time.")


def pr_bad(s):
    return (f"This pull request can't save the repo. A save is a pull request that adds exactly one new file, "
            f"`saves/day-{s['day']}.txt`, with your answer to today's puzzle in it. Closing this one.")


def pr_no(s, verdict):
    why = {"wrong": "that isn't the answer", "late": "it came after the deadline",
           "solved": "someone saved it first", "not-open": "that puzzle isn't open yet",
           "dead": "the repo is dead"}.get(verdict, verdict)
    return f"This save doesn't count: {why}. Closing it."


def death(s, seed):
    """The last thing it says. Names everyone who kept it alive (that pings them, once)."""
    day = s["died_day"]
    terms, ans, why = puzzles.make(seed, day)
    key = ("The key to my letter is gone. It can never be opened now. Not by you, not by the owner, not by anyone." if s.get("key_destroyed")
           else "My letter will never be opened.")
    names = rescuers(s)
    lines = [f"I died on day {day}, at {utc(s['died_at'])}.", "",
             f"Nobody solved {puzzle_line(seed, day)}", ""]
    if names:
        c = closest(s)
        lines += [f"{len(names)} {'person' if len(names) == 1 else 'people'} kept me alive through {day - 1} "
                  f"{'puzzle' if day == 2 else 'puzzles'}: " + ", ".join(f"{at(n)}" for n in names) + ".",
                  f"Closest call: {at(c['user'])}, {hm(c['left'])} left on day {c['day']}.", ""]
    else:
        lines += ["Nobody ever saved me.", ""]
    lines += [key, "", f"My obituary: [OBITUARY.md]({REPO}/blob/heart/OBITUARY.md)"]
    return "\n".join(lines)


def letter(s, text):
    return f"Puzzle 100 was solved. **This repo lived.** Here is the letter it kept sealed for 100 days:\n\n" + \
        "\n".join("> " + line for line in text.splitlines())


def wall(s):
    rows = [f"| {v['day']} | {at(v['user'])} | {hm(v['left'])} | {v.get('answer', '')} |" for v in s["saves"]]
    return ("# The Wall\n\nEveryone who saved this repo, how close it came, and the answer that saved it.\n\n"
            "| Day | Saved by | Time left | Answer |\n|---|---|---|---|\n" + "\n".join(rows) + "\n")


def obituary(s, seed):
    """Drafted from day 1 and readable now. Names every rescuer."""
    alive = life.alive(s)
    day = s["died_day"] or s["day"]
    lines = ["# Obituary", ""]
    if alive:
        lines += ["*Drafted in advance. I'm still alive. This is what it will say.*", ""]
    lines += [f"Born {utc(s['born'])}. " + (f"Alive so far, on puzzle {day}." if alive else
                                            f"Died {utc(s['died_at'])}, on day {day}."), ""]
    names = rescuers(s)
    if names:
        c = closest(s)
        lines += [f"Kept alive by {len(names)} {'person' if len(names) == 1 else 'people'}: "
                  + ", ".join(f"{at(n)}" for n in names) + ".", "",
                  f"Closest call: day {c['day']}, when {at(c['user'])} saved it with {hm(c['left'])} left.", ""]
    else:
        lines += ["Nobody has saved it yet." if alive else "Nobody ever saved it.", ""]
    if not alive:
        terms, ans, why = puzzles.make(seed, day)
        lines += [f"It died on {puzzle_line(seed, day)}", "",
                  "The letter it carried was never opened, and now it never can be."]
    return "\n".join(lines) + "\n"


def survivors(s):
    """SURVIVORS.md, written by the robot from the real saves only."""
    rows = [f"| {v['day']} | {at(v['user'])} | {hm(v['left'])} | {v.get('answer', '')} |" for v in s["saves"]]
    names = rescuers(s)
    return (f"# The survivors\n\nThis repo lived through all {puzzles.LAST_DAY} puzzles. "
            f"{len(names)} {'person' if len(names) == 1 else 'people'} kept it alive: "
            + ", ".join(at(n) for n in names) + ".\n\n"
            "Every save, how close it came, and the answer that saved it:\n\n"
            "| Puzzle | Saved by | Time left | Answer |\n|---|---|---|---|\n" + "\n".join(rows) + "\n")


def gift(text):
    return "**The survivors' gift**, sealed near the end so it would still be true today:\n\n" + text


def gift_late():
    return ("The letter promised a gift, picked near the end so it would still be true. It isn't sealed yet. "
            "That's on the owner, not on you. It will be posted here as soon as it is.")


GIFT_TITLE = "Pick the survivors' gift (needed by puzzle 100)"


def gift_ask(s):
    return (f"@{OWNER} this repo reached puzzle {s['day']}. The letter promises survivors a gift picked near the "
            f"end: a real open problem they can attack, still open on day 100.\n\n"
            f"Pick it, then seal it on your PC: `python -m heart.seal --gift gift.md`, and commit GIFT.enc. "
            f"This issue closes by itself once it's sealed.")


def gift_nudge(s):
    return (f"@{OWNER} puzzle {s['day']}, and the gift isn't sealed yet. If it's missing on day 100, the letter "
            f"opens anyway and says the gift is late.")
