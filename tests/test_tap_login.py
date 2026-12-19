"""NFC "tap to approve" logins (docs/design/NFC-TAP-LOGIN.md): mu300-tap-login and mu300-tapshell.

A fake gpioget hands out the field-detect line's levels one call at a time (the last one repeats) and moves a fake
uptime on by a second each call, so a wait's deadline passes in a few calls; a fake mu300-nfc records what the tag is
given and shows what it holds.
"""
import os
import shutil
import re
import unittest

from helpers import BIN, ShellTest

TAP = BIN / 'mu300-tap-login'
TAPSHELL = BIN / 'mu300-tapshell'

GPIOGET = r'''n=$(cat "$STUBLOG/calls" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$STUBLOG/calls"
v=$(sed -n "${n}p" "$STUBLOG/levels"); [ -n "$v" ] || v=$(tail -n1 "$STUBLOG/levels")
u=$(cut -d. -f1 "$STUBLOG/uptime"); echo "$((u + 1)).00 0.00" > "$STUBLOG/uptime"
echo "\"127\"=$v"'''
NFC = r'''echo "$*" >> "$STUBLOG/nfc.log"
case ${1:-} in
  supported) exit 0 ;;
  '') cat "$STUBLOG/tag" ;;
  url) echo "url: $2" > "$STUBLOG/tag" ;;
  wifi) echo "wifi: Home (with its password)" > "$STUBLOG/tag" ;;
  clear) echo empty > "$STUBLOG/tag" ;;
  text) echo "text: $2" > "$STUBLOG/tag" ;;
esac'''


class TapBase(ShellTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'root'
        (self.root / 'etc' / 'mu300').mkdir(parents=True)
        (self.root / 'etc' / 'passwd').write_text('root:x:0:0:root:/root:/bin/ash\ndaemon:*:1:1:daemon:/var:/bin/false\n')
        (self.root / 'etc' / 'shells').write_text('/bin/ash\n/bin/sh\n')
        self.stub('gpioget', GPIOGET)
        self.stub('mu300-nfc', NFC)
        self.stub('mu300-lan-ip', 'echo 192.168.79.1')
        self.stub('mu300-device', 'echo v50')
        self.stub('logger', 'shift 2; echo "$*" >> "$STUBLOG/syslog"')
        self.stub('nap', 'exit 0')

    def env_for(self, **extra):
        base = dict(MU300_SYSROOT=self.root, MU300_BIN=self.stubs, MU300_TAP_RESTORE_DELAY=0, MU300_TAP_GPIOMON=0, MU300_NFC=self.stubs / 'mu300-nfc',
                    MU300_BUSYBOX=self.stubs / 'nap', MU300_TAP_LINE=127, MU300_TAP_CHIP='gpiochip4',
                    MU300_TAP_RUN=self.tmp / 'run', MU300_TAP_UPTIME=self.tmp / 'uptime')
        base.update(extra)
        return base

    def fresh(self, levels, tag='wifi: Home (with its password)'):
        for f in ('calls', 'nfc.log', 'syslog'):
            (self.tmp / f).unlink(missing_ok=True)
        shutil.rmtree(self.tmp / 'run' / 'tap-login.cooldown', ignore_errors=True)
        (self.tmp / 'levels').write_text('\n'.join(levels) + '\n')
        (self.tmp / 'uptime').write_text('100.00 0.00\n')
        (self.tmp / 'tag').write_text(tag + '\n')

    def run_tap(self, shell, *args, **extra):
        return self.script(shell, TAP, *args, **self.env_for(**extra))

    def nfc_log(self):
        p = self.tmp / 'nfc.log'
        return p.read_text().splitlines() if p.exists() else []


class TapLogin(TapBase):
    def test_a_tap_approves_and_the_tag_gets_its_wifi_back(self):
        for shell in self.each_shell():
            self.fresh(['active', 'active', 'inactive', 'active'])
            r = self.run_tap(shell, 'wait', '10', 'ssh 192.168.79.200')
            self.assertEqual(r.returncode, 0, r.stderr)
            # the link for iPhones while it waits, then the Wi-Fi record again
            self.assertEqual(self.nfc_log(), ['supported', '', 'url https://192.168.79.1:9090/', 'wifi'])
            self.assertEqual((self.tmp / 'tag').read_text(), 'wifi: Home (with its password)\n')
            self.assertIn('approved by a tap: ssh 192.168.79.200', (self.tmp / 'syslog').read_text())
            self.assertFalse((self.tmp / 'run' / 'tap-login.lock').exists())

    def test_the_link_is_https_for_iphones(self):
        """an iPhone's background reading shows an https link and ignores an http one (checked on a V50): LuCI's 443
        on OpenWrt, Cockpit's 9090 on Ubuntu"""
        for shell in self.each_shell():
            (self.root / 'etc' / 'openwrt_release').write_text('DISTRIB_ID=OpenWrt\n')
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
            self.assertIn('url https://192.168.79.1/', self.nfc_log())
            (self.root / 'etc' / 'openwrt_release').unlink()
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
            self.assertIn('url https://192.168.79.1:9090/', self.nfc_log())

    def test_after_a_tap_the_record_comes_back_later(self):
        """the phone is still reading the link when the tap is seen: the old record is written back seconds later, in
        the background, and the wait does not wait for it; a wait that timed out puts it back at once"""
        import time
        self.stub('slownap', 'sleep "$2"')
        for shell, detach in [(s, d) for s in self.each_shell() for d in (False, True)]:
            # with setsid (the device): the restore runs in a session of its own, so an SSH session that ends does not
            # take it along; without it, a background job
            if detach:
                self.stub('setsid', 'echo "$*" >> "$STUBLOG/setsid.log"; exec "$@"')
            else:
                (self.stubs / 'setsid').unlink(missing_ok=True)
            self.fresh(['active', 'inactive'])
            r = self.run_tap(shell, 'wait', '5', MU300_TAP_RESTORE_DELAY=2, MU300_BUSYBOX=self.stubs / 'slownap',
                             MU300_TAP_POLL=0)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((self.tmp / 'tag').read_text(), 'url: https://192.168.79.1:9090/\n')
            for _ in range(50):
                if (self.tmp / 'tag').read_text().startswith('wifi'):
                    break
                time.sleep(0.1)
            self.assertEqual((self.tmp / 'tag').read_text(), 'wifi: Home (with its password)\n')
            if detach:
                self.assertIn('_restore 2 wifi', (self.tmp / 'setsid.log').read_text())
                (self.tmp / 'setsid.log').unlink()

    def test_the_edge_comes_from_gpiomon(self):
        """with gpiomon (libgpiod 2 or 1.x) the wait is one falling edge within the window, under timeout; gpiomon that
        cannot watch the line falls back to polling"""
        self.stub('timeout', 'echo "$*" >> "$STUBLOG/timeout.log"; shift; "$@"')
        for shell in self.each_shell():
            for help_text, want in (('--edges --num-events', '-c gpiochip4 -e falling -n 1 127'),
                                    ('--falling-edge --num-events', '--falling-edge --num-events=1 gpiochip4 127')):
                for rc, approved in (('0', 0), ('124', 1)):
                    self.stub('gpiomon', f'[ "$1" = --help ] && {{ echo "{help_text}"; exit 0; }}; '
                                         f'echo "$*" >> "$STUBLOG/gpiomon.log"; exit {rc}')
                    (self.tmp / 'gpiomon.log').unlink(missing_ok=True)
                    (self.tmp / 'timeout.log').unlink(missing_ok=True)
                    self.fresh(['active'])
                    r = self.run_tap(shell, 'wait', '7', MU300_TAP_GPIOMON=1)
                    self.assertEqual(r.returncode, approved, (help_text, rc, r.stderr))
                    self.assertEqual((self.tmp / 'gpiomon.log').read_text(), want + '\n')
                    self.assertTrue((self.tmp / 'timeout.log').read_text().startswith('7 gpiomon'))
                    self.assertFalse((self.tmp / 'calls').exists())   # no polling
            # gpiomon refused the line: polled instead
            self.stub('gpiomon', '[ "$1" = --help ] && { echo "--edges --num-events"; exit 0; }; exit 1')
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'wait', '5', MU300_TAP_GPIOMON=1).returncode, 0)
            self.assertTrue((self.tmp / 'calls').exists())
            (self.stubs / 'gpiomon').unlink()

    def test_a_phone_left_on_the_device_approves_nothing(self):
        for shell in self.each_shell():
            self.fresh(['inactive'])
            r = self.run_tap(shell, 'wait', '5')
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn('no tap within 5s', (self.tmp / 'syslog').read_text())
            self.assertEqual(self.nfc_log()[-1], 'wifi')

    def test_no_tap_times_out(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.run_tap(shell, 'wait', '4').returncode, 1)
            calls = int((self.tmp / 'calls').read_text())
            self.assertLess(calls, 12)   # the deadline ends it: not an endless poll

    def test_what_the_tag_held_comes_back(self):
        for shell in self.each_shell():
            for held, restore in (('url: https://example.org/x', 'url https://example.org/x'),
                                  ('text: hello there', 'text hello there'), ('empty', 'clear')):
                self.fresh(['active', 'inactive'], tag=held)
                self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
                self.assertEqual(self.nfc_log()[-1], restore, held)
                self.assertEqual((self.tmp / 'tag').read_text(), held + '\n')

    def test_a_tag_holding_something_else_is_never_rewritten(self):
        for shell in self.each_shell():
            self.fresh(['active', 'inactive'], tag='other: application/vnd.x')
            self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
            self.assertEqual(self.nfc_log(), ['supported', ''])
            # and TAG=keep leaves every tag alone
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('TAG=keep\n')
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
            self.assertEqual(self.nfc_log(), [])
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()

    def test_one_login_waits_at_a_time(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            lock = self.tmp / 'run' / 'tap-login.lock'
            lock.mkdir(parents=True, exist_ok=True)
            (lock / 'pid').write_text(f'{os.getpid()}\n')   # a live holder
            r = self.run_tap(shell, 'wait', '5', 'ssh 10.0.0.9')
            self.assertEqual(r.returncode, 3)
            self.assertIn('refused (another login is waiting): ssh 10.0.0.9', (self.tmp / 'syslog').read_text())
            self.assertTrue(lock.exists())   # the holder's, untouched
            # a holder that is gone is taken over
            (lock / 'pid').write_text('999999\n')
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'wait', '5').returncode, 0)
            self.assertFalse(lock.exists())

    def test_a_device_without_field_detect(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            self.stub('mu300-device', 'echo f50')
            r = self.script(shell, TAP, 'wait', '5', **{k: v for k, v in self.env_for().items()
                                                         if k not in ('MU300_TAP_LINE', 'MU300_TAP_CHIP')})
            self.assertEqual(r.returncode, 4)
            self.assertIn('no NFC field detect', r.stderr)
            self.stub('mu300-device', 'echo v50')

    def test_enable_and_disable_ssh(self):
        passwd = self.root / 'etc' / 'passwd'
        for shell in self.each_shell():
            (self.root / 'opt' / 'mu300' / 'bin').mkdir(parents=True, exist_ok=True)
            ts = self.root / 'opt' / 'mu300' / 'bin' / 'mu300-tapshell'
            ts.write_text('#!/bin/sh\n'); ts.chmod(0o755)
            # enabling waits for a test tap: none seen, nothing changes
            self.fresh(['active'])
            r = self.run_tap(shell, 'enable', 'ssh')
            self.assertEqual(r.returncode, 1)
            self.assertIn('no tap seen', r.stderr)
            self.assertIn(':/bin/ash\n', passwd.read_text().splitlines(True)[0])
            # with the tap: root's shell is the gate, listed in /etc/shells, the old one kept
            self.fresh(['active', 'inactive'])
            r = self.run_tap(shell, 'enable', 'ssh')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(passwd.read_text().splitlines()[0], 'root:x:0:0:root:/root:/opt/mu300/bin/mu300-tapshell')
            self.assertEqual(passwd.read_text().splitlines()[1], 'daemon:*:1:1:daemon:/var:/bin/false')
            self.assertIn('/opt/mu300/bin/mu300-tapshell\n', (self.root / 'etc' / 'shells').read_text())
            conf = (self.root / 'etc' / 'mu300' / 'tap-login.conf').read_text()
            self.assertIn('SHELL=/bin/ash\n', conf)
            self.assertIn('SSH=1\n', conf)
            self.assertIn('ssh: on', self.run_tap(shell, 'status').stdout)
            # enabling again keeps the shell from before, not the gate
            self.fresh(['active', 'inactive'])
            self.assertEqual(self.run_tap(shell, 'enable', 'ssh').returncode, 0)
            self.assertIn('SHELL=/bin/ash\n', (self.root / 'etc' / 'mu300' / 'tap-login.conf').read_text())
            self.assertEqual((self.root / 'etc' / 'shells').read_text().count('mu300-tapshell'), 1)
            # disable: the old shell back
            r = self.run_tap(shell, 'disable', 'ssh')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(passwd.read_text().splitlines()[0], 'root:x:0:0:root:/root:/bin/ash')
            self.assertIn('ssh: off', self.run_tap(shell, 'status').stdout)

    def code_run(self, shell, feeder, secs='10', **extra):
        """mu300-tap-login code with stdin from FEEDER (sh code run once the code is on the fake tag; $T is the tag)"""
        if not (self.stubs / 'slownap').exists():   # written once (see WebCode.env_for)
            self.stub('slownap', 'sleep "$2"')
        extra.setdefault('MU300_BUSYBOX', self.stubs / 'slownap')   # the window's timer really waits
        env = self.env_for(**extra)
        cmd = (f'T="$STUBLOG/tag"; while ! grep -q -E "(code=|#)[0-9]{{6}}" "$T"; do sleep 0.05; done; {feeder}')
        return self.sh(shell, f'({cmd}) | "$TAPSHELL_SH" "$TAP" code {secs} "ssh 10.0.0.5"',
                       TAPSHELL_SH=shell[0] if len(shell) == 1 else ' '.join(shell), TAP=TAP, **env)

    def test_the_code_approves(self):
        for shell in self.each_shell():
            if len(shell) > 1:
                continue   # "busybox sh" as one word in a pipe: the other shells cover the code path
            (self.root / 'etc' / 'openwrt_release').write_text('DISTRIB_ID=OpenWrt\n')
            self.fresh(['active'])
            r = self.code_run(shell, 'sed -E "s/.*(code=|#)//" "$T"')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('Code from the NFC tag', r.stderr)
            log = self.nfc_log()
            urls = [l for l in log if l.startswith('url ')]
            self.assertEqual(len(urls), 1, log)
            self.assertRegex(urls[0], r'^url https://kaandikec\.com/mu300-linux/login/#[0-9]{6}$')
            code = urls[0][-6:]
            self.assertEqual(log[-1], 'wifi')   # the record back
            syslog = (self.tmp / 'syslog').read_text()
            self.assertIn('approved by the code: ssh 10.0.0.5', syslog)
            self.assertNotIn(code, syslog)       # the code is never logged
            # another site for the page (CODE_URL)
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('CODE_URL=https://example.org/x/?code=\n')
            self.fresh(['active'])
            self.assertEqual(self.code_run(shell, 'sed -E "s/.*(code=|#)//" "$T"').returncode, 0)
            self.assertTrue(any(l.startswith('url https://example.org/x/?code=') for l in self.nfc_log()))
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()
            # a code with spaces as the page shows it ("482 913") counts
            self.fresh(['active'])
            r = self.code_run(shell, 'c=$(sed -E "s/.*(code=|#)//" "$T"); echo "${c%???} ${c#???}"')
            self.assertEqual(r.returncode, 0, r.stderr)
            (self.root / 'etc' / 'openwrt_release').unlink()

    def test_a_wrong_code_three_times_refuses(self):
        for shell in self.each_shell():
            if len(shell) > 1:
                continue
            self.fresh(['active'])
            r = self.code_run(shell, 'echo 000000; echo 111111; echo 222222; sed -E "s/.*(code=|#)//" "$T"')
            # the fourth line would be right, but three tries are all there is (unless one of them was right by chance)
            if r.returncode == 0:
                continue
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stderr.count('Wrong code.'), 3, r.stderr)
            self.assertIn('refused (wrong code or none): ssh 10.0.0.5', (self.tmp / 'syslog').read_text())
            self.assertEqual(self.nfc_log()[-1], 'wifi')

    def test_the_code_dies_with_the_window(self):
        import time
        self.stub('slownap', 'sleep "$2"')
        for shell in self.each_shell():
            if len(shell) > 1:
                continue
            self.fresh(['active'])
            t = time.time()
            r = self.code_run(shell, 'sleep 6', secs='1', MU300_BUSYBOX=self.stubs / 'slownap')
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn('no code within 1s', (self.tmp / 'syslog').read_text())
            self.assertEqual(self.nfc_log()[-1], 'wifi')
            self.assertFalse((self.tmp / 'run' / 'tap-login.lock').exists())

    def test_a_login_without_a_tap_holds_the_next_ones_off(self):
        """after a wait without approval new ones are refused for 60 s, then 120 s, ... (1 h at most), so a login
        cannot be kept waiting round the clock for the owner's next tap; an approval resets it"""
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh 10.0.0.66').returncode, 1)
            cool = self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.66'
            until, n = cool.read_text().split()
            self.assertEqual(n, '1')
            self.assertEqual(int(until), 100 + 3 + 60)   # from the end of the 3 s window (fresh() puts the clock at 100)
            now = int((self.tmp / 'uptime').read_text().split('.')[0])
            # within it: refused at once, the tag untouched, said in the log
            for f in ('calls', 'nfc.log', 'syslog'):   # not fresh(): that clears the cooldown too
                (self.tmp / f).unlink(missing_ok=True)
            (self.tmp / 'levels').write_text('active\ninactive\n')
            (self.tmp / 'uptime').write_text(f'{now + 10}.00 0.00\n')
            r = self.run_tap(shell, 'wait', '5', 'ssh 10.0.0.66')
            self.assertEqual(r.returncode, 3)
            self.assertIn('too soon', r.stderr)
            self.assertEqual(self.nfc_log(), [])
            self.assertIn('refused (too soon after a login without a tap): ssh 10.0.0.66', (self.tmp / 'syslog').read_text())
            # after it, another one without a tap doubles it; a tap afterwards clears it
            (self.tmp / 'uptime').write_text(f'{int(until) + 1}.00 0.00\n')
            (self.tmp / 'levels').write_text('active\n'); (self.tmp / 'calls').unlink(missing_ok=True)
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh 10.0.0.66', MU300_TAP_UPTIME=self.tmp / 'uptime').returncode, 1)
            until2, n2 = cool.read_text().split()
            self.assertEqual(n2, '2')
            self.assertEqual(int(until2), int(until) + 1 + 3 + 120)
            (self.tmp / 'uptime').write_text(f'{int(until2) + 1}.00 0.00\n')
            (self.tmp / 'levels').write_text('active\ninactive\n'); (self.tmp / 'calls').unlink(missing_ok=True)
            self.assertEqual(self.run_tap(shell, 'wait', '5', 'ssh 10.0.0.66').returncode, 0)
            self.assertFalse(cool.exists())
            # the cap is an hour
            cool.write_text('0 9\n')
            (self.tmp / 'levels').write_text('active\n'); (self.tmp / 'calls').unlink(missing_ok=True)
            start3 = int((self.tmp / 'uptime').read_text().split('.')[0])
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh 10.0.0.66').returncode, 1)
            until3, _ = cool.read_text().split()
            self.assertEqual(int(until3), start3 + 3 + 3600)
            cool.unlink()

    def test_one_address_does_not_hold_the_others_off(self):
        """the cooldown is per address: a script trying again and again from one address (V50, 2026-12-08: key logins
        that nobody tapped) does not lock the owner out at another; three addresses held off hold every login off"""
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh 10.0.0.66').returncode, 1)
            # another address waits for its tap as usual and is approved
            (self.tmp / 'levels').write_text('active\ninactive\n'); (self.tmp / 'calls').unlink(missing_ok=True)
            self.assertEqual(self.run_tap(shell, 'wait', '5', 'luci /admin from 10.0.0.5').returncode, 0)
            self.assertTrue((self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.66').exists())   # not cleared by it
            r = self.run_tap(shell, 'status')
            self.assertIn('cooldown: logins from 10.0.0.66 refused until uptime', r.stdout)
            # rotating addresses: at the third held off, all are
            for a in ('10.0.0.67', '10.0.0.68'):
                (self.tmp / 'levels').write_text('active\n'); (self.tmp / 'calls').unlink(missing_ok=True)
                self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh ' + a).returncode, 1)
            r = self.run_tap(shell, 'wait', '5', 'ssh 10.0.0.5')
            self.assertEqual(r.returncode, 3)
            self.assertIn('too soon', r.stderr)
            allc = self.tmp / 'run' / 'tap-login.cooldown' / 'all'
            until, n = allc.read_text().split()
            self.assertEqual(n, '1')
            self.assertIn('cooldown: logins from everywhere', self.run_tap(shell, 'status').stdout)
            # it grows: the next address after it ends doubles it, though that address is new
            (self.tmp / 'uptime').write_text(f'{int(until) + 1}.00 0.00\n')
            (self.tmp / 'levels').write_text('active\n'); (self.tmp / 'calls').unlink(missing_ok=True)
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh 10.0.0.69').returncode, 1)
            until2, n2 = allc.read_text().split()
            self.assertEqual(n2, '2')
            self.assertEqual(int(until2), int(until) + 1 + 3 + 120)
            # an IPv6 address is a file name too
            self.fresh(['active'])
            self.assertEqual(self.run_tap(shell, 'wait', '3', 'ssh fe80::1').returncode, 1)
            self.assertTrue((self.tmp / 'run' / 'tap-login.cooldown' / 'fe80__1').exists())

    def test_a_wait_cut_short_counts_as_not_approved(self):
        """a dropped SSH session (SIGHUP) or a kill ends the wait: the cooldown is there anyway, so someone with the
        password cannot skip it by hanging up and dialling again"""
        import signal, subprocess, time
        self.stub('slownap', 'sleep "$2"')
        for shell in self.each_shell():
            for sig in (signal.SIGHUP, signal.SIGTERM):
                self.fresh(['active'])
                (self.tmp / 'uptime').write_text('100.00 0.00\n')
                env = self.env(**self.env_for(MU300_BUSYBOX=self.stubs / 'slownap', MU300_TAP_POLL=1,
                                              MU300_TAP_UPTIME=self.tmp / 'fixed-uptime'))
                (self.tmp / 'fixed-uptime').write_text('100.00 0.00\n')   # the deadline never comes by itself
                p = subprocess.Popen(shell + [str(TAP), 'wait', '30', 'ssh 10.0.0.7'], env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(50):
                    if (self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.7').exists():
                        break
                    time.sleep(0.1)
                p.send_signal(sig)
                p.wait(timeout=10)
                self.assertNotEqual(p.returncode, 0)
                self.assertTrue((self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.7').exists(), sig)
                self.assertFalse((self.tmp / 'run' / 'tap-login.lock').exists(), sig)

    def test_usage(self):
        for shell in self.each_shell():
            self.assertEqual(self.run_tap(shell, 'wait', 'x').returncode, 2)
            self.assertEqual(self.run_tap(shell, 'enable', 'bluetooth').returncode, 2)
            self.assertEqual(self.run_tap(shell, 'nonsense').returncode, 2)


class WebGate(TapBase):
    """enable web: WEB=1 and rpcd's ACL without session.login for unauthenticated /ubus callers (so LuCI's page, which
    asks for the tap, is the only way in); apply puts the ACL as the setting says (an update brings the image's back)"""

    STOCK_ACL = ('{\n\t"unauthenticated": {\n\t\t"description": "Access controls for unauthenticated requests",\n'
                 '\t\t"read": {\n\t\t\t"ubus": {\n\t\t\t\t"session": [\n\t\t\t\t\t"access",\n\t\t\t\t\t"login"\n'
                 '\t\t\t\t]\n\t\t\t}\n\t\t}\n\t}\n}\n')

    def setUp(self):
        super().setUp()
        (self.root / 'usr' / 'share' / 'rpcd' / 'acl.d').mkdir(parents=True)
        (self.root / 'usr' / 'share' / 'ucode' / 'luci').mkdir(parents=True)
        (self.root / 'etc' / 'openwrt_release').write_text('DISTRIB_ID=OpenWrt\n')
        self.acl = self.root / 'usr' / 'share' / 'rpcd' / 'acl.d' / 'unauthenticated.json'
        self.disp = self.root / 'usr' / 'share' / 'ucode' / 'luci' / 'dispatcher.uc'

    def session_methods(self):
        import json
        return json.loads(self.acl.read_text())['unauthenticated']['read']['ubus']['session']

    def test_enable_and_disable_web(self):
        for shell in self.each_shell():
            self.acl.write_text(self.STOCK_ACL)
            self.disp.write_text('function session_setup() {}\n')   # a LuCI without the gate
            self.fresh(['active', 'inactive'])
            r = self.run_tap(shell, 'enable', 'web')
            self.assertEqual(r.returncode, 1)
            self.assertIn('no tap gate', r.stderr)
            self.disp.write_text('function mu300_tap_on() {}\n')
            self.fresh(['active'])
            r = self.run_tap(shell, 'enable', 'web')                  # the test tap is required
            self.assertEqual(r.returncode, 1)
            self.assertEqual(self.session_methods(), ['access', 'login'])
            self.fresh(['active', 'inactive'])
            r = self.run_tap(shell, 'enable', 'web')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.session_methods(), ['access'])
            self.assertIn('WEB=1\n', (self.root / 'etc' / 'mu300' / 'tap-login.conf').read_text())
            self.assertIn('web: on', self.run_tap(shell, 'status').stdout)
            r = self.run_tap(shell, 'disable', 'web')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.session_methods(), ['access', 'login'])
            self.assertIn('web: off', self.run_tap(shell, 'status').stdout)
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()

    def test_enable_is_no_login_for_the_cooldown(self):
        """a refused login leaves a cooldown; enabling from a session that is logged in already neither waits for it
        nor adds to it (LuCI's enable failed as "no tap was seen" after one)"""
        for shell in self.each_shell():
            self.acl.write_text(self.STOCK_ACL)
            self.disp.write_text('function mu300_tap_on() {}\n')
            self.fresh(['active', 'inactive'])
            cool = self.tmp / 'run' / 'tap-login.cooldown' / 'local'
            cool.parent.mkdir(parents=True, exist_ok=True)
            cool.write_text('9999 3\n')
            r = self.run_tap(shell, 'enable', 'web')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(cool.read_text(), '9999 3\n')          # logins still wait as before
            r = self.run_tap(shell, 'wait', '5', 'ssh x')
            self.assertEqual(r.returncode, 3)
            self.run_tap(shell, 'disable', 'web')
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()

    def test_turning_off_answers_before_rpcd_reloads(self):
        """off from LuCI runs under rpcd: reloading it at once lost the answer (the button turned for ever); on reloads
        at once, so no session.login is open a second longer than the setting says"""
        src = TAP.read_text()
        apply = src[src.index('cmd_apply() {'):]
        apply = apply[:apply.index('\n}\n')]
        self.assertIn('acl_write nologin && rpcd_reload\n', apply)
        self.assertIn('acl_write login && rpcd_reload_later\n', apply)
        later = src[src.index('rpcd_reload_later() {'):]
        self.assertIn("setsid sh -c 'sleep 1; /etc/init.d/rpcd reload'", later[:later.index('\n}\n')])

    def test_a_job_that_died_is_no_running_job(self):
        import json
        for shell in self.each_shell():
            job = self.tmp / 'run' / 'tap-login.job'
            job.parent.mkdir(parents=True, exist_ok=True)
            job.write_text('running\n999999\n')                      # no such process
            st = json.loads(self.run_tap(shell, 'status-json').stdout)
            self.assertEqual(st['job'], 'failed')
            self.assertEqual(st['job_message'], 'the enable stopped before it ended')
            job.write_text('failed\n4242\nmu300-tap-login: no tap seen: web logins are not gated\n')
            st = json.loads(self.run_tap(shell, 'status-json').stdout)
            self.assertEqual(st['job_message'], 'mu300-tap-login: no tap seen: web logins are not gated')
            job.unlink()

    def test_status_says_when_the_gate_is_not_in_force(self):
        for shell in self.each_shell():
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('WEB=1\n')
            self.acl.write_text(self.STOCK_ACL)
            self.disp.write_text('function session_setup() {}\n')   # a LuCI upgrade replaced the patched one
            r = self.run_tap(shell, 'status')
            self.assertIn('NOT IN FORCE', r.stdout)
            r = self.run_tap(shell, 'apply')
            self.assertIn('WARNING', r.stderr)
            self.assertIn("LuCI's dispatcher has no tap gate", (self.tmp / 'syslog').read_text())
            self.disp.write_text('function mu300_tap_on() {}\n')
            self.acl.write_text(self.STOCK_ACL)
            self.assertIn('/ubus session.login is open', self.run_tap(shell, 'status').stdout)
            self.run_tap(shell, 'apply')
            self.assertIn('web: on\n', self.run_tap(shell, 'status').stdout)
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()

    def test_apply_after_an_update(self):
        for shell in self.each_shell():
            # the update brought the image's ACL back while WEB=1: apply closes it again; with WEB=0 it is left alone
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('WEB=1\n')
            self.acl.write_text(self.STOCK_ACL)
            self.assertEqual(self.run_tap(shell, 'apply').returncode, 0)
            self.assertEqual(self.session_methods(), ['access'])
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('WEB=0\n')
            self.acl.write_text(self.STOCK_ACL)
            self.assertEqual(self.run_tap(shell, 'apply').returncode, 0)
            self.assertEqual(self.acl.read_text(), self.STOCK_ACL)    # untouched
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').unlink()
            self.assertEqual(self.run_tap(shell, 'apply').returncode, 0)
            self.assertEqual(self.acl.read_text(), self.STOCK_ACL)


class WebCode(TapBase):
    """LuCI's code mode: code-start puts a code on the tag for a pending login and keeps only its hash; code-check
    takes it once (3 tries, until the deadline); the tag gets its record back either way"""

    SID = '0123456789abcdef0123456789abcdef'

    def env_for(self, **extra):
        # the deadline's process really waits (the fake nap of the other tests ends at once, and so the login with it).
        # Written once: rewriting it while an earlier run's timer reads it cut that read short and ended a login early
        if not (self.stubs / 'slownap').exists():
            self.stub('slownap', 'sleep "$2"')
        extra.setdefault('MU300_BUSYBOX', self.stubs / 'slownap')
        return super().env_for(**extra)

    def start(self, shell, sid=None, **extra):
        return self.run_tap(shell, 'code-start', sid or self.SID, '', 'luci / from 10.0.0.9', **extra)

    def pending(self, sid=None):
        return self.tmp / 'run' / 'tap-web' / (sid or self.SID)

    def code(self):
        url = [l for l in self.nfc_log() if l.startswith('url ')][-1]
        return url[-6:]

    def test_the_right_code_once(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            r = self.start(shell)
            self.assertEqual(r.returncode, 0, r.stderr)
            code = self.code()
            self.assertRegex(code, r'^[0-9]{6}$')
            self.assertNotIn(code, self.pending().read_text())          # only its hash is kept
            self.assertNotIn(code, (self.tmp / 'syslog').read_text())
            self.assertEqual(oct(self.pending().parent.stat().st_mode & 0o777), '0o700')
            self.assertEqual(self.run_tap(shell, 'code-check', self.SID, '000000' if code != '000000' else '111111').returncode, 1)
            r = self.run_tap(shell, 'code-check', self.SID, code[:3] + ' ' + code[3:])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(self.pending().exists())
            self.assertEqual(self.nfc_log()[-1], 'wifi')                # the record back
            self.assertFalse((self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.9').exists())
            # used: a second check finds nothing
            self.assertEqual(self.run_tap(shell, 'code-check', self.SID, code).returncode, 2)

    def test_three_wrong_codes_end_it(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.start(shell).returncode, 0)
            code = self.code()
            wrong = '000000' if code != '000000' else '111111'
            self.assertEqual([self.run_tap(shell, 'code-check', self.SID, wrong).returncode for _ in range(3)], [1, 1, 2])
            self.assertFalse(self.pending().exists())
            self.assertEqual(self.run_tap(shell, 'code-check', self.SID, code).returncode, 2)
            self.assertEqual(self.nfc_log()[-1], 'wifi')
            self.assertTrue((self.tmp / 'run' / 'tap-login.cooldown' / '10.0.0.9').exists())   # not approved: the next ones wait

    def test_the_deadline(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.start(shell).returncode, 0)
            code = self.code()
            (self.tmp / 'uptime').write_text('1000.00 0.00\n')          # long past the 60 s
            self.assertEqual(self.run_tap(shell, 'code-check', self.SID, code).returncode, 2)
            self.assertFalse(self.pending().exists())

    def test_a_reload_replaces_its_own_pending_login(self):
        """a second login from the same address drops the first one's code (no cooldown for that); one from another
        address is refused while the first is pending"""
        for shell in self.each_shell():
            self.fresh(['active'])
            a1 = 'a' * 32
            self.assertEqual(self.run_tap(shell, 'code-start', a1, '', 'luci / from 10.0.0.9').returncode, 0)
            first = self.code()
            self.assertEqual(self.run_tap(shell, 'code-start', 'b' * 32, '', 'luci / from 10.0.0.66').returncode, 3)
            r = self.run_tap(shell, 'code-start', self.SID, '', 'luci / from 10.0.0.9')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(self.pending(a1).exists())
            self.assertEqual(self.run_tap(shell, 'code-check', a1, first).returncode, 2)
            r = self.run_tap(shell, 'code-check', self.SID, self.code())
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_code_on_this_device_or_the_internet(self):
        """CODE_SITE=local (or code-renew ID local) puts the device's own page on the tag; code-renew gives a new code,
        the old one is dead"""
        conf = self.root / 'etc' / 'mu300' / 'tap-login.conf'
        for shell in self.each_shell():
            conf.write_text('CODE_SITE=local\n')
            self.fresh(['active'])
            self.assertEqual(self.start(shell).returncode, 0)
            url = [l for l in self.nfc_log() if l.startswith('url ')][-1]
            self.assertRegex(url, r'^url https://192\.168\.79\.1/mu300-tap\.html#[0-9]{6}$')
            old = self.code()
            self.assertEqual(self.run_tap(shell, 'code-renew', self.SID, 'external').returncode, 0)
            url = [l for l in self.nfc_log() if l.startswith('url ')][-1]
            self.assertRegex(url, r'^url https://kaandikec\.com/mu300-linux/login/#[0-9]{6}$')
            new = self.code()
            if new != old:
                self.assertEqual(self.run_tap(shell, 'code-check', self.SID, old).returncode, 1)
            self.assertEqual(self.run_tap(shell, 'code-check', self.SID, new).returncode, 0)
            # renewing what is not pending, or a bad site
            self.assertEqual(self.run_tap(shell, 'code-renew', self.SID, 'local').returncode, 2)
            self.assertEqual(self.run_tap(shell, 'code-renew', self.SID, 'elsewhere').returncode, 2)
            conf.unlink()

    def test_one_pending_login_and_bad_ids(self):
        for shell in self.each_shell():
            self.fresh(['active'])
            self.assertEqual(self.start(shell).returncode, 0)
            other = 'f' * 32
            r = self.run_tap(shell, 'code-start', other, '', 'luci / from 10.0.0.77')   # another address
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertFalse(self.pending(other).exists())
            for bad in ('../../etc/passwd', 'ABCDEF0123456789ABCDEF0123456789', '0' * 31, ''):
                self.assertEqual(self.run_tap(shell, 'code-start', bad).returncode, 2, bad)
                self.assertEqual(self.run_tap(shell, 'code-check', bad, '123456').returncode, 2, bad)
            self.pending().unlink()


def totp(key_hex, t):
    """RFC 6238: HMAC-SHA1, 30 s steps, 6 digits (the reference the shell is checked against)"""
    import hashlib, hmac, struct
    mac = hmac.new(bytes.fromhex(key_hex), struct.pack('>Q', t // 30), hashlib.sha1).digest()
    o = mac[-1] & 15
    return '%06d' % ((struct.unpack('>I', mac[o:o + 4])[0] & 0x7fffffff) % 1000000)


class Totp(TapBase):
    """MODE=totp: a 2FA code of an authenticator app, no NFC (an F50 too)"""

    KEY = '3132333435363738393031323334353637383930'   # RFC 6238's "12345678901234567890"

    def setUp(self):
        super().setUp()
        (self.root / 'proc' / 'sys' / 'kernel').mkdir(parents=True)
        (self.root / 'proc' / 'sys' / 'kernel' / 'hostname').write_text('mu300\n')
        self.secret = self.root / 'etc' / 'mu300' / 'totp'
        self.conf = self.root / 'etc' / 'mu300' / 'tap-login.conf'

    def env_for(self, **extra):
        # the pending login's deadline really waits (see WebCode.env_for)
        if not (self.stubs / 'slownap').exists():
            self.stub('slownap', 'sleep "$2"')
        extra.setdefault('MU300_BUSYBOX', self.stubs / 'slownap')
        return super().env_for(**extra)

    def key(self):
        self.secret.write_text(f'SECRET={self.KEY}\n')
        (self.root / 'etc' / 'mu300' / 'totp.last').unlink(missing_ok=True)

    def test_rfc_6238_and_one_use(self):
        for shell in self.each_shell():
            for t, want in ((59, '287082'), (1111111109, '081804'), (1111111111, '050471'), (1234567890, '005924'),
                            (2000000000, '279037'), (20000000000, '353130')):
                self.key()
                self.assertEqual(totp(self.KEY, t), want)
                self.assertEqual(self.run_tap(shell, 'totp-check', want, MU300_TAP_TIME=t).returncode, 0, t)
                self.assertEqual(self.run_tap(shell, 'totp-check', want, MU300_TAP_TIME=t).returncode, 1, t)  # used
            self.key()
            # a step either side, not two
            self.assertEqual(self.run_tap(shell, 'totp-check', totp(self.KEY, 1000), MU300_TAP_TIME=1030).returncode, 0)
            self.key()
            self.assertEqual(self.run_tap(shell, 'totp-check', totp(self.KEY, 1000), MU300_TAP_TIME=1090).returncode, 1)
            self.assertEqual(self.run_tap(shell, 'totp-check', 'abc', MU300_TAP_TIME=1090).returncode, 1)

    def test_new_and_show(self):
        import re
        for shell in self.each_shell():
            self.secret.unlink(missing_ok=True)
            r = self.run_tap(shell, 'totp-new')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(r.stdout.strip(), r'^otpauth://totp/MU300:root@mu300\?secret=[A-Z2-7]{32}&issuer=MU300&algorithm=SHA1&digits=6&period=30$')
            self.assertEqual(oct(self.secret.stat().st_mode & 0o777), '0o600')
            self.assertEqual(self.run_tap(shell, 'totp-new').returncode, 1)            # not over an existing one
            self.assertEqual(self.run_tap(shell, 'totp-show').stdout, r.stdout)
            self.assertNotEqual(self.run_tap(shell, 'totp-new', '--force').stdout, r.stdout)
            # the link carries the secret the check uses
            self.key()
            self.assertIn('secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&', self.run_tap(shell, 'totp-show').stdout)

    def test_luci_pending_login_with_the_app_code(self):
        sid = '0123456789abcdef0123456789abcdef'
        for shell in self.each_shell():
            self.conf.write_text('WEB=1\nMODE=totp\n')
            self.key()
            self.fresh(['active'])
            self.stub('mu300-nfc', 'echo "$*" >> "$STUBLOG/nfc.log"; exit 1')    # no tag on this device
            r = self.run_tap(shell, 'code-start', sid, '', 'luci / from 10.0.0.9', MU300_TAP_TIME=6000)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.nfc_log(), [])                                 # nothing onto a tag
            self.assertEqual(self.run_tap(shell, 'code-check', sid, '000000', MU300_TAP_TIME=6000).returncode,
                             0 if totp(self.KEY, 6000) == '000000' else 1)
            r = self.run_tap(shell, 'code-check', sid, totp(self.KEY, 6000), MU300_TAP_TIME=6000)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.run_tap(shell, 'code-renew', sid, 'local').returncode, 2)
            self.stub('mu300-nfc', NFC)
            self.conf.unlink()

    def test_enable_needs_a_code_of_the_app(self):
        passwd = self.root / 'etc' / 'passwd'
        for shell in self.each_shell():
            (self.root / 'opt' / 'mu300' / 'bin').mkdir(parents=True, exist_ok=True)
            ts = self.root / 'opt' / 'mu300' / 'bin' / 'mu300-tapshell'
            ts.write_text('#!/bin/sh\n'); ts.chmod(0o755)
            self.conf.write_text('MODE=totp\n')
            self.secret.unlink(missing_ok=True)
            self.assertEqual(self.run_tap(shell, 'enable', 'ssh').returncode, 4)     # no secret yet
            self.key()
            r = self.script(shell, TAP, 'enable', 'ssh', stdin='123456\n' if totp(self.KEY, 6000) != '123456' else '654321\n',
                            **self.env_for(MU300_TAP_TIME=6000, MU300_TAP_LINE=''))
            self.assertEqual(r.returncode, 1)
            self.assertIn(':/bin/ash\n', passwd.read_text().splitlines(True)[0])
            r = self.script(shell, TAP, 'enable', 'ssh', stdin=totp(self.KEY, 6000) + '\n',
                            **self.env_for(MU300_TAP_TIME=6000, MU300_TAP_LINE=''))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('/opt/mu300/bin/mu300-tapshell', passwd.read_text().splitlines()[0])
            self.assertEqual(self.run_tap(shell, 'disable', 'ssh').returncode, 0)
            self.conf.unlink()

    def test_the_ssh_prompt(self):
        for shell in self.each_shell():
            self.conf.write_text('MODE=totp\n')
            self.key()
            self.fresh(['active'])
            r = self.script(shell, TAP, 'code', '60', 'ssh 10.0.0.5', stdin='111111\n' + totp(self.KEY, 6000) + '\n',
                            **self.env_for(MU300_TAP_TIME=6000, MU300_BUSYBOX=self.stubs / 'slownap'))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('2FA code from your authenticator app', r.stderr)
            self.assertIn('approved by the 2FA code: ssh 10.0.0.5', (self.tmp / 'syslog').read_text())
            self.conf.unlink()


class WebGateBuild(unittest.TestCase):
    """the dispatcher patch and where the build applies it"""

    def test_the_patch(self):
        from helpers import TOP
        patch = (TOP / 'openwrt' / 'patches' / 'luci-dispatcher-tap-login.patch').read_text()
        self.assertIn('+++ b/usr/share/ucode/luci/dispatcher.uc', patch)
        # the session is destroyed and no token set when the tap does not come; the tool is called without a shell
        self.assertIn("+\tif (type(login?.ubus_rpc_session) == 'string' && !mu300_tap(path)) {", patch)
        self.assertIn('+\t\tubus.call("session", "destroy", { ubus_rpc_session: login.ubus_rpc_session });', patch)
        self.assertIn("+\treturn system([ '/opt/mu300/bin/mu300-tap-login', 'wait', '',", patch)
        # code mode: the grants kept aside and revoked before the session id reaches the browser, given back on the code
        self.assertIn("+\t\t\tubus.call(\"session\", \"revoke\", { ubus_rpc_session: sid, scope });", patch)
        self.assertIn("+\tlet rc = system([ '/opt/mu300/bin/mu300-tap-login', 'code-check', sid, `${code ?? ''}` ]);", patch)
        self.assertIn('+\t\tubus.call("session", "grant", { ubus_rpc_session: sid, scope, objects: list });', patch)
        self.assertIn("+\tif (type(sid) != 'string' || !mu300_whole(sid, /^[0-9a-f]{32}$/))", patch)
        # the code page's choice of site: a new code through code-renew, only local or external
        self.assertIn("+\tif (site == 'local' || site == 'external') {", patch)
        self.assertIn("+\t\tif (system([ '/opt/mu300/bin/mu300-tap-login', 'code-renew', sid, site ]) == 0)", patch)
        page = (TOP / 'openwrt' / 'overlay' / 'www' / 'mu300-tap.html').read_text()
        # the site's page, with its Chinese as \\u escapes (no CJK outside the catalogs, tools/luci-i18n.py)
        site = (TOP / 'site' / 'login' / 'index.html').read_text()
        unescaped = re.sub(r'\\u([0-9a-f]{4})', lambda m: chr(int(m.group(1), 16)), page)
        self.assertEqual(unescaped.split('<html', 1)[1], site.split('<html', 1)[1])
        # the login page's hint, after the theme's page
        self.assertIn('+\t\t\t\t\t\t\tmu300_tap_hint();', patch)
        build = (TOP / 'openwrt' / 'build-rootfs.sh').read_text()
        self.assertIn('-v "$TAPPATCH":/in/luci-dispatcher-tap-login.patch:ro', build)
        apply = 'patch --batch --fuzz=0 -d $R -p1 -i /in/luci-dispatcher-tap-login.patch'
        self.assertIn(apply, build)
        self.assertLess(build.index(apply), build.index('apk del patch'))
        self.assertIn('mu300-user-packages mu300-tap-login mu300-adbd; do', build)
        init = (TOP / 'openwrt' / 'overlay' / 'etc' / 'init.d' / 'mu300-tap-login').read_text()
        self.assertIn('START=11', init)   # before rpcd (12): the ACL in force when it reads it


class TapShell(ShellTest):
    """mu300-tapshell: an SSH session waits for the tap, anything else goes straight to the shell root had."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'root'
        (self.root / 'etc' / 'mu300').mkdir(parents=True)
        self.real = self.stubs / 'realsh'
        self.real.write_text('#!/bin/sh\necho "real $*"\n')
        self.real.chmod(0o755)
        (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text(f'SSH=1\nSHELL={self.real}\n')

    def run_shell(self, shell, rc, *args, ssh=True):
        self.stub('mu300-tap-login', f'echo "$*" >> "$STUBLOG/tap.log"; [ "$1" = status ] && echo "window: 30 s"; '
                                     f'[ "$1" = wait ] && exit {rc}; exit 0')
        env = dict(MU300_SYSROOT=self.root, MU300_BIN=self.stubs)
        if ssh:
            env['SSH_CONNECTION'] = '192.168.79.200 51234 192.168.79.1 22'
        return self.script(shell, TAPSHELL, *args, stdin='', **env)

    def test_an_ssh_session_needs_the_tap(self):
        for shell in self.each_shell():
            (self.tmp / 'tap.log').unlink(missing_ok=True)
            r = self.run_shell(shell, 0, '-c', 'uptime')
            self.assertEqual((r.returncode, r.stdout), (0, 'real -c uptime\n'), r.stderr)
            self.assertIn('wait  ssh 192.168.79.200', (self.tmp / 'tap.log').read_text())
            for rc, why in ((1, 'no tap'), (3, 'another login is waiting'), (4, 'cannot tell a tap')):
                r = self.run_shell(shell, rc, '-c', 'uptime')
                self.assertEqual((r.returncode, r.stdout), (1, ''))
                self.assertIn(why, r.stderr)

    def test_not_an_ssh_session_is_never_gated(self):
        for shell in self.each_shell():
            (self.tmp / 'tap.log').unlink(missing_ok=True)
            r = self.run_shell(shell, 1, '-c', 'id', ssh=False)
            self.assertEqual((r.returncode, r.stdout), (0, 'real -c id\n'))
            self.assertFalse((self.tmp / 'tap.log').exists())

    def test_a_broken_setting_falls_back_to_a_real_shell(self):
        for shell in self.each_shell():
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text('SHELL=/opt/mu300/bin/mu300-tapshell\n')
            r = self.run_shell(shell, 0, '-c', 'echo ok', ssh=False)
            self.assertEqual((r.returncode, r.stdout), (0, 'ok\n'))   # /bin/ash or /bin/sh, never itself
            (self.root / 'etc' / 'mu300' / 'tap-login.conf').write_text(f'SSH=1\nSHELL={self.real}\n')


if __name__ == '__main__':
    unittest.main()
