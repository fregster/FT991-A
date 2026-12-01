"""Call graph of an Xtensa listing (functions start at `entry`). Prints the subtree below ROOT.
Usage: python3 -I nr_callgraph.py LISTING ROOT_HEX [DEPTH]"""
import sys, re, bisect
starts = []; calls = {}; size = {}
cur = None
for line in open(sys.argv[1]):
    m = re.match(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    a = int(m.group(1), 16); ins = m.group(2)
    if re.search(r'\bentry\s', ins):
        cur = a; starts.append(a); calls[a] = []; size[a] = 0
    if cur is None: continue
    size[cur] += 1
    for t in re.findall(r'call(?:8|4|12)\s+0x([0-9a-f]+)', ins):
        t = int(t, 16)
        if t not in calls[cur]: calls[cur].append(t)
root = int(sys.argv[2], 16); depth = int(sys.argv[3]) if len(sys.argv) > 3 else 3
seen = set()
def walk(f, d):
    print('  ' * d + f'{f:06x} n={size.get(f, "?")}' + (' *' if f in seen else ''))
    if f in seen or d >= depth: return
    seen.add(f)
    for t in calls.get(f, []): walk(t, d + 1)
walk(root, 0)
