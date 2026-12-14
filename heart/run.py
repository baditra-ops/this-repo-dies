"""The robot. Every run does the same thing, whatever woke it (the 15-minute timer, a comment, a pull request):

1. read the state from the `heart` branch folder (or start a new life on the first run)
2. judge every answer that came in since the last run, oldest first, by the time it was posted
3. move the clock: open the next puzzle, or die, or open the letter
4. write the state, the pictures, the Wall and the obituary back for the workflow to push

Because each run reads everything that is new, a run GitHub skips or merges into another loses nothing.

    python -m heart.run HEART_DIR        (env: GITHUB_REPOSITORY, GITHUB_TOKEN, PUZZLE_SEED;
                                          optional KEEPER_TOKEN, LETTER_KEY)
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from heart import letter, life, puzzles, words

ROOT = Path(__file__).resolve().parent.parent
BOTS = {"github-actions[bot]"}


class GitHub:
    def __init__(self, repo, token):
        self.repo, self.token = repo, token

    def call(self, method, path, body=None, token=None):
        url = path if path.startswith("https://") else f"https://api.github.com/repos/{self.repo}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {token or self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "this-repo-dies"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code == 404 and method == "GET":
                return None
            raise RuntimeError(f"{method} {path}: {e.code} {e.read()[:300]!r}") from e

    def pages(self, path):
        out, page = [], 1
        while True:
            sep = "&" if "?" in path else "?"
            got = self.call("GET", f"{path}{sep}per_page=100&page={page}") or []
            out += got
            if len(got) < 100:
                return out
            page += 1


def ts(iso):
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def answers(gh, state):
    """Everything new on today's puzzle: comments on its issue and pull requests that add saves/day-N.txt.
    Returns (time, user, text, kind, ref) sorted by time. An edited comment counts from when it was edited."""
    out = []
    issue = state.get("issue")
    if issue:
        for c in gh.pages(f"/issues/{issue}/comments"):
            # a comment is judged again when it is edited (same id, new time), so a fixed typo still counts
            if state.get("seen", {}).get(str(c["id"])) == c["updated_at"]:
                continue
            if c["user"]["login"] in BOTS or c["user"]["type"] == "Bot":
                continue
            out.append((ts(c["updated_at"]), c["user"]["login"], c["body"] or "", "comment", c))
    want = f"saves/day-{state['day']}.txt"
    for p in gh.pages("/pulls?state=open&base=main"):
        if p["number"] in state.get("seen_prs", []):
            continue
        files = gh.pages(f"/pulls/{p['number']}/files")
        if not any(f["filename"].startswith("saves/day-") for f in files):
            continue  # not a save: an ordinary code change, left for people to review
        if len(files) != 1 or files[0]["filename"] != want or files[0]["status"] != "added":
            out.append((ts(p["created_at"]), p["user"]["login"], "", "pr-bad", p))
            continue
        head = p["head"]
        got = gh.call("GET", f"https://api.github.com/repos/{head['repo']['full_name']}/contents/{want}?ref={head['sha']}")
        text = base64.b64decode(got["content"]).decode("utf-8", "replace") if got else ""
        # a push to the PR after it opened counts from the push, so nobody can open early and fill in later
        out.append((max(ts(p["created_at"]), ts(p["updated_at"])), p["user"]["login"], text, "pr", p))
    return sorted(out, key=lambda a: a[0])


def judge(gh, state, seed, now):
    for t, user, text, kind, ref in answers(gh, state):
        if kind == "pr-bad":
            gh.call("POST", f"/issues/{ref['number']}/comments", {"body": words.pr_bad(state)})
            gh.call("PATCH", f"/pulls/{ref['number']}", {"state": "closed"})
            state.setdefault("seen_prs", []).append(ref["number"])
            continue
        if kind == "comment":
            state.setdefault("seen", {})[str(ref["id"])] = ref["updated_at"]
        else:
            state.setdefault("seen_prs", []).append(ref["number"])
        tries = state.setdefault("tries", {})
        who = f"{state['day']}:{user.lower()}"
        if tries.get(who, 0) >= life.MAX_TRIES and not state["solved"]:
            # out of tries: this answer isn't even checked, so nobody can post every number until one works
            if tries[who] == life.MAX_TRIES:
                where = state["issue"] if kind == "comment" else ref["number"]
                gh.call("POST", f"/issues/{where}/comments", {"body": words.out_of_tries(state, user)})
                tries[who] += 1
            if kind == "pr":
                gh.call("PATCH", f"/pulls/{ref['number']}", {"state": "closed"})
            continue
        correct = puzzles.check(seed, state["day"], text)
        before = state
        state, verdict = life.answer(state, min(t, now), user, correct)
        if verdict == "wrong":
            state["tries"][who] = state["tries"].get(who, 0) + 1
        if verdict == "saved":
            # the answer goes on the Wall, where anyone can read every answer so far
            state["saves"][-1]["answer"] = puzzles.make(seed, state["day"])[1]
            if kind == "pr":
                gh.call("PUT", f"/pulls/{ref['number']}/merge",
                        {"sha": ref["head"]["sha"], "merge_method": "squash",
                         "commit_title": f"Day {state['day']}: saved by {words.at(user)}"})
            gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.saved(state)})
            gh.call("PATCH", f"/issues/{state['issue']}", {"state": "closed", "state_reason": "completed"})
        elif verdict == "cooldown":
            where = state["issue"] if kind == "comment" else ref["number"]
            gh.call("POST", f"/issues/{where}/comments", {"body": words.cooldown(before, user)})
            if kind == "pr":
                gh.call("PATCH", f"/pulls/{ref['number']}", {"state": "closed"})
        elif verdict == "wrong" and kind == "comment":
            gh.call("POST", f"/issues/comments/{ref['id']}/reactions", {"content": "confused"})
        elif kind == "pr":  # wrong, late or already saved: the PR can't count
            gh.call("POST", f"/issues/{ref['number']}/comments", {"body": words.pr_no(state, verdict)})
            gh.call("PATCH", f"/pulls/{ref['number']}", {"state": "closed"})
    return state


def open_puzzle(gh, state, seed):
    terms, _, _ = puzzles.make(seed, state["day"])
    state["final"] = state["day"] == puzzles.LAST_DAY and puzzles.plan(seed) is not None
    body = words.final_body(state, seed) if state["final"] else words.issue_body(state, terms)
    issue = gh.call("POST", "/issues", {"title": words.issue_title(state), "body": body,
                                        "labels": ["puzzle"]})
    state["issue"] = issue["number"]
    state["seen"], state["tries"] = {}, {}
    return state


def destroy_secrets(gh):
    """Deletes the letter's random key and the puzzle seed. With either gone, the letter's key can never be built
    again. Needs KEEPER_TOKEN (GitHub's own robot token can't touch secrets). A secret that is already gone
    counts as destroyed, so a run that dies twice (after a crash) still tells the truth."""
    keeper = os.environ.get("KEEPER_TOKEN")
    if not keeper:
        return False
    for name in ("LETTER_KEY", "PUZZLE_SEED", "GIFT_KEY"):
        try:
            gh.call("DELETE", f"/actions/secrets/{name}", token=keeper)
        except RuntimeError as e:
            if ": 404 " not in str(e):
                raise
    return True


def die(gh, state):
    state["key_destroyed"] = destroy_secrets(gh)
    if state.get("issue"):
        gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.death(state, os.environ["PUZZLE_SEED"])})
        gh.call("PATCH", f"/issues/{state['issue']}", {"state": "closed", "state_reason": "not_planned"})
        gh.call("PUT", f"/issues/{state['issue']}/lock", {"lock_reason": "resolved"})
    if state.get("watch"):
        gh.call("POST", f"/issues/{state['watch']}/comments", {"body": words.watch_death(state)})
        gh.call("PATCH", f"/issues/{state['watch']}", {"state": "closed", "state_reason": "not_planned"})
        gh.call("PUT", f"/issues/{state['watch']}/lock", {"lock_reason": "resolved"})
    # the robot turns itself off; the last picture and the obituary are written by this same run
    gh.call("PUT", "/actions/workflows/heart.yml/disable")
    return state


def open_letter(gh, state):
    raw = (ROOT / "LETTER.enc").read_bytes()
    text = letter.unseal(raw, base64.b64decode(os.environ["LETTER_KEY"]), os.environ["PUZZLE_SEED"])
    state["letter_text"] = text
    gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.letter(state, text)})
    # every rescuer, from the real saves, committed to main: history keeps it even if the repo is wiped later
    gh.call("PUT", "/contents/SURVIVORS.md", {
        "message": "The survivors: everyone who kept this repo alive for 100 puzzles",
        "content": base64.b64encode(words.survivors(state).encode("utf-8")).decode()})
    state = give_gift(gh, state)
    if state.get("watch"):
        gh.call("POST", f"/issues/{state['watch']}/comments", {"body": words.watch_letter(state)})
        gh.call("PATCH", f"/issues/{state['watch']}", {"state": "closed", "state_reason": "completed"})
    return state


def gift_text():
    """The survivors' gift, sealed near the end (heart/seal.py --gift) so it is still true on day 100.
    None if it isn't sealed yet or its key is missing."""
    path, key = ROOT / "GIFT.enc", os.environ.get("GIFT_KEY")
    if not path.exists() or not key:
        return None
    raw = path.read_bytes()
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(base64.b64decode(key)).decrypt(raw[:12], raw[12:], None).decode("utf-8")


def give_gift(gh, state):
    """Posts the gift with the letter. If it's late, says so plainly, and posts it on the first run after it is
    sealed (so a late gift still arrives, and never twice)."""
    if state.get("gift") in ("given",):
        return state
    text = gift_text()
    if text is None:
        if state.get("gift") != "late":
            gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.gift_late()})
            state["gift"] = "late"
        return state
    gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.gift(text)})
    state["gift"] = "given"
    return state


def gift_reminder(gh, state):
    """Day 85 (and once more on day 95 if it's still missing): the one time the robot asks the owner for
    something, so it's the one place it @mentions him. Closed once the gift is sealed."""
    if not life.alive(state) or state["letter_open"]:
        return state
    sealed = (ROOT / "GIFT.enc").exists()
    rem = state.get("gift_issue")
    if sealed:
        if rem and not state.get("gift_issue_closed"):
            gh.call("PATCH", f"/issues/{rem}", {"state": "closed", "state_reason": "completed"})
            state["gift_issue_closed"] = True
        return state
    if state["day"] >= GIFT_ASK and not rem:
        issue = gh.call("POST", "/issues", {"title": words.GIFT_TITLE, "body": words.gift_ask(state),
                                            "assignees": [words.OWNER]})
        state["gift_issue"] = issue["number"]
    elif state["day"] >= GIFT_NUDGE and rem and not state.get("gift_nudged"):
        gh.call("POST", f"/issues/{rem}/comments", {"body": words.gift_nudge(state)})
        state["gift_nudged"] = True
    return state


GIFT_ASK, GIFT_NUDGE = 85, 95


def deathwatch(gh, state, now):
    """The opt-in warning. One issue for the whole life; subscribers get one notice per puzzle, when it has less
    than WARN left and nobody has saved it. Nobody is @mentioned: only people who chose to watch hear about it."""
    if not life.alive(state) or state["letter_open"]:
        return state
    if not state.get("watch"):
        issue = gh.call("POST", "/issues", {"title": words.WATCH_TITLE, "body": words.watch_body(state),
                                            "labels": ["deathwatch"]})
        state["watch"] = issue["number"]
    if not state["solved"] and state["deadline"] - now <= WARN and state.get("warned") != state["day"]:
        gh.call("POST", f"/issues/{state['watch']}/comments", {"body": words.warn(state, now)})
        state["warned"] = state["day"]
    return state


WARN = 3 * 3600


def write(state, out, seed):
    from paint.paint import paint
    out.mkdir(parents=True, exist_ok=True)
    (out / "state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    view = dict(state, letter_b64=base64.b64encode((ROOT / "LETTER.enc").read_bytes()).decode())
    paint(view, "wide").save(out / "heart.png", optimize=True)
    paint(view, "phone").save(out / "heart-phone.png", optimize=True)
    (out / "WALL.md").write_text(words.wall(state), encoding="utf-8")
    (out / "OBITUARY.md").write_text(words.obituary(state, seed), encoding="utf-8")


def write_unborn(out, cfg):
    from paint.paint import paint
    out.mkdir(parents=True, exist_ok=True)
    view = dict(life.new(cfg["start"], cfg["period"], cfg["launch"], cfg["cooldown"], cfg.get("grace", 7)),
                unborn=True, now=int(time.time()), letter_b64=base64.b64encode((ROOT / "LETTER.enc").read_bytes()).decode())
    paint(view, "wide").save(out / "heart.png")
    paint(view, "phone").save(out / "heart-phone.png")


def letter_opens():
    """True if the secrets unlock LETTER.enc. Says only yes or no, never a word of the letter. This also proves
    puzzle 100 can be reached: the key is built from all 100 answers, so every puzzle had to be made."""
    try:
        letter.unseal((ROOT / "LETTER.enc").read_bytes(), base64.b64decode(os.environ.get("LETTER_KEY", "")),
                      os.environ.get("PUZZLE_SEED", ""))
        return True
    except Exception:
        return False


def token_expires(token):
    """When a token stops working (unix time), None if it never does. GitHub sends this header on every call."""
    req = urllib.request.Request("https://api.github.com/user", headers={
        "Authorization": f"Bearer {token}", "User-Agent": "this-repo-dies"})
    with urllib.request.urlopen(req, timeout=30) as r:
        got = r.headers.get("github-authentication-token-expiration")
    if not got:
        return None
    return int(datetime.strptime(got.replace(" UTC", "").strip(), "%Y-%m-%d %H:%M:%S")
               .replace(tzinfo=timezone.utc).timestamp())


def ready_to_be_born(gh, cfg, now):
    """Every check a new life must pass. Returns the reason it can't start, or None."""
    if cfg["period"] >= 86400 and puzzles.plan(os.environ["PUZZLE_SEED"]) is None:
        return "PUZZLE_SEED doesn't open FINAL.enc (the sealed plan): seal again before the first heartbeat."
    if not letter_opens():
        return "LETTER_KEY and PUZZLE_SEED don't open LETTER.enc: seal the letter again before the first heartbeat."
    # the state is gone but puzzles exist: that's a lost heart, not a new life. It never comes back by accident.
    if gh.call("GET", "/issues?labels=puzzle&state=all&per_page=1"):
        return "Puzzle issues already exist, so this repo has lived before. It is never born twice."
    if cfg["period"] >= 86400:
        keeper = os.environ.get("KEEPER_TOKEN")
        if not keeper:
            # a real life must be able to destroy its key, or its death would be a lie
            return "KEEPER_TOKEN is missing: without it, death can't destroy the letter's key."
        ends = token_expires(keeper)
        longest = cfg["launch"] + (puzzles.LAST_DAY + 10) * 2 * cfg["period"]
        if ends is not None and ends < now + longest:
            return "KEEPER_TOKEN expires before this life could end. Make one that lasts a year."
    return None


def main():
    out = Path(sys.argv[1])
    cfg = json.loads((ROOT / "life.json").read_text(encoding="utf-8"))
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    seed = os.environ["PUZZLE_SEED"]
    now = int(time.time())
    path = out / "state.json"
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
    elif now < cfg.get("start", 0):
        # not born yet: paint the waiting picture only (no state, so the real first heartbeat is still a birth)
        write_unborn(out, cfg)
        print(json.dumps({"unborn": True, "opens": cfg["start"]}))
        return
    else:
        why = ready_to_be_born(gh, cfg, now)
        if why:
            sys.exit(why)
        state = life.new(now, cfg["period"], cfg["launch"], cfg["cooldown"], cfg.get("grace", 7))
        state = open_puzzle(gh, state, seed)
    if life.alive(state) and not state["letter_open"]:
        state = judge(gh, state, seed, now)
    elif state["letter_open"] and state.get("gift") == "late":
        state = give_gift(gh, state)
    state, events = life.tick(state, now)
    for ev in events:
        if ev == "opened":
            state = open_puzzle(gh, state, seed)
        elif ev == "died":
            state = die(gh, state)
        elif ev == "letter":
            state = open_letter(gh, state)
        elif ev == "extended":
            gh.call("POST", f"/issues/{state['issue']}/comments", {"body": words.extended(state)})
    state = deathwatch(gh, state, now)
    state = gift_reminder(gh, state)
    write(state, out, seed)
    print(json.dumps({"day": state["day"], "events": events, "alive": life.alive(state)}))


if __name__ == "__main__":
    main()
