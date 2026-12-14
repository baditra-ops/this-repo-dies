"""Seal the letter, once, on the owner's computer. Nobody sees the key, including whoever runs this.

    python -m heart.seal LETTER_FILE PLAN_FILE
    python -m heart.seal --gift GIFT_FILE      (near the end: the survivors' gift, its own key GIFT_KEY)

PLAN_FILE is the hidden game, as JSON: {"digits": the digit each answer must end in, puzzle 1 first (at least 99),
"final": puzzle 100's answer, "final_why": one line saying what it was, "final_body": puzzle 100's question in
Markdown}. It is sealed into FINAL.enc with the puzzle seed, so the code never gives the game away.

- makes a fresh random key and a fresh random puzzle seed
- works out the answers to all 100 puzzles from the seed and builds the letter's key from the random key plus
  those answers (heart/letter.py), then encrypts LETTER_FILE into LETTER.enc (AES-GCM)
- hands the key and the seed straight to `gh secret set` (stdin), so they never hit the screen or a file
- refuses to run twice, so the letter can't be swapped once sealed

Then commit LETTER.enc and delete your plain copy of the letter (or keep it: it's your letter).
Needs the GitHub CLI (gh) signed in as the repo owner, and `pip install cryptography`.
"""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from heart import letter, puzzles

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("REPO", "connabyss/this-repo-dies")


def secret(name, value):
    subprocess.run(["gh", "secret", "set", name, "-R", REPO], input=value.encode(), check=True,
                   stdout=subprocess.DEVNULL)


def seal_gift(path):
    """The survivors' gift, sealed near the end with its own key (GIFT_KEY). Death deletes that key too."""
    out = ROOT / "GIFT.enc"
    if out.exists() and "--again" not in sys.argv:
        sys.exit("GIFT.enc already exists: the gift is sealed.")
    text = Path(path).read_text(encoding="utf-8")
    key, nonce = AESGCM.generate_key(256), os.urandom(12)
    out.write_bytes(nonce + AESGCM(key).encrypt(nonce, text.encode("utf-8"), None))
    import base64
    secret("GIFT_KEY", base64.b64encode(key).decode())
    del key
    print(f"Sealed: GIFT.enc written ({out.stat().st_size} bytes). GIFT_KEY set on {REPO}. Commit GIFT.enc.")


def main():
    if "--gift" in sys.argv:
        return seal_gift(sys.argv[sys.argv.index("--gift") + 1])
    out = ROOT / "LETTER.enc"
    if out.exists() and "--again" not in sys.argv:
        sys.exit("LETTER.enc already exists: the letter is sealed. (--again only for the private trial.)")
    text = Path(sys.argv[1]).read_text(encoding="utf-8")
    plan = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    assert len(plan["digits"]) >= puzzles.LAST_DAY - 1 and plan["digits"].isdigit() and plan["final_body"]
    key, seed = AESGCM.generate_key(256), secrets.token_hex(24)
    (ROOT / "FINAL.enc").write_bytes(puzzles.seal_plan(plan, seed))
    puzzles._plans.pop(seed, None)
    assert puzzles.plan(seed) == plan  # the plan opens again with the seed
    raw = letter.seal(text, key, seed)
    assert letter.unseal(raw, key, seed) == text  # it opens again before anything is saved
    out.write_bytes(raw)
    import base64
    secret("LETTER_KEY", base64.b64encode(key).decode())
    secret("PUZZLE_SEED", seed)
    del key, seed
    print(f"Sealed: {out.name} and FINAL.enc written ({out.stat().st_size} bytes). LETTER_KEY and PUZZLE_SEED set on {REPO}.")


if __name__ == "__main__":
    main()
