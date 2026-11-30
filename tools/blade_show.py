#!/usr/bin/env python3
"""Cyberpunk light show for one Light Blade, streamed live to WLED.

WLED effects only see 10 pixels in chain order. On this board, pixels 1-4
drive three separate white 0805 LEDs each (one per R/G/B channel), scattered
along the blade, and pixels 5-10 drive one filament each. This script animates
all 18 light sources by their real x-position (from the PCB) and packs them
back into 10 RGB pixels.

Sends WLED UDP realtime (DRGB, port 21324). When the script stops, WLED goes
back to its normal effect after a short timeout.

    python3 tools/blade_show.py                  # loop forever, Ctrl-C to stop
    python3 tools/blade_show.py --host 192.168.0.136 --fil-gain 0.5
    python3 tools/blade_show.py --blades 4        # 4 chained blades, 40 pixels
"""
import argparse
import math
import random
import time

from wled_out import Output

# (ref, pixel index, channel 0/1/2 or None for a filament, x position in mm)
SOURCES = [
    ("D1", 0, 0, 91.5), ("D2", 0, 1, 100.8), ("D3", 0, 2, 110.2),
    ("D4", 1, 0, 119.5), ("D5", 1, 1, 128.8), ("D6", 1, 2, 138.2),
    ("D7", 2, 0, 261.0), ("D8", 2, 1, 324.0), ("D9", 2, 2, 324.0),
    ("D10", 3, 0, 165.0), ("D17", 3, 1, 169.0), ("D18", 3, 2, 173.25),
    ("D11", 4, None, 119.0), ("D12", 5, None, 177.0), ("D13", 6, None, 192.5),
    ("D14", 7, None, 207.7), ("D15", 8, None, 233.0), ("D16", 9, None, 285.5),
]
X0, X1 = 85.0, 330.0  # hilt end ... tip end
U = [(s[3] - X0) / (X1 - X0) for s in SOURCES]  # 0 = hilt, 1 = tip
N = len(SOURCES)
IS_FIL = [s[2] is None for s in SOURCES]
FPS = 50


def gauss(d, w):
    return math.exp(-(d / w) ** 2)


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def tri(phase):
    """Triangle wave 0..1..0 with period 2."""
    return 1 - abs((phase % 2) - 1)


# ---------------------------------------------------------------- scenes
# Each scene: (name, duration s, afterglow decay per frame, fn(t, d) -> levels)

def boot(t, d):
    p = 0.03 + 0.3 * (t / d) ** 2
    return [random.uniform(0.4, 1.0) if random.random() < p else 0.0 for _ in range(N)]


def charge(t, d):
    front = ease(t / d) * 1.08
    out = []
    for i, u in enumerate(U):
        lv = 0.0
        if u < front:
            lv = 0.18 + 0.1 * math.sin(2 * math.pi * (6 * t - 3 * u))
        lv += gauss(u - front, 0.05)  # hot leading edge
        for k in range(3):  # energy packets running up to the front
            pos = ((t * 1.4 + k / 3) % 1) * front
            lv += 0.8 * gauss(u - pos, 0.04)
        out.append(lv)
    return out


def overload(t, d):
    if t < 1.1:  # pulse that speeds up
        ph = 4 * t + 9 * t * t
        lv = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(2 * math.pi * ph))
        return [lv * (1.6 if f else 1) for f in IS_FIL]
    k = int((t - 1.1) / 0.09)  # three hard strobes
    on = k % 2 == 0 and k < 6
    return [(2.0 if f else 1.0) if on else 0.0 for f in IS_FIL]


def scanner(t, d):
    x = t / d
    head = tri(1 + 3.0 * x + 2.5 * x * x)  # bounces, accelerating
    return [1.2 * gauss(u - head, 0.06) for u in U]


SPARKS = [0.0] * N


def hum(t, d):
    fade = ease(t / 0.6) * ease((d - t) / 0.4)
    out = []
    for i, u in enumerate(U):
        lv = 0.22 + 0.13 * math.sin(2 * math.pi * (2 * u - 0.8 * t)) \
            + 0.08 * math.sin(2 * math.pi * (5 * u + 1.7 * t))
        if not IS_FIL[i] and random.random() < 0.012:
            SPARKS[i] = 1.0
        SPARKS[i] *= 0.82
        out.append(lv * fade + SPARKS[i])
    return out


def powerdown(t, d):
    if t < 1.6:
        front = 1.05 - ease(t / 1.6) * 1.1
        return [(0.3 if u < front else 0) + 0.9 * gauss(u - front, 0.05) for u in U]
    hilt = [i for i, u in enumerate(U) if u < 0.15]
    out = [0.0] * N
    if random.random() < 0.35:
        out[random.choice(hilt)] = random.uniform(0.3, 0.8)
    return out


def blackout(t, d):
    return [0.0] * N


SHOW = [
    ("boot", 2.0, 0.75, boot),
    ("charge", 4.5, 0.80, charge),
    ("overload", 1.7, 0.60, overload),
    ("scanner", 5.0, 0.88, scanner),
    ("hum", 5.0, 0.80, hum),
    ("power-down", 2.4, 0.80, powerdown),
    ("dark", 0.8, 0.80, blackout),
]


# ---------------------------------------------------------------- output

def encode(levels, fil_gain, gamma):
    px = [[0, 0, 0] for _ in range(10)]
    for (ref, p, ch, x), lv in zip(SOURCES, levels):
        lv = max(0.0, lv)
        if ch is None:
            # all three filament channels are tied: brightness = R+G+B
            v = min(765, round(min(1.0, lv * fil_gain) ** gamma * 765))
            px[p] = [min(255, v), min(255, max(0, v - 255)), min(255, max(0, v - 510))]
        else:
            px[p][ch] = round(min(1.0, lv) ** gamma * 255)
    return px


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="192.168.0.136")
    ap.add_argument("--port", type=int, default=21324)
    ap.add_argument("--serial", metavar="DEV",
                    help="stream over USB serial (Adalight) instead of Wi-Fi, e.g. /dev/cu.usbserial-0001")
    ap.add_argument("--fil-gain", type=float, default=0.55,
                    help="filament level relative to 0805s (filaments get 3x the current)")
    ap.add_argument("--gamma", type=float, default=2.2)
    ap.add_argument("--once", action="store_true", help="play the sequence once")
    ap.add_argument("--blades", type=int, default=1,
                    help="number of chained blades; each one plays the same frame")
    a = ap.parse_args()

    out = Output(a.host, a.port, serial_port=a.serial)
    prev = [0.0] * N

    def send(px, timeout=2):
        px = px * a.blades
        out.send(px, timeout)

    try:
        while True:
            for name, dur, decay, fn in SHOW:
                print(f"{time.strftime('%H:%M:%S')}  {name}", flush=True)
                t0 = time.monotonic()
                while (t := time.monotonic() - t0) < dur:
                    lv = fn(t, dur)
                    prev = [max(n, p * decay) for n, p in zip(lv, prev)]
                    send(encode(prev, a.fil_gain, a.gamma))
                    time.sleep(max(0.0, 1 / FPS - ((time.monotonic() - t0) - t)))
            if a.once:
                break
    except KeyboardInterrupt:
        pass
    finally:
        send([[0, 0, 0]] * 10, timeout=1)  # hand control back to WLED in 1 s


if __name__ == "__main__":
    main()
