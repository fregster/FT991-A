"""Re-disassemble the HiFi4 text image as segments [T_i, T_{i+1}) where T are all call8 targets and `entry`
addresses found in a first-pass listing (fixes linear-sweep desync). Writes OUT listing.
Usage: python3 -I nr_resync.py FIRSTPASS.dis OBJDUMP IMAGE.bin OUT.dis"""
import sys, re, subprocess
first, objdump, img, out = sys.argv[1:5]
targets = set()
for line in open(first):
    m = re.match(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    if re.search(r'\bentry\s', m.group(2)): targets.add(int(m.group(1), 16))
    for t in re.findall(r'call8\s+0x([0-9a-f]+)', m.group(2)): targets.add(int(t, 16))
targets = sorted(t for t in targets if 0x208000 <= t < 0x238f00)
with open(out, 'w') as fo:
    for i, t in enumerate(targets):
        end = targets[i + 1] if i + 1 < len(targets) else t + 0x400
        r = subprocess.run([objdump, '-b', 'binary', '-m', 'xtensa', '-EL', '--adjust-vma=0x00200000',
                            f'--start-address={t}', f'--stop-address={end}', '-D', img],
                           capture_output=True, text=True)
        body = [l for l in r.stdout.splitlines() if re.match(r'^\s*[0-9a-f]+:', l)]
        fo.write(f'\n;; FUNC {t:06x}\n' + '\n'.join(body) + '\n')
print(len(targets), 'segments')
