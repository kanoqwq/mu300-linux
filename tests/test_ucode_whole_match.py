"""Anchored ucode validations must not depend on how libucode anchors ^ and $.

libucode 2026.07.09 (in the OpenWrt 25.12 feeds since 2026-11-11) compiles a pattern without the s flag with
REG_NEWLINE, so ^ and $ also match at line breaks: match("123\\nAT+CFUN=0", /^[0-9]+$/) is ["123"] there and null
on 2026.01.16. An image assembled from the feeds after that date, or a device that upgrades ucode from the package
page, gets the new behaviour. Code that checks values from RPC calls, the configuration, uploads, command lines or
the modem therefore uses whole(), which requires the match to cover the entire value; on 2026.01.16 it gives exactly
match()'s result. The files listed in EXEMPT only read kernel files, their own state or modem answers that go to the
page, where a looser match cannot let a value through into a command, a path or the configuration.
"""
import re
import subprocess
import unittest

from helpers import GIT_CHECKOUT, TOP, ucode

HELPER = "function whole(s, re) { let m = match(s, re); return m && m[0] === '' + s ? m : null; }"
EXEMPT = {
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu-cores.uc': 'sysfs CPU directory names',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu-idle.uc': 'sysfs cpuidle state names',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu-thermal.uc': 'sysfs numbers and cooling-device names',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu-voltage.uc':
        'sysfs voltage domains, offsets and tables; the adapter path is a test-only environment override',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu.uc': 'sysfs numbers and cpufreq policy names',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/operator.uc':
        'the modem\'s +COPS answer, one line; the name only goes to the page',
    'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/usb-link.uc': 'sysfs USB device names',
    'openwrt/luci-app-mu300/root/usr/share/ucode/mu300/battery-history.uc': 'sysfs numbers and its own history file',
    'openwrt/overlay/usr/libexec/unisoc-battery/read.uc': 'sysfs numbers',
    'rootfs/overlay/usr/share/ucode/mu300/registration.uc': 'fields of the modem\'s registration answers',
    'rootfs/overlay/usr/share/ucode/mu300/service-cpus.uc': 'sysfs CPU capacities',
    'rootfs/overlay/opt/mu300/bin/mu300-sysd': 'its own state file',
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


def ucode_sources():
    if GIT_CHECKOUT:
        names = subprocess.run(['git', '-C', str(TOP), 'ls-files', '-z'], capture_output=True,
                               check=True).stdout.decode().split('\0')
    else:
        names = [str(p.relative_to(TOP)).replace('\\', '/') for p in TOP.rglob('*') if p.is_file()]
    for name in names:
        if not name or name.startswith(('tests/', 'installer/', 'upstream/', 'kernel/', 'work/')) \
                or '/tests/' in name:
            continue
        path = TOP / name
        if name.endswith('.uc'):
            yield name, path
        elif path.is_file():
            with open(path, 'rb') as f:
                if f.readline().startswith(b'#!/usr/bin/ucode'):
                    yield name, path


class WholeMatch(unittest.TestCase):
    def test_validations_use_whole(self):
        loose, helpers = {}, []
        for name, path in ucode_sources():
            text = path.read_text(encoding='utf-8')
            if 'function whole(' in text:
                helpers.append(name)
                self.assertIn(HELPER, text, name + ': whole() differs from the shared definition')
            lines = anchored_matches(text)
            if lines and name not in EXEMPT:
                loose[name] = lines
        self.assertEqual(loose, {}, 'anchored match() outside the reviewed exemptions: use whole(), or add the '
                         'file to EXEMPT with the reason a line-wise match cannot let a value through')
        self.assertGreaterEqual(len(helpers), 21)

    def test_exemptions_are_current(self):
        for name, why in EXEMPT.items():
            path = TOP / name
            self.assertTrue(path.is_file(), name)
            self.assertTrue(why)
            self.assertTrue(anchored_matches(path.read_text(encoding='utf-8')),
                            name + ' has no anchored match() left: drop it from EXEMPT')

    def test_scanner(self):
        text = ("if (match(a, /x/) && !match(b, /^[0-9]+$/)) x;\nmatch(`${t}`, /^a,b$/i);\n"
                "match(c, /^[a/]+$/); match(d, re); match(e, /^x/); whole(f, /^y$/);\n")
        self.assertEqual(anchored_matches(text), [1, 2, 3])

    def test_whole_semantics(self):
        cmd = ucode()
        if not cmd:
            self.skipTest('requires ucode (MU300_TEST_UCODE)')
        code = HELPER + r'''
let cases = [ ['123', /^[0-9]+$/, true], ['123\nAT+CFUN=0', /^[0-9]+$/, false], ['abc\n', /^[a-z]+$/, false],
    ['\nabc', /^[a-z]+$/, false], [5, /^[0-9]+$/, true], [null, /^[0-9]*$/, false],
    ['x:1', /^([a-z]+):([0-9])$/, true] ];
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
