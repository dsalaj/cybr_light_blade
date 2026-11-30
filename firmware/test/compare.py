import sys, collections
py = [l.split() for l in open(sys.argv[1])]; cp = [list(map(int, l.split())) for l in open(sys.argv[2])]
stats = collections.OrderedDict()
for (name, *pv), cv in zip(py, cp):
    pv = list(map(int, pv)); d = [abs(a - b) for a, b in zip(pv, cv)]
    s = stats.setdefault(name, [0, 0, 0, 0]); s[0] += 1; s[1] = max(s[1], max(d)); s[2] += max(d) > 3; s[3] += sum(pv) > 0
print(f"{'scene':14s} frames  maxdiff  frames>3  lit")
for n, (f, m, big, lit) in stats.items(): print(f"{n:14s} {f:6d} {m:8d} {big:9d} {lit:5d}")
