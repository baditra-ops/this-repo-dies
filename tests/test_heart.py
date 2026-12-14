"""Offline checks of the rules, the puzzles, the robot's judging and the picture. No network, no keys."""
import base64
import json
import os

import pytest

from heart import life, puzzles, run, words

DAY = 86400
T0 = 1_800_000_000 // DAY * DAY  # a midnight UTC


def fresh(**kw):
    kw.setdefault("grace", 0)
    return life.new(T0, period=DAY, launch=3 * DAY, cooldown=7 * DAY, **kw)


def save(s, at, user="ana"):
    s, v = life.answer(s, at, user, True)
    assert v == "saved"
    return s


# ---- the rules ----

def test_launch_window_then_death_is_final():
    s = fresh()
    s, ev = life.tick(s, T0 + 3 * DAY - 1)
    assert ev == [] and life.alive(s)
    s, ev = life.tick(s, T0 + 3 * DAY)
    assert ev == ["died"] and s["died_day"] == 1
    # nothing works on a dead repo, ever
    s2, v = life.answer(s, T0 + 3 * DAY + 5, "ana", True)
    assert v == "dead" and not life.alive(s2)
    s3, ev = life.tick(s, T0 + 400 * DAY)
    assert ev == [] and s3["died_day"] == 1


def test_save_records_time_left_and_next_puzzle_opens_at_midnight():
    s = save(fresh(), T0 + 3 * DAY - 240)
    assert s["saves"][-1]["left"] == 240 and s["solved"]
    s, ev = life.tick(s, T0 + 3 * DAY - 1)
    assert ev == []  # still day 1 until midnight
    s, ev = life.tick(s, T0 + 3 * DAY)
    assert ev == ["opened"] and s["day"] == 2 and s["deadline"] == T0 + 4 * DAY  # on time: opens at midnight


def test_one_puzzle_a_day_even_when_saved_early():
    s = save(fresh(), T0 + 10)
    s, ev = life.tick(s, T0 + DAY)
    assert ev == ["opened"] and s["day"] == 2
    s = save(s, T0 + DAY + 5, "bo")
    s, ev = life.tick(s, T0 + DAY + 100)
    assert ev == [] and s["day"] == 2


def test_a_late_robot_never_eats_into_the_players_time():
    """If the robot wakes two days late after a save, puzzle 2 opens now, with its full window."""
    s = save(fresh(), T0 + 10)
    late = T0 + 2 * DAY + 5
    s, ev = life.tick(s, late)
    assert ev == ["opened"] and s["day"] == 2 and s["opens"] == late and s["deadline"] == late + DAY


def test_wrong_late_and_second_answers_do_nothing():
    s = fresh()
    s2, v = life.answer(s, T0 + 5, "ana", False)
    assert v == "wrong" and s2["saves"] == []
    s2, v = life.answer(s, T0 + 3 * DAY, "ana", True)
    assert v == "late"
    s = save(s, T0 + 5)
    s2, v = life.answer(s, T0 + 6, "bo", True)
    assert v == "solved" and len(s2["saves"]) == 1


def test_one_save_per_account_per_week_any_case():
    s = save(fresh(), T0 + 5, "Ana")
    for d in range(1, 7):
        s, _ = life.tick(s, T0 + d * DAY)
        s2, v = life.answer(s, T0 + d * DAY + 5, "ana", True)
        assert v == "cooldown"
        s = save(s, T0 + d * DAY + 5, f"helper{d}")
    s, _ = life.tick(s, T0 + 7 * DAY)
    s, v = life.answer(s, T0 + 7 * DAY + 5, "ana", True)
    assert v == "saved"


def test_letter_opens_after_puzzle_100():
    s = fresh()
    s["day"] = 100
    s = save(s, T0 + 5)
    s, ev = life.tick(s, T0 + 6)
    assert ev == ["letter"] and s["letter_open"]
    s, ev = life.tick(s, T0 + 50 * DAY)
    assert ev == [] and life.alive(s)


# ---- the puzzles ----

def test_puzzles_are_fair_and_repeatable_for_100_days():
    for d in range(1, 100):
        t, a, _ = puzzles.make("seed", d)
        assert (t, a) == puzzles.make("seed", d)[:2]
        known = [x for x in t if x is not None]
        assert len(set(known)) == len(known) and len(known) >= 4


def test_different_seeds_give_different_puzzles():
    assert puzzles.make("a", 1)[0] != puzzles.make("b", 1)[0]


@pytest.mark.parametrize("seed", ["k", "seed", "another"])
def test_no_puzzle_is_plain_adding_and_the_curve_climbs(seed):
    for d in range(1, 100):
        t, _, why = puzzles.make(seed, d)
        known = [x for x in t if x is not None]
        assert len({b - a for a, b in zip(known, known[1:])}) > 1, (d, t)  # never "add 7 each time"
        if d >= 28:
            assert "plus (" in why or "taking turns" in why, (d, why)          # two rules mixed
        if d >= 55:
            assert None in t                                              # and a hidden number


def test_first_nine_days_are_one_rule():
    for d in range(1, 10):
        t, _, why = puzzles.make("seed", d)
        assert "plus" not in why and None not in t


@pytest.mark.parametrize("reply", ["{a}", "the answer is {a}", "puzzle 7: {a}", "{a:,}", "**{a}**\n"])
def test_check_reads_the_last_number(reply):
    a = puzzles.make("s", 7)[1]
    assert puzzles.check("s", 7, reply.format(a=a))


@pytest.mark.parametrize("reply", ["", "no idea", "{a}0", "1{a}", "{a} or maybe 3"])
def test_check_rejects(reply):
    a = puzzles.make("s", 7)[1]
    assert not puzzles.check("s", 7, reply.format(a=a))


# ---- the robot, against a fake GitHub ----

class FakeGH:
    def __init__(self, comments=(), pulls=(), files=None, contents=None):
        self.comments, self.pulls, self.files, self.contents = list(comments), list(pulls), files or {}, contents or {}
        self.calls = []

    def pages(self, path):
        if path.endswith("/comments"):
            return self.comments
        if path.startswith("/pulls?"):
            return self.pulls
        return self.files[int(path.split("/")[2])]

    def call(self, method, path, body=None, token=None):
        self.calls.append((method, path, body, token))
        if method == "GET":
            return self.contents.get(path)
        if path == "/issues":
            return {"number": 77}
        return {}


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(i, user, body, t):
    return {"id": i, "user": {"login": user, "type": "User"}, "body": body, "created_at": iso(t), "updated_at": iso(t)}


def test_first_right_comment_by_time_wins_and_wrong_gets_a_reaction():
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    gh = FakeGH(comments=[comment(3, "late", str(a), T0 + 50), comment(1, "wrongo", "12345678901", T0 + 10),
                          comment(2, "first", f"it's {a}", T0 + 40)])
    s = run.judge(gh, s, "k", T0 + 100)
    assert [v["user"] for v in s["saves"]] == ["first"]
    assert s["saves"][0]["left"] == 3 * DAY - 40
    assert ("POST", "/issues/comments/1/reactions", {"content": "confused"}, None) in gh.calls
    assert ("PATCH", "/issues/5", {"state": "closed", "state_reason": "completed"}, None) in gh.calls
    assert s["seen"] == {"1": iso(T0 + 10), "2": iso(T0 + 40), "3": iso(T0 + 50)}


def test_seen_comments_and_bots_are_skipped():
    s = dict(fresh(), issue=5, seen={"9": iso(T0 + 5)})
    a = puzzles.make("k", 1)[1]
    bot = comment(20, "github-actions[bot]", str(a), T0 + 5)
    gh = FakeGH(comments=[comment(9, "old", str(a), T0 + 5), bot])
    s = run.judge(gh, s, "k", T0 + 100)
    assert s["saves"] == []


def test_edited_comment_counts_from_the_edit():
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    c = comment(1, "sneaky", str(a), T0 + 10)
    c["updated_at"] = iso(T0 + 3 * DAY + 60)  # edited in after the deadline
    s = run.judge(FakeGH(comments=[c]), s, "k", T0 + 4 * DAY)
    assert s["saves"] == []


def pr(n, user, t, sha="abc"):
    return {"number": n, "user": {"login": user}, "created_at": iso(t), "updated_at": iso(t),
            "head": {"sha": sha, "repo": {"full_name": f"{user}/this-repo-dies"}}}


def content(text):
    return {"content": base64.b64encode(text.encode()).decode()}


def test_pull_request_save_is_merged_at_its_head():
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    url = "https://api.github.com/repos/pat/this-repo-dies/contents/saves/day-1.txt?ref=abc"
    gh = FakeGH(pulls=[pr(8, "pat", T0 + 20)], files={8: [{"filename": "saves/day-1.txt", "status": "added"}]},
                contents={url: content(f"{a}\n")})
    s = run.judge(gh, s, "k", T0 + 100)
    assert s["saves"][0]["user"] == "pat"
    merges = [c for c in gh.calls if c[0] == "PUT"]
    assert merges and merges[0][1] == "/pulls/8/merge" and merges[0][2]["sha"] == "abc"


def test_pull_request_touching_anything_else_is_closed_unread():
    s = dict(fresh(), issue=5)
    gh = FakeGH(pulls=[pr(8, "pat", T0 + 20)],
                files={8: [{"filename": "saves/day-1.txt", "status": "added"},
                           {"filename": ".github/workflows/heart.yml", "status": "modified"}]})
    s = run.judge(gh, s, "k", T0 + 100)
    assert s["saves"] == [] and ("PATCH", "/pulls/8", {"state": "closed"}, None) in gh.calls
    assert not [c for c in gh.calls if c[0] == "GET"]  # its files were never read


def test_death_destroys_the_key_only_with_the_keeper_token(monkeypatch):
    s = dict(fresh(), issue=5, died_day=1, died_at=T0 + 3 * DAY)
    s["saves"] = [{"day": 1, "user": "ana", "left": 9, "at": T0}]
    monkeypatch.setenv("KEEPER_TOKEN", "kt")
    gh = FakeGH()
    monkeypatch.setenv("PUZZLE_SEED", "k")
    out = run.die(gh, s)
    assert ("DELETE", "/actions/secrets/LETTER_KEY", None, "kt") in gh.calls
    assert out["key_destroyed"]
    assert ("PUT", "/actions/workflows/heart.yml/disable", None, None) in gh.calls
    monkeypatch.delenv("KEEPER_TOKEN")
    gh = FakeGH()
    out = run.die(gh, s)
    assert not [c for c in gh.calls if c[0] == "DELETE"] and not out["key_destroyed"]


# ---- the words and the picture ----

def test_death_names_every_rescuer_once_and_tells_the_answer():
    s = save(fresh(), T0 + 5, "ana")
    s, _ = life.tick(s, T0 + DAY)
    s = save(s, T0 + DAY + 9, "bo")
    s, _ = life.tick(s, T0 + 2 * DAY)
    s, _ = life.tick(s, T0 + 3 * DAY - 600)  # the robot was running right up to the deadline
    s, ev = life.tick(s, T0 + 3 * DAY)
    assert ev == ["died"] and s["died_day"] == 3
    msg = words.death(dict(s, key_destroyed=True), "k")
    assert msg.count("@ana") == 1 and "@bo" in msg and "2 people kept me alive through 2 puzzles" in msg
    assert str(puzzles.make("k", 3)[1]) in msg and "can never be opened" in msg
    assert "never be opened" in words.death(s, "k")  # no keeper token: it doesn't claim the key is gone
    ob = words.obituary(s, "k")
    assert "@ana" in ob and "@bo" in ob and "never opened" in ob


def test_save_line_states_the_real_time_bought():
    s = save(fresh(grace=0), T0 + 3 * DAY - 120, "ana")  # saved with 2 min left
    line = words.saved(s)
    # next puzzle opens at the next midnight (120 s later) and runs 24 h: 24 h 02 m bought
    assert line.startswith("@ana is my first rescuer. I had **2 min** left. Now I'm **safe until " + words.utc(T0 + 4 * DAY) + "**, 24 h 02 m from now.")
    assert "Puzzle 2 opens in 2 min" in line
    s, _ = life.tick(s, T0 + 3 * DAY)
    s = save(s, T0 + 4 * DAY - 60, "bo")
    assert "@bo got here with **1 min** on the clock" in words.saved(s)


def test_puzzle_mood_line_counts_rescuers():
    s = save(fresh(), T0 + 5, "ana")
    s, _ = life.tick(s, T0 + DAY)
    assert words.mood(s) == "Day 2. Still alive. 1 person has kept me going so far."
    assert words.mood(fresh()).startswith("Day 1. I was born")


def test_alive_obituary_does_not_leak_todays_answer():
    s = fresh()
    a = puzzles.make("k", 1)[1]
    assert str(a) not in words.obituary(s, "k") and str(a) not in words.issue_body(s, puzzles.make("k", 1)[0])


def test_picture_paints_every_state(tmp_path):
    from paint.paint import paint
    letter = base64.b64encode(os.urandom(120)).decode()
    s = dict(fresh(), letter_b64=letter)
    states = [s, save(s, T0 + 3 * DAY - 200, "ana"),
              dict(s, died_day=1, died_at=T0 + 3 * DAY, now=T0 + 3 * DAY),
              dict(save(dict(s, day=100), T0 + 5), letter_open=True)]
    for st in states:
        for layout in ("wide", "phone"):
            im = paint(st, layout)
            assert im.size[0] in (1680, 820)


def test_trial_clock_is_marked():
    cfg = json.loads(open("life.json", encoding="utf-8").read())
    assert cfg["period"] in (7200, 86400)


def test_launch_week_puzzles_get_two_days_then_one():
    s = save(fresh(grace=7), T0 + 10)
    for d in range(2, 9):
        s, ev = life.tick(s, s["saves"][-1]["at"] // DAY * DAY + DAY)
        assert ev == ["opened"] and s["day"] == d
        assert s["deadline"] - s["opens"] == (2 * DAY if d <= 7 else DAY)
        s = save(s, s["opens"] + 5, f"u{d}")


def test_letter_check_says_yes_only_for_the_right_key_and_seed(tmp_path, monkeypatch):
    from heart import letter
    key = os.urandom(32)
    (tmp_path / "LETTER.enc").write_bytes(letter.seal("hi", key, "k"))
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setenv("LETTER_KEY", base64.b64encode(key).decode())
    monkeypatch.setenv("PUZZLE_SEED", "k")
    assert run.letter_opens()
    monkeypatch.setenv("PUZZLE_SEED", "other")  # other answers, other key
    assert not run.letter_opens()
    monkeypatch.setenv("PUZZLE_SEED", "k")
    monkeypatch.setenv("LETTER_KEY", base64.b64encode(os.urandom(32)).decode())
    assert not run.letter_opens()
    monkeypatch.delenv("LETTER_KEY")
    assert not run.letter_opens()


def test_robot_never_mentions_the_owner():
    s = save(fresh(), T0 + 5, "connabyss")
    s, _ = life.tick(s, T0 + DAY)
    s = save(s, T0 + DAY + 9, "bo")
    s, _ = life.tick(s, T0 + 2 * DAY)
    s, _ = life.tick(s, T0 + 3 * DAY - 600)
    s, _ = life.tick(s, T0 + 3 * DAY)
    for text in (words.saved(save(fresh(), T0 + 5, "connabyss")), words.death(s, "k"), words.obituary(s, "k"),
                 words.wall(s), words.cooldown(s, "connabyss")):
        assert "@connabyss" not in text and "connabyss" in text
    assert "@bo" in words.death(s, "k")


def test_ordinary_code_pull_requests_are_left_alone():
    s = dict(fresh(), issue=5)
    gh = FakeGH(pulls=[pr(9, "dev", T0 + 20)], files={9: [{"filename": "heart/life.py", "status": "modified"}]})
    s = run.judge(gh, s, "k", T0 + 100)
    assert s["saves"] == [] and not [c for c in gh.calls if c[0] in ("PATCH", "POST", "PUT")]


def test_pacemaker_waits_for_the_next_thing_due_and_stops_when_dead():
    from heart import pace
    s = fresh()
    assert pace.wait(s, T0) == 50 * 60                      # far deadline: check back in 50 min
    assert pace.wait(s, T0 + 3 * DAY - 100) == 130          # deadline soon: wake just after it
    assert pace.wait(s, T0 + 3 * DAY + 500) == 60           # overdue: beat right away
    s = save(s, T0 + DAY - 200)
    assert pace.wait(s, T0 + DAY - 150) == 180              # saved: wake when the next puzzle opens
    assert pace.wait(dict(s, died_day=1), T0) is None
    assert pace.wait(dict(s, letter_open=True), T0) is None


def test_dead_picture_only_claims_the_key_is_gone_when_it_is(monkeypatch):
    import paint.paint as pp
    said = []
    real = pp.wrap
    monkeypatch.setattr(pp, "wrap", lambda t, f, w: said.append(t) or real(t, f, w))
    letter = base64.b64encode(os.urandom(64)).decode()
    s = dict(fresh(), letter_b64=letter, died_day=1, died_at=T0 + 3 * DAY, now=T0 + 3 * DAY)
    pp.paint(s, "wide")
    assert "The letter will never be opened." in said and not any("destroyed" in t for t in said)
    said.clear()
    pp.paint(dict(s, key_destroyed=True), "wide")
    assert "The letter's key was destroyed." in said


def test_rules_are_said_in_plain_words():
    for d in range(1, 101):
        assert "polynomial, degree" not in puzzles.make("seed", d)[2]


# ---- the hidden number, the key, and every way it could corner us ----

# A made-up plan for the tests. The real one is sealed in FINAL.enc and never appears in the code.
import random as _random
TEST_PLAN = {"digits": "".join(str(_random.Random(7).randint(0, 9)) for _ in range(120)),
             "final": 4815162342, "final_why": "the test plan", "final_body": "## The last test question"}


@pytest.fixture
def planned():
    for seed in ("p1", "p2", "p3"):
        puzzles._plans[seed] = TEST_PLAN
    yield
    for seed in ("p1", "p2", "p3"):
        puzzles._plans.pop(seed)


@pytest.mark.parametrize("seed", ["p1", "p2", "p3"])
def test_every_answer_ends_in_its_hidden_digit_and_has_only_one_answer(planned, seed):
    for d in range(1, 100):
        t, a, _ = puzzles.make(seed, d)
        assert abs(a) % 10 == int(TEST_PLAN["digits"][d - 1]) == puzzles.hidden_digit(seed, d)
        assert puzzles.other_answers(t, a) == []


def test_puzzle_100_comes_from_the_plan_and_the_code_never_holds_it(planned):
    t, a, why = puzzles.make("p1", 100)
    assert t == [] and a == 4815162342 and why == "the test plan"
    assert puzzles.check("p1", 100, f"it's {a}") and not puzzles.check("p1", 100, "4")
    s = dict(fresh(), day=100, final=True)
    assert "Puzzle 100, the last one" in words.issue_title(s)
    body = words.final_body(s, "p1")
    import re
    assert "The last test question" in body and not re.search(r"(?<![\w/])#\d", body)  # no bare issue numbers
    # the hidden number is sealed, not written in the repo
    # the hidden number is sealed, and must never sit in the repo in plain digits. The check knows it only by a
    # hash of its last 8 digits, so this test gives nothing away either.
    import hashlib
    import re as _re
    files = [f for f in run.ROOT.rglob("*") if f.suffix in (".py", ".md", ".yml", ".json", ".txt")
             and ".git" not in f.parts and "bite_proof" not in f.parts]
    for f in files:
        for run_ in _re.findall(r"\d{8,}", f.read_text(encoding="utf-8", errors="ignore")):
            for i in range(len(run_) - 7):
                h = hashlib.sha256(run_[i:i + 8].encode()).hexdigest()
                assert h != "ce7321f19a53a6a70c046b98f6792085c7d897e79aee90f932169e2ee73f35c2", f"{f.name} holds the hidden number"


def test_the_plan_opens_only_with_its_seed(tmp_path, monkeypatch):
    monkeypatch.setattr(puzzles, "PLAN_FILE", tmp_path / "FINAL.enc")
    (tmp_path / "FINAL.enc").write_bytes(puzzles.seal_plan(TEST_PLAN, "s1"))
    monkeypatch.setattr(puzzles, "_plans", {})
    assert puzzles.plan("s1") == TEST_PLAN and puzzles.plan("s2") is None


def test_a_simpler_rule_that_disagrees_is_caught():
    assert puzzles.other_answers([1, 2, 4, 8], 15) == [16]      # doubling says 16
    assert puzzles.other_answers([0, 1, 1, 2, 3, 5], 9) == [8]   # Fibonacci says 8
    assert puzzles.other_answers([2, 4, 6, 8], 10) == []         # the real rule is the simple one


def test_letter_key_is_built_from_all_100_answers(planned):
    from heart import letter
    key = os.urandom(32)
    raw = letter.seal("dear reader", key, "k")
    assert letter.unseal(raw, key, "k") == "dear reader"
    assert letter.all_answers("p1")[-1] == TEST_PLAN["final"]
    assert len(letter.all_answers("k")) == 100
    with pytest.raises(Exception):
        letter.unseal(raw, key, "k2")


def test_death_destroys_every_secret_and_a_second_death_still_tells_the_truth(monkeypatch):
    s = dict(fresh(), issue=5, died_day=1, died_at=T0 + 3 * DAY)
    monkeypatch.setenv("KEEPER_TOKEN", "kt")
    monkeypatch.setenv("PUZZLE_SEED", "k")
    gh = FakeGH()
    assert run.die(gh, s)["key_destroyed"]
    assert {c[1] for c in gh.calls if c[0] == "DELETE"} == {"/actions/secrets/LETTER_KEY", "/actions/secrets/PUZZLE_SEED",
                                                            "/actions/secrets/GIFT_KEY"}

    class Gone(FakeGH):  # a run that crashed after deleting them dies again: already gone counts as destroyed
        def call(self, method, path, body=None, token=None):
            if method == "DELETE":
                raise RuntimeError(f"DELETE {path}: 404 b'Not Found'")
            return super().call(method, path, body, token)
    assert run.die(Gone(), s)["key_destroyed"]


def test_five_tries_per_account_per_puzzle(monkeypatch):
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    wrong = [comment(i, "guesser", str(a + i), T0 + i) for i in range(1, 7)]
    gh = FakeGH(comments=wrong + [comment(10, "guesser", str(a), T0 + 20)])
    s = run.judge(gh, s, "k", T0 + 100)
    assert s["saves"] == []
    notes = [c for c in gh.calls if c[0] == "POST" and c[1] == "/issues/5/comments"]
    assert len(notes) == 1 and "5 tries" in notes[0][2]["body"]
    s = run.judge(FakeGH(comments=[comment(11, "other", str(a), T0 + 30)]), s, "k", T0 + 100)
    assert s["saves"][0]["user"] == "other"  # everyone else still can


def test_an_edited_answer_is_judged_again():
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    c = comment(1, "typo", str(a + 1), T0 + 10)
    s = run.judge(FakeGH(comments=[c]), s, "k", T0 + 50)
    assert s["saves"] == []
    c = dict(c, body=str(a), updated_at=iso(T0 + 60))
    s = run.judge(FakeGH(comments=[c]), s, "k", T0 + 100)
    assert s["saves"][0]["user"] == "typo"


def test_a_robot_outage_before_the_deadline_gives_one_hour_once():
    s = fresh()
    s, _ = life.tick(s, T0 + 3 * DAY - 4 * 3600)       # last beat 4 h before the deadline, then silence
    s, ev = life.tick(s, T0 + 3 * DAY + 600)
    assert ev == ["extended"] and life.alive(s) and s["deadline"] == T0 + 3 * DAY + 600 + 3600
    assert "One more hour" in words.extended(s)
    s, ev = life.tick(s, s["deadline"] + 4 * 3600)    # a second outage on the same puzzle: no second hour
    assert ev == ["died"]


def test_a_running_robot_gives_no_extra_time():
    s = fresh()
    s, _ = life.tick(s, T0 + 3 * DAY - 50 * 60)       # the pacemaker's longest wait
    s, ev = life.tick(s, T0 + 3 * DAY + 30)
    assert ev == ["died"]


class Born(FakeGH):
    def __init__(self, puzzles_exist=False):
        super().__init__()
        self.exist = puzzles_exist

    def call(self, method, path, body=None, token=None):
        if method == "GET" and path.startswith("/issues?labels=puzzle"):
            return [{"number": 1}] if self.exist else []
        return super().call(method, path, body, token)


def test_a_new_life_needs_every_check(tmp_path, monkeypatch, planned):
    from heart import letter
    key = os.urandom(32)
    (tmp_path / "LETTER.enc").write_bytes(letter.seal("hi", key, "p1"))
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setenv("LETTER_KEY", base64.b64encode(key).decode())
    monkeypatch.setenv("PUZZLE_SEED", "p1")
    real = {"period": DAY, "launch": 3 * DAY}
    monkeypatch.delenv("KEEPER_TOKEN", raising=False)
    assert "KEEPER_TOKEN is missing" in run.ready_to_be_born(Born(), real, T0)
    assert run.ready_to_be_born(Born(), {"period": 7200, "launch": 7200}, T0) is None  # the private trial clock
    monkeypatch.setenv("KEEPER_TOKEN", "kt")
    monkeypatch.setattr(run, "token_expires", lambda t: T0 + 30 * DAY)
    assert "expires before" in run.ready_to_be_born(Born(), real, T0)
    monkeypatch.setattr(run, "token_expires", lambda t: T0 + 366 * DAY)
    assert run.ready_to_be_born(Born(), real, T0) is None
    assert "never born twice" in run.ready_to_be_born(Born(puzzles_exist=True), real, T0)
    monkeypatch.setitem(puzzles._plans, "p1", None)              # the plan doesn't open
    assert "FINAL.enc" in run.ready_to_be_born(Born(), real, T0)
    monkeypatch.setenv("PUZZLE_SEED", "wrong")
    assert "FINAL.enc" in run.ready_to_be_born(Born(), real, T0)
    assert "don't open LETTER.enc" in run.ready_to_be_born(Born(), {"period": 7200, "launch": 7200}, T0)


def test_deathwatch_opens_once_and_warns_once_under_three_hours():
    s = dict(fresh(), issue=5)
    gh = FakeGH()
    s = run.deathwatch(gh, s, T0 + 60)
    assert s["watch"] == 77 and [c[1] for c in gh.calls] == ["/issues"]
    s = run.deathwatch(gh, s, s["deadline"] - 4 * 3600)
    assert len(gh.calls) == 1                                    # more than 3 h left: quiet
    s = run.deathwatch(gh, s, s["deadline"] - 2 * 3600)
    s = run.deathwatch(gh, s, s["deadline"] - 3600)
    warns = [c for c in gh.calls if c[1] == "/issues/77/comments"]
    assert len(warns) == 1 and "2 h left" in warns[0][2]["body"] and "@" not in warns[0][2]["body"]
    s2 = run.deathwatch(FakeGH(), save(dict(fresh(), issue=5, watch=77), T0 + 9), T0 + 3 * DAY - 60)
    assert "warned" not in s2                                    # saved: no warning


def test_pacemaker_wakes_in_time_for_the_warning():
    from heart import pace
    s = fresh()
    assert pace.wait(s, T0) == pace.MAX_WAIT
    assert pace.wait(s, s["deadline"] - pace.WARN - 120) == 150
    assert pace.wait(dict(s, warned=1), s["deadline"] - 120) == 150


def test_the_real_clock_lets_three_regulars_keep_it_alive():
    cfg = json.loads((run.ROOT / "life.json").read_text(encoding="utf-8"))
    assert cfg["period"] == DAY and cfg["cooldown"] == 3 * DAY
    s = life.new(T0, DAY, 3 * DAY, cfg["cooldown"], 0)
    for d in range(1, 31):                                       # 30 days, the same 3 people taking turns
        s = save(s, s["opens"] + 60, ["ana", "bo", "cy"][d % 3])
        s, _ = life.tick(s, life.next_open(s["saves"][-1]["at"], DAY))
    assert life.alive(s) and s["day"] == 31


def test_the_wall_shows_every_answer_so_the_hidden_game_can_be_found():
    s = dict(fresh(), issue=5)
    a = puzzles.make("k", 1)[1]
    s = run.judge(FakeGH(comments=[comment(1, "ana", str(a), T0 + 10)]), s, "k", T0 + 100)
    assert s["saves"][0]["answer"] == a and f"| {a} |" in words.wall(s)


# ---- day 100: the letter, the survivors, the gift ----

def lived(tmp_path, monkeypatch, gift=None):
    from heart import letter
    key = os.urandom(32)
    (tmp_path / "LETTER.enc").write_bytes(letter.seal("my letter", key, "k"))
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setenv("LETTER_KEY", base64.b64encode(key).decode())
    monkeypatch.setenv("PUZZLE_SEED", "k")
    monkeypatch.delenv("GIFT_KEY", raising=False)
    if gift:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        gk, n = AESGCM.generate_key(256), os.urandom(12)
        (tmp_path / "GIFT.enc").write_bytes(n + AESGCM(gk).encrypt(n, gift.encode(), None))
        monkeypatch.setenv("GIFT_KEY", base64.b64encode(gk).decode())
    s = dict(fresh(), issue=5, day=100, letter_open=True)
    s["saves"] = [{"day": 1, "user": "ana", "left": 60, "at": T0, "answer": 15},
                  {"day": 2, "user": "connabyss", "left": 7200, "at": T0 + DAY, "answer": -22},
                  {"day": 3, "user": "ana", "left": 99, "at": T0 + 2 * DAY, "answer": 36}]
    return s


def posted(gh, path):
    return [c[2]["body"] for c in gh.calls if c[0] == "POST" and c[1] == path]


def test_survivors_file_comes_straight_from_the_saves(tmp_path, monkeypatch):
    s = lived(tmp_path, monkeypatch, gift="Hunt A000001.")
    gh = FakeGH()
    s = run.open_letter(gh, s)
    put = [c for c in gh.calls if c[0] == "PUT" and c[1] == "/contents/SURVIVORS.md"]
    text = base64.b64decode(put[0][2]["content"]).decode()
    assert text == words.survivors(s)
    assert "2 people kept it alive: @ana, connabyss." in text  # each name once, the owner never pinged
    assert "| 1 | @ana | 1 min | 15 |" in text and "| 3 | @ana | 1 min | 36 |" in text and text.count("\n| ") == 3 + 1  # header + one row per save
    bodies = posted(gh, "/issues/5/comments")
    assert "my letter" in bodies[0] and "Hunt A000001." in bodies[1] and s["gift"] == "given"


def test_a_late_gift_is_admitted_then_posted_once_when_sealed(tmp_path, monkeypatch):
    s = lived(tmp_path, monkeypatch)
    gh = FakeGH()
    s = run.open_letter(gh, s)
    assert s["gift"] == "late" and "isn't sealed yet" in posted(gh, "/issues/5/comments")[-1]
    s = run.give_gift(gh, s)                               # still missing: no second apology
    assert len(posted(gh, "/issues/5/comments")) == 2
    lived(tmp_path, monkeypatch, gift="Late but real.")
    s = run.give_gift(gh, s)
    s = run.give_gift(gh, s)
    gifts = [b for b in posted(gh, "/issues/5/comments") if "Late but real." in b]
    assert len(gifts) == 1 and s["gift"] == "given"


def test_the_gift_reminder_is_the_one_time_the_owner_is_pinged(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "ROOT", tmp_path)
    gh = FakeGH()
    s = run.gift_reminder(gh, dict(fresh(), day=84))
    assert not gh.calls                                    # too early
    s = run.gift_reminder(gh, dict(s, day=85))
    s = run.gift_reminder(gh, dict(s, day=90))
    made = [c for c in gh.calls if c[1] == "/issues"]
    assert len(made) == 1 and made[0][2]["assignees"] == [words.OWNER]
    assert made[0][2]["body"].count(f"@{words.OWNER}") == 1
    s = run.gift_reminder(gh, dict(s, day=95))
    s = run.gift_reminder(gh, dict(s, day=96))
    assert len(posted(gh, "/issues/77/comments")) == 1       # one nudge, once
    (tmp_path / "GIFT.enc").write_bytes(b"sealed")
    s = run.gift_reminder(gh, dict(s, day=97))
    s = run.gift_reminder(gh, dict(s, day=98))
    closes = [c for c in gh.calls if c[0] == "PATCH" and c[1] == "/issues/77"]
    assert len(closes) == 1                                # closes itself once it's sealed
    gh2 = FakeGH()
    run.gift_reminder(gh2, dict(fresh(), day=90, died_day=90))
    assert not gh2.calls                                   # a dead repo asks for nothing


def test_nothing_claims_the_letter_is_unknown_to_its_writer():
    """The owner wrote the letter, so nothing may say nobody knows it or nobody will ever read it. What is true:
    once the key is destroyed, the sealed letter can never be opened, by anyone."""
    import re
    banned = re.compile(r"nobody (will ever read|knows what|has read)|me included|never (be )?read\b|"
                        r"unreadable|no one knows", re.I)
    files = list((run.ROOT / "heart").glob("*.py")) + list((run.ROOT / "paint").glob("*.py")) + \
        [run.ROOT / "README.md", run.ROOT / "saves" / "README.md"]
    for f in files:
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            assert not banned.search(line), f"{f.name}:{i}: {line.strip()}"
    s = dict(fresh(), died_day=1, died_at=T0, key_destroyed=True)
    for text in (words.death(s, "k"), words.obituary(s, "k")):
        assert not banned.search(text)
    assert "can never be opened" in words.death(s, "k")


# ---- before birth, and the workflows' safety ----

def test_before_its_start_time_it_only_paints_the_waiting_picture(tmp_path, monkeypatch):
    from heart import pace
    cfg = dict(json.loads((run.ROOT / "life.json").read_text(encoding="utf-8")), start=1797300000)
    out = tmp_path / "heart"
    run.write_unborn(out, cfg)
    assert (out / "heart.png").exists() and (out / "heart-phone.png").exists() and not (out / "state.json").exists()
    assert pace.until_birth(cfg, cfg["start"] - 10 * 3600) == pace.MAX_WAIT
    assert pace.until_birth(cfg, cfg["start"] - 100) == 130


def test_workflows_never_run_or_echo_untrusted_input():
    import re
    for wf in (run.ROOT / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text(encoding="utf-8")
        for use in re.findall(r"uses:\s*(\S+)", text):
            assert re.search(r"@[0-9a-f]{40}$", use), f"{wf.name}: {use} is not pinned to a commit"
        # only trusted values inside ${{ }}: secrets, the repo name, step outputs (never comment or PR text)
        for expr in re.findall(r"\$\{\{\s*([^}]*)\}\}", text):
            assert re.match(r"(secrets\.\w+|github\.repository|steps\.pace\.outputs\.seconds)\s*$", expr), \
                f"{wf.name}: ${{{{ {expr} }}}}"
        assert "github.event.pull_request.head" not in text and "refs/pull" not in text
    heart = (run.ROOT / ".github" / "workflows" / "heart.yml").read_text(encoding="utf-8")
    assert "ref: main" in heart  # pull request code is never checked out
