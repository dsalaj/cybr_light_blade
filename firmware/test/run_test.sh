#!/bin/sh
# Compare the C++ Blade Show effect with tools/chain_show.py, scene by scene, frame by frame.
# A 23 ms frame clock avoids landing exactly on event boundaries (0.28 s, 0.07 s ...),
# where float vs double timing can legitimately differ by one frame.
# constellation and neon draw random events, so only their averages are expected to match.
set -e
cd "$(dirname "$0")"
clang++ -std=c++17 -O2 -I inc show_host.cpp -o /tmp/blade_show_host
i=0
for sc in breath constellation cascade charge overload scanner neon tide power-down dark; do
  i=$((i+1)); c1=$(( (i*256+10)/11 ))
  python3 show_python.py 800 $sc 23 > /tmp/bs_py.txt
  /tmp/blade_show_host 800 $c1 23 > /tmp/bs_cpp.txt
  python3 compare.py /tmp/bs_py.txt /tmp/bs_cpp.txt | tail -1
done
