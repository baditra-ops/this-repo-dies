"""Paints the picture at the top of the README from state.json: the repo's one life, drawn from its real record.

- the black disc is the repo's heart; its rim is the clock: the lit arc is the time left before it dies,
  burning down clockwise from the top, and it turns magenta in the last hour
- inside the disc is the sealed letter, the real encrypted bytes, as they sit in the repo
- the line along the bottom is every day so far: the clock falls, someone saves it, it jumps back up.
  Saves made close to the end are magenta. Day 100 is where the letter opens.
- when it dies the rim goes out, the letter turns to static and the line goes flat

    python paint.py state.json OUT_DIR     writes OUT_DIR/heart.png (wide) and OUT_DIR/heart-phone.png (tall)

Colors and the grid come from the Black Sun picture on connabyss's profile. Same state, same picture.
Needs numpy and Pillow."""
import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
BASE = np.array([12, 44, 31], np.float32)
GRID = np.array([62, 124, 100], np.float32)
MINT = (196, 238, 214)
DIM = (150, 214, 184)
MAG = (222, 40, 120)
CYA = (40, 214, 226)
LIFE = 24 * 3600
LETTER_DAY = 100


def font(weight, size):
    return ImageFont.truetype(str(HERE / "fonts" / f"JetBrainsMono-{weight}.ttf"), size)


def noise(w, h, cell, seed):
    rng = np.random.default_rng(seed)
    small = rng.random((max(2, h // cell), max(2, w // cell))).astype(np.float32)
    img = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(img, np.float32) / 255.0


def grid(w, h, cell=48, dead=False):
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.zeros((h, w, 3), np.float32) + BASE
    img *= (0.92 + 0.16 * noise(w, h, 60, 21))[..., None]
    major = ((xx % cell) < 2) | ((yy % cell) < 2)
    img[major] = img[major] * 0.62 + GRID * 0.38
    img[(yy % 3) == 0] *= 0.82
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    img *= np.clip(1.1 - 0.32 * r ** 2, 0.5, 1.2)[..., None]
    if dead:  # the screen loses its color when the repo dies
        grey = img.mean(axis=2, keepdims=True)
        img = img * 0.25 + grey * 0.75
        img *= 0.7
    return img


def next_open(t, period):
    return (int(t) // period + 1) * period


def wrap(text, f, width):
    out, cur = [], ""
    for w in text.split():
        nxt = (cur + " " + w).strip()
        if cur and f.getlength(nxt) > width:
            out.append(cur)
            cur = w
        else:
            cur = nxt
    return out + [cur]


def human(secs):
    secs = max(0, int(secs))
    h, m = divmod(secs // 60, 60)
    if h >= 48:
        return f"{h // 24} d {h % 24} h"
    return (f"{h} h {m:02d} m" if m else f"{h} h") if h else f"{m} min"


def when(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M UTC")


def who(user):
    """A GitHub name short enough to fit the picture (names run up to 39 characters)."""
    return "@" + (user if len(user) <= 16 else user[:15] + "…")


def on(ts):
    """A date and time, so a deadline days away never reads like a few minutes from now."""
    t = datetime.fromtimestamp(ts, timezone.utc)
    return f"{t:%b} {t.day}, {t:%H:%M} UTC"


LAYOUTS = {
    # the words must end above the chart; main() checks it. The README shows "wide" about half size and "phone"
    # a little under half, so no text here is smaller than 24 px (about 12 px on screen).
    "wide": dict(W=1680, H=760, cx=350, cy=380, R=260, text=(730, 44), line=(730, 590, 1620, 676), big=100,
                 fe=32, fx=26, fs=28, fmid=54, fl=26, fb=32),
    "phone": dict(W=820, H=1290, cx=410, cy=290, R=215, text=(60, 540), line=(50, 1100, 770, 1170), big=100,
                  fe=34, fx=26, fs=28, fmid=52, fl=24, fb=30),
}


def paint(state, layout="wide"):
    L = LAYOUTS[layout]
    W, H, cx, cy, R = L["W"], L["H"], L["cx"], L["cy"], L["R"]
    dead = state.get("died_day") is not None
    now = state["now"]
    LIFE_ = state.get("period", LIFE)
    unborn = state.get("unborn")
    solved = not dead and (state.get("solved") or unborn)
    lived = state.get("letter_open")
    left = 0 if dead else (state["deadline"] - now if not solved else LIFE_)
    clock = min(1.0, left / LIFE_)
    urgent = not dead and not solved and left < LIFE_ / 24
    rim_col = MAG if urgent else MINT

    img = grid(W, H, dead=dead)
    yy, xx = np.mgrid[0:H, 0:W]
    d2 = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    if not dead:
        halo = np.exp(-np.maximum(d2 - R, 0) / 140) * (0.25 + 0.75 * clock)
        img += halo[..., None] * (np.array([90, 20, 50]) if urgent else np.array([40, 90, 70]))
    rough = d2 + (noise(W, H, 2, 7) - 0.5) * 2.2
    heart = rough < R
    stripe = (np.arange(H) % 3 != 0)[:, None]
    fr = 5 if not dead else 14
    left_f = np.roll(heart, -fr, axis=1) & ~heart & stripe
    right_f = np.roll(heart, fr, axis=1) & ~heart & stripe
    img[left_f] = img[left_f] * 0.3 + np.array(MAG) * 0.7
    img[right_f] = img[right_f] * 0.3 + np.array(CYA) * 0.7
    img[heart] = (4, 10, 8)

    # the rim is the clock: lit from 12 o'clock clockwise for the share of the day that is left
    ang = (np.degrees(np.arctan2(xx - cx, -(yy - cy))) + 360) % 360
    ring = (rough >= R + 2) & (rough < R + 9)
    lit = ring & (ang <= 360 * clock)
    spent = ring & ~lit
    img[spent] = img[spent] * 0.55 + np.array(DIM) * 0.18
    img[lit] = img[lit] * 0.1 + np.array(rim_col) * 0.9

    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d, g = ImageDraw.Draw(top), ImageDraw.Draw(glow)

    # the sealed letter, its real bytes, clipped to the heart
    letter = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(letter)
    fc = font("Medium", 17)
    raw = base64.b64decode(state["letter_b64"])
    hexs = raw.hex()
    if dead:  # the key is gone: what is left reads as static
        rng = np.random.default_rng(state["died_day"])
        hexs = "".join(rng.choice(list(" .:·"), len(hexs)))
    cw, step = fc.getlength("0"), 22
    per = int(2 * R / cw) + 2
    pos = 0
    for y in range(cy - R + 8, cy + R - 8, step):
        row = hexs[pos % len(hexs):] + hexs
        ld.text((cx - R, y), row[:per], font=fc, fill=DIM + (70 if not dead else 55,))
        pos += per
    mask = Image.fromarray(((d2 < R - 14) * 255).astype(np.uint8))
    hole = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hole.paste(letter, (0, 0), mask)
    base.alpha_composite(hole)
    # the label in the middle, on a small dark plate so the letter doesn't fight it
    fl, fb = font("Medium", L["fl"]), font("Bold", L["fb"])
    t1 = "THE LETTER IS LOST" if dead else "SEALED LETTER"
    gone = state.get("key_destroyed")
    t2 = ("its key was destroyed" if gone else "it will never be opened") if dead else f"opens on day {LETTER_DAY}"
    pw = max(fb.getlength(t1), fl.getlength(t2)) + 44
    d.rounded_rectangle([cx - pw / 2, cy - 42, cx + pw / 2, cy + 44], 8, fill=(4, 10, 8, 235),
                        outline=(MAG if dead else MINT) + (90,), width=1)
    d.text((cx, cy - 12), t1, font=fb, fill=(MAG if dead else MINT) + (255,), anchor="mm")
    d.text((cx, cy + 20), t2, font=fl, fill=DIM + (220,), anchor="mm")

    if not dead and not solved:  # the burning tip of the clock
        a = np.radians(360 * clock)
        tx, ty = cx + (R + 5) * np.sin(a), cy - (R + 5) * np.cos(a)
        g.ellipse([tx - 22, ty - 22, tx + 22, ty + 22], fill=rim_col + (200,))
        d.ellipse([tx - 6, ty - 6, tx + 6, ty + 6], fill=(240, 255, 248, 255))

    # the words
    x0, y0 = L["text"]
    day = state["died_day"] if dead else state["day"]
    fs, fmid = font("Medium", L["fs"]), font("Bold", L["fmid"])
    big = L["big"]
    head = f"DIED · DAY {day}" if dead else f"DAY {day}"
    while font("Bold", big).getlength(head) > W - x0 - 90:
        big -= 4
    fbig = font("Bold", big)
    d.text((x0, y0), "THIS REPO HAD ONE LIFE" if dead else "THIS REPO HAS ONE LIFE", font=fs, fill=DIM + (200,))
    if dead:
        d.text((x0 - 6, y0 + 30), head, font=fbig, fill=(235, 235, 235, 255))
        lines = [(f"puzzle {day} went unsolved.", (225, 225, 225), fmid)]
        extra = ["The letter's key was destroyed." if gone else "The letter will never be opened.",
                 "Its rescuers are named in the obituary.",
                 "The robot that kept it is switched off."]
    elif unborn:
        d.text((x0 - 6, y0 + 30), "DAY 0", font=fbig, fill=MINT + (255,))
        lines = [("not born yet", MINT, fmid)]
        opens = on(state["opens"])
        extra = [f"Puzzle 1 opens {opens}.",
                 "Then it has 3 days to be solved, or it dies.",
                 "Watch this space."]
    elif lived:
        d.text((x0 - 6, y0 + 30), head, font=fbig, fill=MINT + (255,))
        lines = [("it lived.", MINT, fmid)]
        extra = ["Puzzle 100 was solved.", "The letter is open: see the issue below."]
    elif solved:
        v = state["saves"][-1]
        d.text((x0 - 6, y0 + 30), head, font=fbig, fill=MINT + (255,))
        lines = [("saved for today", MINT, fmid)]
        extra = [f"Saved by {who(v['user'])} with {human(v['left'])} left.",
                 f"Puzzle {day + 1} opens {on(next_open(v['at'], LIFE_))}.",
                 f"{LETTER_DAY - day} days until the letter opens."]
    else:
        d.text((x0 - 6, y0 + 30), head, font=fbig, fill=MINT + (255,))
        lines = [(f"dies in {human(left)}", MAG if urgent else MINT, fmid)]
        last = state["saves"][-1] if state["saves"] else None
        extra = [f"Solve puzzle {day} by {on(state['deadline'])} or it dies."]
        if last and last.get("user"):
            extra.append(f"Saved last by {who(last['user'])} with {human(last['left'])} left.")
        elif state.get("buffer_note"):
            extra.append(state["buffer_note"])
        extra.append(f"{LETTER_DAY - day} days until the letter opens.")
        extra.append("Tap the picture for today's puzzle.")
    y = y0 + 30 + big + 18
    for t, col, f in lines:
        for part in wrap(t, f, W - x0 - 40):
            d.text((x0, y), part, font=f, fill=col + (255,))
            y += int(L["fmid"] * 1.3)
    fe = font("Medium", L["fe"])
    room = L["line"][1] - 30 - L["fx"] * 1.4 - 6
    step = int(L["fe"] * 1.4)
    # the last lines are nice to have: drop them, never shrink the words, when a long name needs the room
    while len(extra) > 1 and y + step * sum(len(wrap(t, fe, W - x0 - 40)) for t in extra) > room:
        extra.pop()
    for t in extra:
        for part in wrap(t, fe, W - x0 - 40):
            d.text((x0, y), part, font=fe, fill=((190, 190, 190) if dead else DIM) + (230,))
            y += step

    if y > L["line"][1] - 30 - L["fx"] * 1.4 - 6:
        raise ValueError(f"{layout}: the words run into the chart; shorten them")
    # the record: one bar per day, as tall as the time that was left when someone saved it
    lx0, ly0, lx1, ly1 = L["line"]
    fx = font("Medium", L["fx"])
    slot = (lx1 - lx0) / LETTER_DAY
    bw = max(2, slot * 0.55)
    sy = lambda secs: ly1 - (ly1 - ly0) * min(secs, LIFE_) / LIFE_
    d.line([lx0, ly1 + 2, lx1, ly1 + 2], fill=DIM + (70,), width=1)
    closest = min(state["saves"], key=lambda v: v["left"]) if state["saves"] else None
    for i in range(LETTER_DAY):
        x = lx0 + slot * (i + 0.5)
        if i < len(state["saves"]):
            sv = state["saves"][i]
            near = sv["left"] < LIFE_ / 24
            c = (150, 150, 150) if dead else (MAG if near else MINT)
            top_y = min(sy(sv["left"]), ly1 - 3)
            d.rectangle([x - bw / 2, top_y, x + bw / 2, ly1], fill=c + (230 if near else 170,))
            if sv is closest and near and sv.get("user"):
                lab = f"{who(sv['user'])}, {human(sv['left'])} left"
                d.line([x, ly1 + 4, x, ly1 + 10], fill=MAG + (255,), width=2)
                d.line([x, ly1 + 10, x, ly1 + 14 + L["fx"]], fill=MAG + (255,), width=2)
                lx_ = min(max(x, lx0 + fx.getlength(lab) / 2), lx1 - fx.getlength(lab) / 2)
                d.text((lx_, ly1 + 16 + L["fx"]), lab, font=fx, fill=MAG + (255,), anchor="ma")
        elif i == len(state["saves"]) and not lived:
            if dead:
                d.text((x, ly1 - 6), "×", font=font("Bold", 26), fill=MAG + (255,), anchor="md")
                d.text((x + 14, ly1 - 34), f"died, day {day}", font=fx, fill=(230, 230, 230, 255))
            elif not solved:  # today, still burning down
                top_y = sy(left)
                c = MAG if urgent else MINT
                g.rectangle([x - bw, top_y - 6, x + bw, ly1], fill=c + (160,))
                d.rectangle([x - bw / 2, top_y, x + bw / 2, ly1], fill=(240, 255, 248, 255))
        elif not dead:  # days still to come
            d.ellipse([x - 1.5, ly1 - 1.5, x + 1.5, ly1 + 1.5], fill=DIM + (110,))
    lx = lx1
    d.line([lx, ly0, lx, ly1 + 2], fill=(MAG if dead else MINT) + (110,), width=2)
    d.text((lx0, ly1 + 12), "day 1", font=fx, fill=DIM + (160,))
    d.text((lx, ly1 + 12), f"day {LETTER_DAY}: the letter opens", font=fx, fill=DIM + (160,), anchor="ra")
    cap = "each bar is a day: time left when it was saved"
    d.text((lx0, ly0 - 30 - L["fx"] * 1.4), cap, font=fx, fill=DIM + (200,))
    kx = lx0
    for txt, c in () if dead else (("short bar = close call", DIM), (f"under {human(LIFE_ / 24)}", MAG)):
        d.rectangle([kx, ly0 - 26, kx + 8, ly0 - 26 + L["fx"] * 0.8], fill=c + (230,))
        d.text((kx + 16, ly0 - 30), txt, font=fx, fill=c + (200,))
        kx += 16 + fx.getlength(txt) + 30
    d.rectangle([lx0, ly0 - 4, lx0, ly0 - 4], fill=DIM + (0,))
    d.text((W - 34, 28), f"as of {when(now)}", font=fx, fill=DIM + (120,), anchor="ra")

    base.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
    base.alpha_composite(top)
    out = base.convert("RGB")
    # rounded corners like the profile picture
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, W - 1, H - 1], 22, fill=255)
    final = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    final.paste(out, (0, 0), m)
    return final


def main():
    state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    paint(state, "wide").save(out / "heart.png", optimize=True)
    paint(state, "phone").save(out / "heart-phone.png", optimize=True)


if __name__ == "__main__":
    main()
