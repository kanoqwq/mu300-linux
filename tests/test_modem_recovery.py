"""Modem-crash recovery (2026-12-12): after a CP restart the data path must come back without a reboot.

- ueventd-perms.sh records the sipa_dele_reset ownership early: a pending
  marker when the node is absent (it only appears when sipa-dele loads), an
  owned marker when the chown lands.
- sipa-dele-start re-applies the node ownership once the delegate is loaded.
- the recovery daemon + policy are ucode; their behaviour is covered by
  tests/modem_recovery.uc (needs a ucode interpreter; skipped here without one).
"""
import subprocess
import unittest

from helpers import BIN, TOP, ShellTest, ucode, ucode_argv

RESET_NODE = 'sys/devices/platform/soc/soc:ipa-apb/soc:ipa-apb:sipa-dele/sipa_dele_reset'
PERMS = TOP / 'android-vendor' / 'ueventd-perms.sh'
PERMS_COPY = BIN / 'ueventd-perms.sh'
GEN = TOP / 'android-vendor' / 'gen-ueventd-perms.py'
DAEMON = BIN / 'mu300-modem-recovery'
POLICY = TOP / 'openwrt' / 'overlay' / 'opt' / 'mu300' / 'lib' / 'modem-recovery.uc'
INIT = TOP / 'openwrt' / 'overlay' / 'etc' / 'init.d' / 'mu300-modem-recovery'
BUILD = TOP / 'openwrt' / 'build-rootfs.sh'


class UeventdPerms(ShellTest):
    def run_perms(self, shell, root):
        self.stub('chown', 'echo "chown $*" >> "$STUBLOG/chown-calls"')
        self.stub('chmod', 'echo "chmod $*" >> "$STUBLOG/chmod-calls"')
        return self.script(shell, PERMS, MU300_SYSROOT=str(root), MU300_RUN=str(root / 'run'))

    def test_pending_marker_when_node_absent(self):
        root = self.fake_root()
        for shell in self.each_shell():
            (self.tmp / 'chown-calls').unlink(missing_ok=True)
            p = self.run_perms(shell, root)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue((root / 'run' / 'mu300' / 'sipa-dele-reset-pending').is_file())
            self.assertFalse((root / 'run' / 'mu300' / 'sipa-dele-reset-owned').exists())
            calls = (self.tmp / 'chown-calls').read_text() if (self.tmp / 'chown-calls').exists() else ''
            self.assertNotIn(RESET_NODE, calls)

    def test_owned_marker_and_chown_when_node_present(self):
        root = self.fake_root()
        node = root / RESET_NODE
        node.parent.mkdir(parents=True)
        node.touch()
        for shell in self.each_shell():
            (self.tmp / 'chown-calls').unlink(missing_ok=True)
            p = self.run_perms(shell, root)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue((root / 'run' / 'mu300' / 'sipa-dele-reset-owned').is_file())
            self.assertFalse((root / 'run' / 'mu300' / 'sipa-dele-reset-pending').exists())
            self.assertIn(f'chown 1000:1000 {node}', (self.tmp / 'chown-calls').read_text())


class SipaDeleOwnership(ShellTest):
    def setUp(self):
        super().setUp()
        (self.tmp / 'modules').mkdir()
        (self.tmp / 'modules' / 'sipa-dele.ko').write_text('test file only')
        (self.tmp / 'loaded-modules').write_text('')
        (self.tmp / 'tty').touch()
        node = self.tmp / 'sysfs' / 'cp'
        node.mkdir(parents=True)
        (node / 'sipa_dele_wait').write_text('1\n')
        (node / 'sipa_dele_ready').write_text('1\n')
        self.stub('dmesg', 'echo unexpected >> "$STUBLOG/dmesg-calls"; exit 99')
        self.stub('uci', 'case "$*" in *sim_slots) echo 2;; *data_sim) echo 0;; *) exit 1;; esac')
        self.stub('mu300-at', '''[ "$MU300_AT_DAEMON_ONLY" = 1 ] || exit 99
printf '%s %s\\n' "$MU300_AT_DIR" "$*" >> "$STUBLOG/at-calls"
case "$MU300_AT_DIR:$*" in
 /run/mu300-at:*'AT+SPACTCARD=0;+CGATT?'|/run/mu300-at4:*'AT+SPACTCARD=1;+CGATT?') ;;
 *) exit 98;;
esac
printf '+CGATT: %s\\n' "${ATTACHED:-1}"
''')
        self.stub('insmod', 'echo load >> "$STUBLOG/loads"; exit "${LOAD_FAIL:-0}"')
        self.stub('sleep', 'echo "$1" >> "$STUBLOG/sleeps"; echo "1.0 0" > "$STUBLOG/uptime"')
        self.stub('ueventd-perms', 'echo called >> "$STUBLOG/perms-calls"')
        self.stub('cat', '''case "$1" in
 */sipa_dele_wait)
  echo wait >> "$STUBLOG/gate-calls"
  [ "${GATE_FAIL:-0}" = 0 ] || exit 1
  ;;
esac
exec /bin/cat "$@"
''')
        source = (BIN / 'sipa-dele-start').read_text()
        source = source.replace('/lib/modules/$(uname -r)', str(self.tmp / 'modules'))
        source = source.replace('/proc/modules', str(self.tmp / 'loaded-modules'))
        source = source.replace('/proc/uptime', str(self.tmp / 'uptime'))
        source = source.replace('/dev/stty_nr1', str(self.tmp / 'tty')).replace('[ -c ', '[ -f ')
        for command in ['mu300-at', 'insmod', 'dmesg', 'sleep', 'cat']:
            source = source.replace(command + ' ', str(self.stubs / command) + ' ')
        source = source.replace('${MU300_SIM_ENV_LIB:-/opt/mu300/bin/mu300-sim-env}', str(BIN / 'mu300-sim-env'))
        source = source.replace('${MU300_DELE_SYSFS:-/sys/bus/platform/drivers/sipa_delegate}',
                                str(self.tmp / 'sysfs'))
        self.code = source

    def run_delegate(self, shell, **env):
        for name in ['loads', 'sleeps', 'at-calls', 'gate-calls', 'dmesg-calls', 'perms-calls']:
            (self.tmp / name).unlink(missing_ok=True)
        (self.tmp / 'uptime').write_text('0.0 0')
        return self.sh(shell, self.code, MU300_DELE_WAIT=1,
                       MU300_UEVENTD_PERMS=str(self.stubs / 'ueventd-perms'), **env)

    def perms_called(self):
        return (self.tmp / 'perms-calls').exists()

    def test_loaded_module_reapplies_reset_ownership(self):
        for shell in self.each_shell():
            (self.tmp / 'loaded-modules').write_text('sipa_dele 123 0\n')
            p = self.run_delegate(shell)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(self.perms_called())
            self.assertFalse((self.tmp / 'loads').exists())
            (self.tmp / 'loaded-modules').write_text('')

    def test_just_loaded_module_reapplies_reset_ownership(self):
        for shell in self.each_shell():
            p = self.run_delegate(shell)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(self.perms_called())
            self.assertEqual((self.tmp / 'loads').read_text().splitlines(), ['load'])

    def test_not_ready_delegate_does_not_reapply(self):
        for shell in self.each_shell():
            p = self.run_delegate(shell, GATE_FAIL=1)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(self.perms_called())


class ResetOwnershipWiring(unittest.TestCase):
    def test_marker_in_generator_and_both_copies(self):
        for path in (PERMS, PERMS_COPY):
            text = path.read_text()
            self.assertIn('sipa-dele-reset-pending', text)
            self.assertIn('sipa-dele-reset-owned', text)
        self.assertEqual(PERMS.read_bytes(), PERMS_COPY.read_bytes(), 'ueventd-perms copies differ')
        self.assertIn('sipa-dele-reset-pending', GEN.read_text())
        self.assertIn('sipa-dele-reset-owned', GEN.read_text())

    def test_sipa_dele_start_reapplies_permissions(self):
        source = (BIN / 'sipa-dele-start').read_text()
        self.assertIn('MU300_UEVENTD_PERMS', source)
        self.assertIn('reapply_reset_owner', source)


class RecoveryWiring(unittest.TestCase):
    def test_files_exist_and_are_wired(self):
        self.assertTrue(DAEMON.is_file())
        self.assertTrue(POLICY.is_file())
        self.assertTrue(INIT.is_file())
        self.assertTrue((TOP / 'tests' / 'modem_recovery.uc').is_file())
        self.assertTrue(DAEMON.stat().st_mode & 0o111, 'daemon not executable')
        self.assertTrue(DAEMON.read_text().startswith('#!/usr/bin/ucode'))
        self.assertIn("../lib/modem-recovery.uc", DAEMON.read_text())
        init = INIT.read_text()
        self.assertIn('START=22', init)
        self.assertIn('/usr/bin/ucode /opt/mu300/bin/mu300-modem-recovery --check', init)
        self.assertIn('procd_set_param command /usr/bin/ucode /opt/mu300/bin/mu300-modem-recovery', init)
        build = BUILD.read_text()
        self.assertIn('mu300-modem-recovery', build)
        self.assertIn('chmod 0755 $R/opt/mu300/bin/mu300-modem-recovery $R/etc/init.d/mu300-modem-recovery', build)


class PolicySyntax(unittest.TestCase):
    def test_export_functions_end_with_semicolon(self):
        # ucode requires `};` after export function; a bare `}` is a syntax
        # error on device (2026-12-16 soak: daemon never started). Every
        # other .uc lib in the tree ends exports with `};`.
        text = POLICY.read_text()
        self.assertNotRegex(text, r'(?m)^}$')
        self.assertEqual(text.count('export function'),
                         len([ln for ln in text.splitlines() if ln == '};']))

    def test_bus_declared_before_first_use(self):
        # ucode resolves scope at function definition: `const bus` after
        # wan_up() made bus an undeclared variable at runtime, crashing
        # evaluate() on every procd respawn (2026-12-16 log flood).
        text = DAEMON.read_text()
        decl = min(i for i in (text.find('let bus'), text.find('const bus')) if i >= 0)
        self.assertLess(decl, text.find('function wan_up'))


@unittest.skipUnless(ucode(), 'ucode required')
class ModemRecoveryPolicy(unittest.TestCase):
    def test_policy(self):
        r = subprocess.run(ucode_argv(TOP / 'tests' / 'modem_recovery.uc'),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('FAIL', r.stdout)
