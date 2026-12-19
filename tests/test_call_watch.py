"""mu300-call-watch (openwrt-luci): the call notices of the SMS forwarding. It reads AT+CLCC through mu300-at and
tells mu300-sms-forward "call ring|missed|ended", the number on stdin. Here mu300-at and the forwarder are stubs."""
import os, subprocess, unittest
from helpers import ShellTest, TOP

WATCH = TOP / 'openwrt' / 'luci-overlay' / 'opt' / 'mu300' / 'bin' / 'mu300-call-watch'
INITD = TOP / 'openwrt' / 'luci-overlay' / 'etc' / 'init.d' / 'mu300-call-watch'
BUILD = TOP / 'openwrt' / 'build-rootfs.sh'


class CallWatch(ShellTest):
    def setUp(self):
        super().setUp()
        self.atdir = self.tmp / 'at'
        self.atdir.mkdir()
        os.mkfifo(self.atdir / 'cmd')
        # mu300-at: the command and its arguments to at-argv.log, the reply from the file "reply" (exit 1 if none)
        self.stub('mu300-at', 'printf "%s\\n" "$*" >> "$STUBLOG/at-argv.log"; '
                              '[ -f "$STUBLOG/reply" ] || exit 1; cat "$STUBLOG/reply"')
        # the forwarder: "EVENT NUMBER" per call, the number read from stdin
        self.stub('fwd', 'IFS= read -r n; printf "%s %s|%s\\n" "$1" "$2" "$n" >> "$STUBLOG/fwd.log"')
        self.conf = self.tmp / 'sms-forward.conf'

    def run_steps(self, shell, replies, conf='enabled=1\ncalls=1\n', atdir=None):
        """Feed each reply (None: mu300-at fails) to calls_now + step, as the loop does; the forwarder's calls."""
        self.conf.write_text(conf)
        script = [f'MU300_CALL_WATCH_LIB=1 . "{WATCH}"']
        for i, r in enumerate(replies):
            f = self.tmp / f'reply.{i}'
            if r is not None:
                f.write_text(r)
                script.append(f'cp "{f}" "$STUBLOG/reply"')
            else:
                script.append('rm -f "$STUBLOG/reply"')
            script.append('if wanted && now=$(calls_now); then step "$now"; fi')
        script.append('wait')                   # the notices go in the background
        log = self.tmp / 'fwd.log'
        if log.exists():
            log.unlink()
        r = self.run_inline(shell, '\n'.join(script), atdir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return log.read_text().splitlines() if log.exists() else []

    def run_inline(self, shell, src, atdir=None):
        env = self.env(MU300_FWD_CONF=self.conf, MU300_FWD_BIN=self.stubs / 'fwd',
                       MU300_AT_BIN=self.stubs / 'mu300-at', MU300_AT_DIR=atdir or self.atdir)
        return subprocess.run(shell + ['-c', src], capture_output=True, text=True, env=env, timeout=60)

    RING = '+CLCC: 1,1,4,0,0,"+905301234567",145\nOK\n'
    TALK = '+CLCC: 1,1,0,0,0,"+905301234567",145\nOK\n'
    NONE = 'OK\n'

    def test_ring_then_missed(self):
        for shell in self.each_shell():
            self.assertEqual(self.run_steps(shell, [self.NONE, self.RING, self.RING, self.NONE, self.NONE]),
                             ['call ring|+905301234567', 'call missed|+905301234567'])

    def test_answered_then_ended(self):
        for shell in self.each_shell():
            self.assertEqual(self.run_steps(shell, [self.RING, self.TALK, self.TALK, self.NONE]),
                             ['call ring|+905301234567', 'call ended|+905301234567'])

    def test_a_failed_answer_is_not_a_missed_call(self):
        for shell in self.each_shell():
            self.assertEqual(self.run_steps(shell, [self.RING, None, 'ERROR\n', '+CME ERROR: 3\n', self.RING]),
                             ['call ring|+905301234567'])

    def test_outgoing_calls_do_not_count(self):
        for shell in self.each_shell():
            out = '+CLCC: 1,0,3,0,0,"+905301234567",145\nOK\n'
            self.assertEqual(self.run_steps(shell, [out, self.NONE]), [])

    def test_a_waiting_call_during_a_call(self):
        both = '+CLCC: 1,1,0,0,0,"+905301234567",145\n+CLCC: 2,1,5,0,0,"+905559998877",145\nOK\n'
        for shell in self.each_shell():
            self.assertEqual(self.run_steps(shell, [self.TALK, both]), ['call ring|+905559998877'])

    def test_ucs2_and_odd_numbers(self):
        ucs2 = '+CLCC: 1,1,4,0,0,"002B003900300035003300300031",145\nOK\n'
        hidden = '+CLCC: 1,1,4,0,0,"",128\nOK\n'
        short = '+CLCC: 1,1,4,0,0\nOK\n'
        evil = '+CLCC: 1,1,4,0,0,"+90$(reboot);x",145\nOK\n'
        for shell in self.each_shell():
            self.assertEqual(self.run_steps(shell, [ucs2]), ['call ring|+905301'])
            self.assertEqual(self.run_steps(shell, [hidden]), ['call ring|'])
            self.assertEqual(self.run_steps(shell, [short]), ['call ring|'])
            self.assertEqual(self.run_steps(shell, [evil]), ['call ring|+90'])

    def test_nothing_is_asked_while_off_or_without_the_daemon(self):
        for shell in self.each_shell():
            for conf in ('enabled=1\ncalls=0\n', 'enabled=0\ncalls=1\n', 'enabled=1\n'):
                argv = self.tmp / 'at-argv.log'
                if argv.exists():
                    argv.unlink()
                self.assertEqual(self.run_steps(shell, [self.RING], conf=conf), [])
                self.assertFalse(argv.exists(), conf)
            # no command fifo: mu300-at would open the tty itself; never asked
            self.assertEqual(self.run_steps(shell, [self.RING], atdir=self.tmp / 'nowhere'), [])
            self.assertFalse((self.tmp / 'at-argv.log').exists())

    def test_the_number_is_never_an_argument(self):
        src = WATCH.read_text()
        self.assertIn('printf \'%s\\n\' "$2" | setsid "$FWD" call "$1"', src)
        self.assertIn("'AT+CLCC'", src)

    def test_the_service_is_installed_and_enabled(self):
        init = INITD.read_text()
        self.assertIn('procd_set_param command /opt/mu300/bin/mu300-call-watch', init)
        self.assertIn('START=', init)
        block = BUILD.read_text()
        self.assertIn('ln -sf ../init.d/mu300-call-watch $R/etc/rc.d/S${n}mu300-call-watch', block)
        self.assertIn('chmod 0755 $R/opt/mu300/bin/mu300-call-watch', block)


if __name__ == '__main__':
    unittest.main()
