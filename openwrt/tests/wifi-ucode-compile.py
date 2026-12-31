#!/usr/bin/env python3
"""Compile every shipped wifi ucode module with the shipped ucode.

Usage: wifi-ucode-compile.py ROOTFS
Catches duplicate import aliases (repack12 ap.uc) that generated-config
tests miss because they never compile ap.uc as a module.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

rootfs = Path(sys.argv[1]).resolve()
wifi = rootfs / 'usr/share/ucode/wifi'
files = sorted(wifi.glob('*.uc'))
assert files, wifi

# Static duplicate-alias scan (also covers files ucode cannot reach).
for f in files:
    aliases = []
    for m in re.finditer(r'^import\s+(.+?)\s+from\s', f.read_text(), re.M | re.S):
        body = m.group(1)
        aliases += re.findall(r'(?<!\*\s)\bas\s+(\w+)', body)
        aliases += re.findall(r'\*\s+as\s+(\w+)', body)
        if '{' in body:
            inner = body[body.index('{') + 1:body.rindex('}')]
            aliases += [p.strip() for p in inner.split(',')
                        if p.strip() and ' as ' not in p]
    dup = {a for a in aliases if aliases.count(a) > 1}
    assert not dup, f'{f.name}: duplicate import aliases {dup}'

ucode = rootfs / 'usr/bin/ucode'
with tempfile.TemporaryDirectory() as td:
    for f in files:
        r = subprocess.run(
            ['qemu-aarch64-static', '-L', str(rootfs), str(ucode),
             '-cmodule', '-o', f'{td}/out.uc',
             str(f.relative_to(rootfs))],
            cwd=rootfs, capture_output=True, text=True)
        assert r.returncode == 0, f'{f.name}: {r.stderr.strip()}'
print(f'PASS: {len(files)} wifi ucode modules compile, no duplicate aliases')
