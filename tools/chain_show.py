#!/usr/bin/env python3
"""Cyberpunk light show for a chain of Light Blades, streamed live to WLED.

Each blade is 10 WS2811 pixels driving 12 white 0805 LEDs and 6 filaments
(the mapping lives in blade_show.py). The show is built on how the board
actually looks:

    filaments  rack   D12-D15  four parallel slanted bars, the "/ / / /" motif
               rails  D11, D16 two horizontal tubes, one near the hilt, one near the tip
    0805s      hilt   D1-D3    diagonal trio at the hilt
               row    D4-D6    straight trio along the top edge
               lead   D10 D17 D18  slanted trio leading into the rack
               tip    D7-D9    D7 alone, D8/D9 stacked at the tip

The filaments are the soft, slow layer: they breathe, swell and glow. The
0805s are the sharp layer: points, ticks and trails. Most scenes are slow and
calm; a few short accents (clacks, strobes, neon strikes) give contrast.
Accents rise instantly, calm scenes rise softly, and everything falls with a
per-scene, per-layer release time. Random events are planned when a scene
starts, so nothing jitters by accident.

    python3 tools/chain_show.py                    # 4 blades, loop forever
    python3 tools/chain_show.py --blades 2 --once
    python3 tools/chain_show.py --scene breath     # loop one scene
    python3 tools/chain_show.py --list

WLED needs 10 x blades pixels on the output that feeds the chain.
"""
import argparse
import math
import random
import time

from wled_out import Output

from blade_show import SOURCES, U, IS_FIL, encode

NS = len(SOURCES)  # light sources per blade
FPS = 50
GROUPS = {
    "rack": ["D12", "D13", "D14", "D15"],
    "rails": ["D11", "D16"],
    "hilt": ["D1", "D2", "D3"],
    "row": ["D4", "D5", "D6"],
    "lead": ["D10", "D17", "D18"],
    "tip": ["D7", "D8", "D9"],
}
GROUP_OF = {ref: (name, i) for name, refs in GROUPS.items() for i, ref in enumerate(refs)}


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def gauss(d, w):
    return math.exp(-(d / w) ** 2)


def tri(x):
    """Triangle wave 0..1..0 with period 2."""
    return 1 - abs((x % 2) - 1)


def soft(x):
    """Breathing curve 0..1..0 with period 1: long lows, gentle peaks."""
    return (0.5 - 0.5 * math.cos(2 * math.pi * x)) ** 1.5


class Chain:
    """Every light source in the chain: blade, position, kind and group."""

    def __init__(self, n):
        self.n = n
        self.k = n * NS
        self.blade = [k // NS for k in range(self.k)]
        self.ref = [SOURCES[k % NS][0] for k in range(self.k)]
        self.u = [U[k % NS] for k in range(self.k)]          # 0 hilt .. 1 tip
        self.fil = [IS_FIL[k % NS] for k in range(self.k)]
        self.g = [(b + u) / n for b, u in zip(self.blade, self.u)]  # 0..1 along the chain
        self.group = [GROUP_OF[r][0] for r in self.ref]
        self.order = [GROUP_OF[r][1] for r in self.ref]       # position inside its group


def hum_led(t, u):
    """Charged resting level for the 0805s, shared by charge and power-down."""
    return 0.15 + 0.05 * soft(t / 3 - u)


def hum_fil(t, u):
    """Charged resting level for the filaments, shared by charge and power-down."""
    return 0.40 + 0.10 * soft(t / 3 - u)


# ---------------------------------------------------------------- scenes
# Each factory gets (chain, rng, duration) and returns fn(t) -> levels.

def breath(c, rng, d):
    """Filaments only: the rack bars breathe in a slow ripple across the chain, the rails answer."""
    period = 5.0

    def fn(t):
        out = []
        for k in range(c.k):
            if not c.fil[k]:
                out.append(0.0)
                continue
            b = c.blade[k]
            if c.group[k] == "rack":
                phase = t / period - 0.10 * c.order[k] - 0.22 * b
            else:  # rails breathe against the rack
                phase = t / period + 0.5 - 0.22 * b
            out.append(0.05 + 0.55 * soft(phase))
        return out
    return fn


def constellation(c, rng, d):
    """0805s only: each trio drifts in and out like a slow star, with a rare glint."""
    waves = {}
    for b in range(c.n):
        for name in ("hilt", "row", "lead", "tip"):
            waves[b, name] = (rng.uniform(4.0, 7.0), rng.random())
    glints, t = [], rng.uniform(0.8, 2.0)
    led_ks = [k for k in range(c.k) if not c.fil[k]]
    while t < d - 0.8:
        glints.append((t, rng.choice(led_ks)))
        t += rng.uniform(1.2, 2.6)

    def fn(t):
        out = []
        for k in range(c.k):
            if c.fil[k]:
                out.append(0.03)  # just enough to show the shapes
                continue
            period, ph = waves[c.blade[k], c.group[k]]
            # the trio rolls: each LED trails the one before it a little
            out.append(0.04 + 0.45 * soft(t / period + ph - 0.06 * c.order[k]))
        for tg, k in glints:
            if 0 <= t - tg < 0.05:
                out[k] = 1.0
        return out
    return fn


def cascade(c, rng, d):
    """Rack bars strike one after another down the whole chain and fade; the lead trio ticks."""
    step = 0.28
    bars = [k for k in range(c.k) if c.group[k] == "rack"]
    bars.sort(key=lambda k: (c.blade[k], c.order[k]))
    loop = len(bars) + 3  # short gap before the next pass

    def fn(t):
        out = [0.10 if c.group[k] == "rails" else 0.0 for k in range(c.k)]
        i = int(t / step) % loop
        since = t % step
        if i < len(bars) and since < 0.06:
            k = bars[i]
            out[k] = 1.0
            if c.order[k] == 0:  # entering a new blade: tick its lead-in trio
                for j in range(c.k):
                    if c.blade[j] == c.blade[k] and c.group[j] == "lead":
                        out[j] = 0.8
        return out
    return fn


def charge(c, rng, d):
    """Blades charge one after another: a point climbs, filaments fill behind it, the rack clacks when full."""
    run = 3.2
    lag = (d - run - 1.5) / max(1, c.n - 1)

    def fn(t):
        out = []
        for k in range(c.k):
            u = c.u[k]
            tl = t - c.blade[k] * lag
            if tl < 0:
                lv = 0.0
            elif tl < run:
                front = ease(tl / run) * 1.08
                if c.fil[k]:
                    lv = 0.5 * ease((front - u) / 0.15)  # fill in as the front passes
                else:
                    lv = 0.12 if u < front else 0.0
                    lv += gauss(u - front, 0.07)  # bright leading point
                    pos = ((tl / 0.8) % 1) * front  # one soft packet riding up
                    lv += 0.6 * gauss(u - pos, 0.08)
            else:
                lv = hum_fil(t, u) if c.fil[k] else hum_led(t, u)
                if c.group[k] == "rack" and tl - run < 0.1:
                    lv = 1.0  # clack
            out.append(lv)
        return out
    return fn


def overload(c, rng, d):
    """All blades pulse faster and faster, three hard strobes, hard cut."""
    build = d - 0.75

    def fn(t):
        if t < build:
            ph = 2.0 * t + 6 * t * t / build
            lv = 0.3 + 0.7 * (0.5 + 0.5 * math.sin(2 * math.pi * ph))
            return [lv * (1.5 if f else 1.0) for f in c.fil]
        k = int((t - build) / 0.07)
        if k < 6 and k % 2 == 0:
            return [1.6 if f else 1.0 for f in c.fil]
        return [0.0] * c.k
    return fn


def scanner(c, rng, d):
    """One slow sweep down the chain and back: a sharp point with a long trail, filaments glow as it passes."""
    w = 0.12 / c.n

    def fn(t):
        head = ease(tri(2 * t / d))
        at_end = abs(t - d / 2) < 0.12
        out = []
        for k in range(c.k):
            dg = c.g[k] - head
            if c.fil[k]:
                lv = 0.6 * gauss(dg, 3 * w)
            else:
                lv = 1.0 * gauss(dg, w)
                if at_end and c.blade[k] == c.n - 1 and c.ref[k] in ("D8", "D9"):
                    lv = 1.0  # touch the far tip
            out.append(lv)
        return out
    return fn


def neon(c, rng, d):
    """Filaments strike like neon tubes, blade by blade, then hold and breathe; two short glitches."""
    toggles = [0.0, 0.05, 0.13, 0.17, 0.33, 0.36, 0.55]  # odd count: ends on
    start = {}
    for k in range(c.k):
        if c.fil[k]:
            seq = c.order[k] if c.group[k] == "rack" else 4 + c.order[k]
            start[k] = 0.4 + c.blade[k] * 0.7 + seq * 0.08 + rng.uniform(0, 0.05)
    first = {b: min(s for k, s in start.items() if c.blade[k] == b) for b in range(c.n)}
    settle = max(start.values()) + 0.8
    glitches = [(rng.uniform(settle, d - 0.6), rng.randrange(c.n), rng.choice(["drop", "flicker"]))
                for _ in range(2)]

    def fn(t):
        out = []
        for k in range(c.k):
            if c.fil[k]:
                tl = t - start[k]
                on = tl >= 0 and sum(1 for s in toggles if tl >= s) % 2 == 1
                out.append(0.55 + 0.12 * soft(t / 4 - 0.1 * c.order[k]) if on else 0.0)
            else:  # a spark on the lead trio as each blade strikes
                out.append(0.9 if c.group[k] == "lead" and 0 <= t - first[c.blade[k]] < 0.04 else 0.0)
        for tg, b, kind in glitches:
            dt = t - tg
            if kind == "drop" and 0 <= dt < 0.09:
                for k in range(c.k):
                    if c.blade[k] == b and c.fil[k]:
                        out[k] = 0.0
            elif kind == "flicker" and 0 <= dt < 0.25 and int(dt / 0.05) % 2 == 0:
                for k in range(c.k):
                    if c.blade[k] == b and c.group[k] == "rack" and c.order[k] == 2:
                        out[k] = 0.0
        return out
    return fn


def tide(c, rng, d):
    """Slow swells roll down the chain: wide and soft on the filaments, a thinner echo on the 0805s."""
    period = 4.0

    def fn(t):
        out = []
        for k in range(c.k):
            lv = 0.06 if c.fil[k] else 0.0
            for j in (0, 1):
                pos = ((t / period + j / 2) % 1) * 1.4 - 0.2
                if c.fil[k]:
                    lv += 0.6 * gauss(c.g[k] - pos, 0.16)
                else:
                    lv += 0.35 * gauss(c.g[k] - (pos - 0.04), 0.07)  # trails the swell
            out.append(lv)
        return out
    return fn


def powerdown(c, rng, d):
    """Blades drain from the last to the first; filaments fade as the front passes; an ember at each hilt."""
    drain = 1.6
    lag = (d - drain - 1.2) / max(1, c.n - 1)

    def fn(t):
        out = []
        for k in range(c.k):
            u = c.u[k]
            tl = t - (c.n - 1 - c.blade[k]) * lag
            if tl < 0:
                lv = hum_fil(t, u) if c.fil[k] else hum_led(t, u)
            elif tl < drain:
                front = 1.05 - ease(tl / drain) * 1.15
                if c.fil[k]:
                    lv = 0.45 * ease((front - u) / 0.15)
                else:
                    lv = (0.12 if u < front else 0.0) + 0.9 * gauss(u - front, 0.07)
            else:
                lv = 0.5 * math.exp(-(tl - drain) / 0.8) if c.ref[k] == "D1" else 0.0
            out.append(lv)
        return out
    return fn


def dark(c, rng, d):
    """A short pause in the dark before the loop starts over."""
    return lambda t: [0.0] * c.k


SHOW = [
    # name, factory, duration s, crossfade in s, release s (filaments, 0805s), attack s
    # attack 0 = rise instantly (accents); > 0 = rise softly (calm scenes)
    ("breath", breath, 9.0, 1.5, (0.4, 0.4), 0.2),
    ("constellation", constellation, 8.0, 1.5, (0.5, 0.5), 0.0),
    ("cascade", cascade, 7.0, 1.0, (0.6, 0.25), 0.0),
    ("charge", charge, 7.5, 0.8, (0.3, 0.25), 0.06),
    ("overload", overload, 2.2, 0.3, (0.0, 0.0), 0.0),
    ("scanner", scanner, 8.0, 0.0, (0.8, 0.5), 0.12),
    ("neon", neon, 8.0, 0.5, (0.0, 0.1), 0.0),
    ("tide", tide, 8.0, 1.5, (0.4, 0.4), 0.2),
    ("power-down", powerdown, 4.5, 1.0, (0.3, 0.25), 0.06),
    ("dark", dark, 1.5, 0.8, (0.3, 0.3), 0.0),
]


# ---------------------------------------------------------------- output

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="192.168.0.136")
    ap.add_argument("--port", type=int, default=21324)
    ap.add_argument("--serial", metavar="DEV",
                    help="stream over USB serial (Adalight) instead of Wi-Fi, e.g. /dev/cu.usbserial-0001")
    ap.add_argument("--blades", type=int, default=4)
    ap.add_argument("--fil-gain", type=float, default=0.55,
                    help="filament level relative to 0805s (filaments get 3x the current)")
    ap.add_argument("--gamma", type=float, default=2.2)
    ap.add_argument("--once", action="store_true", help="play the sequence once")
    ap.add_argument("--scene", choices=[s[0] for s in SHOW], help="loop a single scene")
    ap.add_argument("--seed", type=int, default=None, help="repeat the same random events")
    ap.add_argument("--list", action="store_true", help="list the scenes and exit")
    a = ap.parse_args()

    if a.list:
        for name, make, dur, *_ in SHOW:
            print(f"{name:13s} {dur:4.1f} s  {make.__doc__.strip()}")
        return

    c = Chain(a.blades)
    scenes = [s for s in SHOW if a.scene in (None, s[0])]
    seed = a.seed if a.seed is not None else int(time.time())
    out = Output(a.host, a.port, serial_port=a.serial)

    def send(levels, timeout=2):
        px = []
        for b in range(c.n):
            px += encode(levels[b * NS:(b + 1) * NS], a.fil_gain, a.gamma)
        out.send(px, timeout)

    shown = [0.0] * c.k
    cycle = 0
    try:
        while True:
            for name, make, dur, xfade, (rel_fil, rel_led), attack in scenes:
                print(f"{time.strftime('%H:%M:%S')}  {name}", flush=True)
                fn = make(c, random.Random(f"{seed}-{cycle}-{name}"), dur)
                frozen, state = shown[:], shown[:]
                t0, last = time.monotonic(), 0.0
                while (t := time.monotonic() - t0) < dur:
                    dt, last = t - last, t
                    keep_fil = math.exp(-dt / rel_fil) if rel_fil > 0 else 0.0
                    keep_led = math.exp(-dt / rel_led) if rel_led > 0 else 0.0
                    rise = 1 - math.exp(-dt / attack) if attack > 0 else 1.0
                    # rise with the scene's attack, fall with its release, per layer
                    state = [s + (tg - s) * rise if tg >= s
                             else tg + (s - tg) * (keep_fil if f else keep_led)
                             for tg, s, f in zip(fn(t), state, c.fil)]
                    if t < xfade:
                        mix = ease(t / xfade)
                        shown = [fz + (s - fz) * mix for fz, s in zip(frozen, state)]
                    else:
                        shown = state
                    send(shown)
                    time.sleep(max(0.0, (int(t * FPS) + 1) / FPS - (time.monotonic() - t0)))
            cycle += 1
            if a.once:
                break
    except KeyboardInterrupt:
        pass
    finally:
        send([0.0] * c.k, timeout=1)  # hand control back to WLED in 1 s


if __name__ == "__main__":
    main()
