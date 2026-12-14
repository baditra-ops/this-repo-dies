<a href="../../issues?q=is%3Aissue+label%3Apuzzle+sort%3Acreated-desc"><picture><source media="(max-width: 600px)" srcset="../../raw/heart/heart-phone.png"><img src="../../raw/heart/heart.png" width="100%" alt="This repo's heart: how long it has left, the sealed letter, and every day it was saved. Opens today's puzzle."></picture></a>

# This repo has one life

Every day it posts a puzzle. If nobody solves it before its deadline (24 hours, longer in the first week), the repo dies. Dying is final.

**[Solve today's puzzle →](../../issues?q=is%3Aissue+is%3Aopen+label%3Apuzzle)** · [The Wall of rescuers](../../blob/heart/WALL.md) · [Its obituary, drafted in advance](../../blob/heart/OBITUARY.md)

It talks only when something happens: when someone saves it, when a new puzzle opens, and when it dies.
Everything it says is filled in from what really happened.

It carries a sealed letter. The letter opens on day 100, if the repo is still alive. Its key is built from the
answers to all 100 puzzles, so every save is a piece of it. If the repo dies first, its robot destroys the rest
of the key, and the letter can never be opened. Not by you, not by the owner, not by anyone.

If it lives, its robot also writes every rescuer into `SURVIVORS.md` on main, straight from the real saves, and
posts a gift for the survivors: a real open problem, picked near the end so it's still open on day 100, and
sealed the same way.

Puzzle 100 is sealed too. It stays locked until the day it opens. The answers before it might be trying to tell you.

**[Deathwatch](../../issues?q=label%3Adeathwatch)**: subscribe to that issue and you'll get one notification each
time a puzzle is down to its last 3 hours and nobody has saved it.

## How to save it

Today's puzzle is a short list of whole numbers made by a hidden rule. Reply to the puzzle issue with the next
number. The first right answer saves the repo and puts your name on the Wall, next to how close it came.

Want it to count in your GitHub contributions? Save it with a pull request instead: add one new file,
`saves/day-N.txt` (N is the puzzle number, so `saves/day-1.txt` for puzzle 1), with your answer in it. The robot checks it on its next run (within about 15 minutes) and merges it if it was right and in time when you opened it.

## The rules

- Puzzle N opens at midnight UTC. Whoever solves it first, before its deadline, saves the repo. The clock starts
  when the robot really posts the puzzle, so if GitHub runs it late, nobody loses time.
- Launch week: puzzle 1 gets 3 days and puzzles 2 to 7 get 2 days each, so the first rescuers have time to
  find it. From puzzle 8 on, it's 24 hours.
- After a save, the next puzzle opens at the next midnight. One puzzle a day, never more.
- The puzzles get harder on a fixed curve. Days 1 to 9 are one rule with a small twist, never plain adding.
  From day 10 new kinds of rules join in, from day 19 the gentlest ones drop out, from day 28 two rules are mixed
  together, and from day 55 one number in the middle is hidden too. Nobody can make them easier later.
- One save per GitHub account every 3 days, so it can't rest on one person (or one bot), but three regulars
  taking turns can keep it alive. AI help is fine. It's part of the story.
- Wrong answers do nothing. Each account gets 5 tries per puzzle, so nobody can post every number until one
  works. An answer counts from the time it was posted (or last edited), not from when the robot reads it, and
  an edited answer is checked again.
- Every puzzle has exactly one right answer: a puzzle is thrown away before it's posted if a simpler rule fits
  its numbers but gives a different next one.
- If GitHub itself is down before a deadline (the robot hasn't run for over 90 minutes), the robot can't be sure
  anyone could reach it, so it adds one hour after it's back. Once per puzzle, never more.
- If puzzle 100 is solved, the letter opens. If any deadline passes first, the repo dies: the robot deletes the
  letter's key and the puzzle seed (without both, the key can never be rebuilt, by anyone, the owner included),
  closes the puzzle, posts its obituary naming everyone who kept it alive, and turns itself off.
- It is born once. If its state were ever lost, the robot refuses to start a new life.

## How it works

Plain Python and three small GitHub Actions workflows, no outside services. Every 15 minutes, on every comment answer, and
whenever a deadline or a new puzzle is due (the [pacemaker](.github/workflows/pacemaker.yml) makes sure of that
even when GitHub's own timer is late), the robot ([heart/run.py](heart/run.py)) reads everything new, judges it, moves the clock
([heart/life.py](heart/life.py)) and repaints the picture ([paint/paint.py](paint/paint.py)). Each puzzle is
built from a secret seed and the day number ([heart/puzzles.py](heart/puzzles.py)), so no answer is ever written
down in the repo. The picture, the Wall and the state live on the `heart` branch, rewritten every run with no
history.

The letter is AES-GCM encrypted ([LETTER.enc](LETTER.enc)), with a key built from a random key and all 100
answers ([heart/letter.py](heart/letter.py)). The plan for puzzle 100 is sealed the same way
([FINAL.enc](FINAL.enc)), locked with the puzzle seed. Both were sealed once with [heart/seal.py](heart/seal.py),
which hands the secrets straight to this repo's Actions secrets, so nobody has ever seen them. The survivors'
gift is sealed near the end with its own key (`python -m heart.seal --gift`); death deletes that key too.

Run the checks yourself: `pip install -r requirements.txt && python -m pytest`.
