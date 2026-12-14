"""Today's puzzle: a short list of whole numbers made by a hidden rule. Give the next one.

Every puzzle comes from the secret seed and the day number, so the answer is never written down in the repo:
the robot works it out again when someone answers. The rules get harder on a fixed curve. Early days are one
rule with a twist (never plain adding); later days mix two rules, hide a number, or use remainders. Nobody can make it easier later, so the
repo's death is certain and only the date is open.

There is a second game hidden in the answers. Its plan is sealed in FINAL.enc (see plan() below), so the code
doesn't give it away.

    python -m heart.puzzles 41          prints puzzle 41 with a throwaway seed (to look at the curve)
"""
import hashlib
import json
import random
import re
import sys
from pathlib import Path


def _rng(seed, day):
    return random.Random(hashlib.sha256(f"{seed}:{day}".encode()).digest())


def level(day):
    """1 on day 1, one step up about every 9 days, top level 12 by day 100."""
    return min(12, 1 + (day - 1) // 9)


def _plus(c):
    return f"add {c}" if c >= 0 else f"subtract {-c}"


def _poly(r, lv):
    deg = 2 + min(2, lv // 4)   # never plain "add 7": the gaps themselves always change
    cs = [r.randint(-9, 9) or 1 for _ in range(deg + 1)]
    words = {1: f"{_plus(cs[1])} each time", 2: "the gaps between terms grow by the same amount each time"}
    why = words.get(deg, f"a polynomial of degree {deg}: take the gaps between terms {deg} times and they stop changing")
    return (lambda n: sum(c * n ** i for i, c in enumerate(cs))), why


def _plus_times(b):
    return f"plus {b} times" if b >= 0 else f"minus {-b} times"


def _recur(r, lv):
    a, b = r.randint(1, 3 + lv // 3), r.randint(-3, 3 + lv // 4) or 1
    x0, x1 = r.randint(0, 9), r.randint(1, 9)

    def f(n):
        p, q = x0, x1
        for _ in range(n):
            p, q = q, a * q + b * p
        return p
    if a == 1 and b == 1:
        return f, "each number is the two before it added together"
    return f, f"each term is {a} times the one before, {_plus_times(b)} the one before that"


def _affine(r, lv):
    k, c, x0 = r.randint(2, 3 + lv // 4), r.randint(-7, 9), r.randint(1, 9)

    def f(n):
        x = x0
        for _ in range(n):
            x = k * x + c
        return x
    return f, f"multiply by {k}, then {_plus(c)}"


def _digits(r, lv):
    base = 10  # other bases made puzzles nobody could fairly spot
    k = r.randint(2, 5 + lv)

    def ds(m):
        s = 0
        while m:
            s, m = s + m % base, m // base
        return s
    return (lambda n: ds(k ** (n + 1))), f"digit sum of powers of {k}, base {base}"


def _mod(r, lv):
    k, m = r.randint(2, 9 + lv), r.choice([7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 97, 101])
    return (lambda n: pow(k, n + 1, m)), f"powers of {k}, remainder after dividing by {m}"


def _primes(r, lv):
    k = r.randint(1, 3 + lv // 2)
    ps, c = [], 2
    while len(ps) < 60:
        if all(c % p for p in ps if p * p <= c):
            ps.append(c)
        c += 1
    return (lambda n: ps[n] + k * n), f"primes plus {k} times n"


def _alt(r, lv):
    a, b, x0 = r.randint(2, 9), r.randint(2, 3), r.randint(1, 9)

    def f(n):
        x = x0
        for i in range(n):
            x = x + a if i % 2 == 0 else x * b
        return x
    return f, f"add {a} and multiply by {b}, taking turns"


def _fib(r, lv):
    x0, x1 = r.randint(1, 9), r.randint(2, 12)

    def f(n):
        p, q = x0, x1
        for _ in range(n):
            p, q = q, p + q
        return p
    return f, "each number is the two before it added together"


def _dsum(m):
    return sum(int(c) for c in str(abs(m)))


def _digitwalk(r, lv):
    x0 = r.randint(10, 99)

    def f(n):
        x = x0
        for _ in range(n):
            x = x + _dsum(x)
        return x
    return f, "add the sum of its own digits"


def _reverse(r, lv):
    x0 = r.randint(10, 89)

    def f(n):
        x = x0
        for _ in range(n):
            x = x + int(str(x)[::-1])
        return x
    return f, "add the number written backwards"


def _timesn(r, lv):
    x0, c = r.randint(1, 5), r.randint(-3, 3)

    def f(n):
        x = x0
        for i in range(1, n + 1):
            x = x * i + c
        return x
    return f, f"multiply by 1, then 2, then 3, and so on" + (f", and {_plus(c)} each time" if c else "")


FIRST = [_poly, _affine, _alt, _fib, _digitwalk]   # days 1 to 9: one rule, but always a small "aha"
EASY = FIRST + [_recur, _reverse, _timesn]
SUMMABLE = [_poly, _affine, _recur, _fib]
MIDDLE = [_poly, _recur, _reverse, _timesn, _digitwalk]   # from day 19 the gentlest rules drop out
HARD = [_digits, _mod, _primes]


LAST_DAY = 100   # puzzle 100 is the last one, and it is different


# The sealed plan (FINAL.enc): the hidden digit each answer ends in, and puzzle 100's question and answer. It is
# locked with the puzzle seed, so nobody can read it from the code, including whoever reads this file. It was
# sealed once, by heart/seal.py, on the owner's computer, and it dies with the seed.
PLAN_FILE = Path(__file__).resolve().parent.parent / "FINAL.enc"
_plans = {}


def plan_key(seed):
    return hashlib.sha256(b"this-repo-dies plan|" + seed.encode()).digest()


def plan(seed):
    """The sealed plan for this seed, or None when there isn't one (a bare test seed or the trial)."""
    if seed not in _plans:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            raw = PLAN_FILE.read_bytes()
            _plans[seed] = json.loads(AESGCM(plan_key(seed)).decrypt(raw[:12], raw[12:], None))
        except Exception:
            _plans[seed] = None
    return _plans[seed]


def seal_plan(p, seed):
    import os
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return nonce + AESGCM(plan_key(seed)).encrypt(nonce, json.dumps(p).encode(), None)


def hidden_digit(seed, day):
    p = plan(seed)
    return int(p["digits"][day - 1]) if p else None


def make(seed, day):
    """(terms shown, answer, rule in words). The rule in words is only revealed after the day is over.

    Every answer ends in the sealed plan's hidden digit for its day, and a puzzle is thrown away when a simpler rule than the
    real one fits the numbers shown but gives a different next number, so there is only ever one right answer."""
    p = plan(seed)
    if day == LAST_DAY and p:
        return [], int(p["final"]), p["final_why"]
    want = hidden_digit(seed, day)
    r = _rng(seed, day)
    for _ in range(3000):
        terms, answer, why = _one(r, day)
        known = [t for t in terms if t is not None]
        if len(known) < 5:
            continue
        steps = {b - a for a, b in zip(known, known[1:])}
        if (len(set(known)) == len(known) and abs(answer) < 10 ** 15  # no stuck or giant sequences
                and len(steps) > 1                                     # never plain "add 7 each time"
                and (want is None or abs(answer) % 10 == want) and not other_answers(terms, answer)):
            return terms, answer, why
    raise RuntimeError(f"no fair puzzle for day {day}")


def other_answers(terms, answer):
    """Next numbers that a simpler rule would give, when that rule fits every number shown (with at least one
    number to spare as a check) and disagrees with the real answer. Empty means the puzzle has one answer.

    Simple rules tried: a polynomial (gaps of gaps ... become constant), "multiply by k, then add c", and
    "a times the one before plus b times the one before that" (whole numbers only)."""
    if None in terms:
        return []
    t, n, out = list(terms), len(terms), set()
    # polynomial: the difference table reaches a constant row of length 2 or more
    rows = [t]
    while len(rows[-1]) >= 2:
        row = rows[-1]
        if len(set(row)) == 1:
            nxt = row[-1]
            for r in reversed(rows[:-1]):
                nxt = r[-1] + nxt
            out.add(nxt)
            break
        rows.append([b - a for a, b in zip(row, row[1:])])
    # multiply by k, then add c (needs 4 numbers: 3 to find k and c, 1 to check)
    if n >= 4 and t[1] != t[0] and (t[2] - t[1]) % (t[1] - t[0]) == 0:
        k = (t[2] - t[1]) // (t[1] - t[0])
        c = t[1] - k * t[0]
        if all(t[i + 1] == k * t[i] + c for i in range(n - 1)):
            out.add(k * t[-1] + c)
    # a times the one before plus b times the one before that (needs 5 numbers: 4 to find a and b, 1 to check)
    if n >= 5:
        det = t[1] * t[1] - t[0] * t[2]
        if det:
            a_num, b_num = t[2] * t[1] - t[0] * t[3], t[1] * t[3] - t[2] * t[2]
            if a_num % det == 0 and b_num % det == 0:
                a, b = a_num // det, b_num // det
                if all(t[i] == a * t[i - 1] + b * t[i - 2] for i in range(2, n)):
                    out.add(a * t[-1] + b * t[-2])
    out.discard(answer)
    return sorted(out)


def _one(r, day):
    lv = level(day)
    # the first nine days are one rule a stranger can crack in minutes, but never plain arithmetic
    pool = FIRST if lv == 1 else EASY if lv == 2 else MIDDLE + HARD
    if lv >= 8:  # from day 64, the quickest rules (digit walks, shifted primes) are gone too
        pool = [x for x in pool if x not in (_digitwalk, _primes)]
    gen = r.choice(pool)
    f, why = gen(r, lv)
    shown = max(7, 10 - lv // 3)
    half = None
    if lv >= 4:  # from day 28, two different rules mixed together
        # adding two rules only works when both can be untangled (gaps, ratios); others only take turns
        add = gen in SUMMABLE and r.random() < 0.5
        g, why2 = r.choice([x for x in (SUMMABLE if add else pool) if x is not gen])(r, lv)
        if add:
            h = lambda n, f=f, g=g: f(n) + g(n)
            why = f"({why}) plus ({why2})"
        else:
            h = lambda n, f=f, g=g: f(n // 2) if n % 2 == 0 else g(n // 2)
            why = f"two lists taking turns. First list: {why}. Second list: {why2}"
            shown, half = 12, True   # six of each, so each list can be worked out on its own
        f = h
    start = r.randint(0, 2 + lv) * (2 if half else 1)
    terms = [f(start + i) for i in range(shown)]
    answer = f(start + shown)
    if half:
        mine = terms[shown % 2::2]   # the list the answer belongs to must have one answer on its own
        if other_answers(mine, answer):
            terms = [None] * shown   # rejected by make() (not enough known numbers)
    if lv >= 7:  # from day 55, one number in the middle is hidden too
        terms[shown // 2] = None
    return terms, answer, why


def text(terms):
    return ", ".join("?" if t is None else str(t) for t in terms) + ", ..."


def check(seed, day, reply):
    """True if the reply's last whole number is the answer, so "puzzle 41: 12" counts as 12.
    Commas and underscores inside a number are fine (1,234). Wrong answers just do nothing."""
    nums = re.findall(r"(?<!\d)-?\d+(?:[,_]\d{3})*(?!\d)", reply or "")
    if not nums:
        return False
    return int(nums[-1].replace(",", "").replace("_", "")) == make(seed, day)[1]


if __name__ == "__main__":
    d = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    t, a, w = make("look", d)
    print(f"day {d} (level {level(d)}): {text(t)}  -> {a}   [{w}]")
