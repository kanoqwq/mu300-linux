"""Anchored ucode validations must not depend on how libucode anchors ^ and $.

ucode 2026.07.09 (in the OpenWrt 25.12 package feed since 2026-11) compiles a pattern without the s flag with
REG_NEWLINE (since jow-/ucode 8a8b4d12, fixed upstream in pull request 526), so ^ and $ also match at line breaks:
match("123\\nAT+CFUN=0", /^[0-9]+$/) is ["123"] there and null on 2026.01.16, which the 25.12.6 images ship. A
device that upgrades ucode from the package page, or an image built from the feed later, gets the new behaviour.
Our ucode code that checks a value from a request, a command line or a file therefore uses whole() (mu300_whole() in
a patch of an upstream file), which requires the match to cover the entire value; on 2026.01.16 it gives exactly
match()'s result. The patches in EXEMPT only take captures out of a value and write those, never the value itself.

From Snrat's d50b2a1a / b8178b51 (Snrat/u30air-openwrt-fixes), adapted to the ucode files on main and to the ucode
our patches add to OpenWrt's own files.

MU300_TEST_UCODE (or a ucode on PATH) runs whole() itself; set it to a 2026.07.09 build to see the line-break cases
that plain match() lets through.
"""
import os
import re
import shutil
import subprocess
import unittest

from helpers import GIT_CHECKOUT, TOP

BODY = "(s, re) { let m = match(s, re); return m && m[0] === '' + s ? m : null; }"
HELPER = re.compile(r'function (whole|mu300_whole)\(')
EXEMPT = {
    'openwrt/patches/wifi-scripts-no-dfs.patch':
        'htmode from the wireless configuration: only the captured mode and width are written back',
}
ANCHORED = re.compile(r'^/\^(?:\\.|\[(?:\\.|[^\]])*\]|[^/\\\n])*\$/[a-z]*$')
BS = '\\'


def _regex_end(t, i):
    j, cls = i + 1, False
    while j < len(t) and (cls or t[j] != '/'):
        if t[j] == BS:
            j += 1
        elif t[j] == '[':
            cls = True
        elif t[j] == ']':
            cls = False
        elif t[j] == '\n':
            raise ValueError('unterminated regexp literal')
        j += 1
    j += 1
    while j < len(t) and t[j].isalpha():
        j += 1
    return j


def _string_end(t, i):
    j = i + 1
    while t[j] != t[i]:
        j += 2 if t[j] == BS else 1
    return j + 1


def call_args(t, i):
    """The top-level arguments of the call whose '(' is at T[I], as source text."""
    depth, j, start, args, prev = 0, i, i + 1, [], '('
    while j < len(t):
        c = t[j]
        if c in '\'"`':
            j, prev = _string_end(t, j), 'x'
            continue
        if c == '/' and t[j + 1:j + 2] not in ('/', '*') and prev in '(,=:!&|?{};[+':
            j, prev = _regex_end(t, j), 'x'
            continue
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if not depth:
                return args + [t[start:j]]
        elif c == ',' and depth == 1:
            args.append(t[start:j])
            start = j + 1
        if not c.isspace():
            prev = c
        j += 1
    raise ValueError('unterminated call')


def anchored_matches(text):
    """Line numbers of match() calls whose pattern is an anchored literal."""
    found = []
    for m in re.finditer(r'(?<![\w.$])match\(', text):
        args = call_args(text, m.end() - 1)
        if len(args) > 1 and ANCHORED.match(args[1].strip()):
            found.append(text.count('\n', 0, m.start()) + 1)
    return found


def patch_added_ucode(text):
    """The lines a unified diff adds to .uc files, as one text."""
    out, uc = [], False
    for line in text.splitlines():
        if line.startswith('+++ '):
            uc = line.split()[1].endswith('.uc')
        elif uc and line.startswith('+'):
            out.append(line[1:])
    return '\n'.join(out) + '\n'


def tracked():
    if GIT_CHECKOUT:
        return [n for n in subprocess.run(['git', '-C', str(TOP), 'ls-files', '-z'], capture_output=True,
                                          check=True).stdout.decode().split('\0') if n]
    return [str(p.relative_to(TOP)).replace('\\', '/') for p in TOP.rglob('*') if p.is_file() and '.git' not in p.parts]


def ucode_sources():
    """(name, ucode text) of every ucode source we ship: .uc files, ucode scripts, ucode our patches add."""
    for name in tracked():
        if name.startswith(('tests/', 'kernel/', 'upstream/', 'work/')) or '/tests/' in name:
            continue
        path = TOP / name
        if not path.is_file():
            continue
        if name.endswith('.uc'):
            yield name, path.read_text(encoding='utf-8')
        elif name.endswith('.patch'):
            text = path.read_text(encoding='utf-8', errors='replace')
            if '+++ ' in text and '.uc' in text:
                added = patch_added_ucode(text)
                if added.strip():
                    yield name, added
        else:
            with open(path, 'rb') as f:
                if f.readline().startswith(b'#!/usr/bin/ucode'):
                    yield name, path.read_text(encoding='utf-8')


def ucode():
    cmd = os.environ.get('MU300_TEST_UCODE') or shutil.which('ucode')
    return [cmd] if cmd else None


class WholeMatch(unittest.TestCase):
    def test_validations_use_whole(self):
        loose, helpers = {}, []
        for name, text in ucode_sources():
            for m in HELPER.finditer(text):
                helpers.append(name)
                self.assertTrue(text.startswith(BODY, m.end() - 1), name + ': whole() differs from the shared one')
            lines = anchored_matches(text)
            if lines and name not in EXEMPT:
                loose[name] = lines
        self.assertEqual(loose, {}, 'anchored match() outside the reviewed exemptions: use whole(), or add the '
                         'file to EXEMPT with the reason a line-wise match cannot let a value through')
        for name in ('openwrt/luci-overlay/opt/mu300/bin/ra-deprecate',
                     'openwrt/luci-overlay/opt/mu300/lib/sms-forward-http.uc',
                     'openwrt/patches/luci-dispatcher-tap-login.patch'):
            self.assertIn(name, helpers)

    def test_sources_are_found(self):
        names = [n for n, _ in ucode_sources()]
        for name in ('openwrt/luci-overlay/opt/mu300/bin/ra-deprecate', 'openwrt/overlay/opt/mu300/bin/wifi-ready',
                     'openwrt/luci-overlay/opt/mu300/lib/sms-forward-http.uc',
                     'openwrt/patches/luci-dispatcher-tap-login.patch', 'openwrt/patches/wifi-scripts-no-dfs.patch'):
            self.assertIn(name, names)

    def test_exemptions_are_current(self):
        found = dict(ucode_sources())
        for name, why in EXEMPT.items():
            self.assertIn(name, found)
            self.assertTrue(why)
            self.assertTrue(anchored_matches(found[name]), name + ' has no anchored match() left: drop it from EXEMPT')

    def test_scanner(self):
        text = ("if (match(a, /x/) && !match(b, /^[0-9]+$/)) x;\nmatch(`${t}`, /^a,b$/i);\n"
                "match(c, /^[a/]+$/); match(d, re); match(e, /^x/); whole(f, /^y$/);\n")
        self.assertEqual(anchored_matches(text), [1, 2, 3])
        diff = ('--- a/x.uc\n+++ b/x.uc\n@@ -1 +1,2 @@\n ctx\n+let m = match(v, /^[0-9]+$/);\n'
                '--- a/x.sh\n+++ b/x.sh\n@@ -1 +1 @@\n+awk \'match($0, /^a$/)\'\n')
        self.assertEqual(anchored_matches(patch_added_ucode(diff)), [1])

    def test_whole_semantics(self):
        cmd = ucode()
        if not cmd:
            self.skipTest('requires ucode (MU300_TEST_UCODE)')
        code = 'function whole' + BODY + r'''
let cases = [ ['123', /^[0-9]+$/, true], ['123\nAT+CFUN=0', /^[0-9]+$/, false], ['abc\n', /^[a-z]+$/, false],
    ['\nabc', /^[a-z]+$/, false], [5, /^[0-9]+$/, true], [null, /^[0-9]*$/, false],
    ['x:1', /^([a-z]+):([0-9])$/, true],
    ['0123456789abcdef0123456789abcdef', /^[0-9a-f]{32}$/, true],
    ['0123456789abcdef0123456789abcdef\n../x', /^[0-9a-f]{32}$/, false],
    ['WEB=1', /^([A-Z_]+)=([A-Za-z0-9]*)$/, true], ['WEB=1\nMODE=x', /^([A-Z_]+)=([A-Za-z0-9]*)$/, false] ];
for (let c in cases) {
    let m = whole(c[0], c[1]);
    if ((m != null) != c[2]) die(sprintf('whole(%J) gave %J\n', c[0], m));
    // a value without a line break: exactly match()'s result, captures included
    if (type(c[0]) != 'string' || index(c[0], '\n') < 0)
        if (sprintf('%J', m) != sprintf('%J', match(c[0], c[1]))) die(sprintf('whole(%J) != match()\n', c[0]));
}
if (whole('x:1', /^([a-z]+):([0-9])$/)[2] != '1') die('captures lost\n');
print('ok\n');
'''
        done = subprocess.run(cmd + ['-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, 'ok\n', ''))


if __name__ == '__main__':
    unittest.main()
