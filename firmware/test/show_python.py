# Runs chain_show.py scene logic on a virtual clock. usage: show_python.py FRAMES [SCENE|all] [FRAME_MS]
import math, random, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "tools"))
import chain_show as cs
from blade_show import encode
SC = [s for s in cs.SHOW if len(sys.argv) < 3 or sys.argv[2] in ("all", s[0])]
c = cs.Chain(4); shown = [0.0] * c.k; now = 0.0; frames = int(sys.argv[1]); out = []; FRAME = int(sys.argv[3]) / 1000 if len(sys.argv) > 3 else 0.02
while len(out) < frames:
    for name, make, dur, xfade, (rf, rl), attack in SC:
        fn = make(c, random.Random(0), dur); frozen, state = shown[:], shown[:]; t0, last = now, 0.0
        while (t := now - t0) < dur - 1e-9 and len(out) < frames:
            dt, last = t - last, t
            kf = math.exp(-dt / rf) if rf > 0 else 0.0; kl = math.exp(-dt / rl) if rl > 0 else 0.0
            rise = 1 - math.exp(-dt / attack) if attack > 0 else 1.0
            state = [s + (tg - s) * rise if tg >= s else tg + (s - tg) * (kf if f else kl) for tg, s, f in zip(fn(t), state, c.fil)]
            shown = [fz + (s - fz) * cs.ease(t / xfade) for fz, s in zip(frozen, state)] if t < xfade else state
            px = []
            for b in range(4): px += encode(shown[b*18:(b+1)*18], 0.55, 2.2)
            out.append((name, [v for p in px for v in p])); now = round(now + FRAME, 6)
for name, v in out: print(name, *v)
