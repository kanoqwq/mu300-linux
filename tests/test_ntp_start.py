"""Ordered startup and stock sysntpd integration; no clock or network changes."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

from helpers import TOP, ShellTest

STOCK = ' '.join(f'{i}.openwrt.pool.ntp.org' for i in range(4))
NUMERIC = '162.159.200.1 162.159.200.123 2606:4700:f1::1 2606:4700:f1::123'
WRAPPER = TOP / 'openwrt/overlay/opt/mu300/bin/mu300-ntpd'


class NtpStartup(ShellTest):
    def setUp(self):
        super().setUp()
        busybox = shutil.which('busybox')
        if not busybox:
            self.skipTest('native BusyBox required for real timeout')
        self.stub('ntpd', '''printf '<%s>' "$@" >> "$STUBLOG/ntp"
printf '\\n' >> "$STUBLOG/ntp"
for arg in "$@"; do
    if [ "$arg" = -q ]; then
        printf '%s' "$$" > "$STUBLOG/probe-pid"
        [ "$PROBE_HANG" != 1 ] || exec sleep 30
        exit "$PROBE_RESULT"
    fi
done
''')
        self.wrapper = self.tmp / 'wrapper'
        self.wrapper.write_text(WRAPPER.read_text().replace('/usr/sbin/ntpd', str(self.stubs / 'ntpd'))
                                .replace('/opt/mu300/bin/busybox', busybox))

    def start(self, shell, peers=STOCK, result=0, hang=0):
        (self.tmp / 'ntp').unlink(missing_ok=True)
        p = self.script(shell, self.wrapper, '-n', '-N', '-S', 'hook with spaces', '-l', '-I', 'br-lan',
                        MU300_NTP_SERVERS=peers, PROBE_RESULT=result, PROBE_HANG=hang)
        self.assertEqual(p.returncode, 0, p.stderr)
        return (self.tmp / 'ntp').read_text().splitlines()

    def test_success_uses_numeric_peers_and_preserves_service_options(self):
        for shell in self.each_shell():
            calls = self.start(shell)
            self.assertEqual(len(calls), 2)
            self.assertIn('<-q>', calls[0])
            self.assertNotIn('<-l>', calls[0])
            self.assertIn('<-S><hook with spaces><-l><-I><br-lan>', calls[1])
            self.assertNotIn('<-q>', calls[1])
            self.assertNotIn('pool.ntp.org', ''.join(calls))
            for ip in NUMERIC.split():
                self.assertIn(f'<-p><{ip}>', calls[1])

    def test_failure_uses_original_dns_peers(self):
        for shell in self.each_shell():
            for rc in (1, 124, 143):
                calls = self.start(shell, result=rc)
                self.assertEqual(len(calls), 2)
                for peer in STOCK.split():
                    self.assertIn(f'<-p><{peer}>', calls[1])
                self.assertNotIn('162.159.', calls[1])

    def test_custom_empty_and_dhcp_peer_lists_skip_bootstrap(self):
        for shell in self.each_shell():
            for peers in ('', 'time.example.net', '192.0.2.123', STOCK + ' 192.0.2.42'):
                calls = self.start(shell, peers)
                self.assertEqual(len(calls), 1)
                self.assertNotIn('<-q>', calls[0])
                for peer in peers.split():
                    self.assertIn(f'<-p><{peer}>', calls[0])

    def test_actual_timeout_reaches_dns(self):
        # Only shorten the test deadline; production uses 20 seconds.
        self.wrapper.write_text(self.wrapper.read_text().replace('timeout -s TERM 20', 'timeout -s TERM 1'))
        for shell in self.each_shell():
            started = time.monotonic()
            calls = self.start(shell, hang=1)
            self.assertLess(time.monotonic() - started, 8)
            self.assertEqual(len(calls), 2)
            self.assertIn('<-p><0.openwrt.pool.ntp.org>', calls[-1])

    def test_stopping_service_stops_probe_without_starting_dns(self):
        for shell in self.each_shell():
            (self.tmp / 'ntp').unlink(missing_ok=True)
            pidfile = self.tmp / 'probe-pid'
            pidfile.unlink(missing_ok=True)
            proc = subprocess.Popen(shell + [str(self.wrapper), '-n'],
                                    env=self.env(MU300_NTP_SERVERS=STOCK, PROBE_HANG=1, PROBE_RESULT=0),
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 5
                while not pidfile.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(pidfile.exists())
                child = int(pidfile.read_text())
                proc.send_signal(signal.SIGTERM)
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, out + err)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
                self.assertEqual(len((self.tmp / 'ntp').read_text().splitlines()), 1)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate(timeout=5)


class StockIntegration(unittest.TestCase):
    """The sysntpd patch (openwrt/patches/sysntpd-ip-first.patch, the edits of kanoqwq's tools/stage-ntp.py: this build
    applies its OpenWrt changes with patch --fuzz=0 in the build container, which has no Python) and its build hook."""
    PATCH = TOP / 'openwrt/patches/sysntpd-ip-first.patch'
    BUILD = TOP / 'openwrt/build-rootfs.sh'

    def test_the_patch_keeps_the_stock_policy(self):
        p = self.PATCH.read_text()
        added = [l[1:] for l in p.splitlines() if l.startswith('+') and not l.startswith('+++')]
        removed = [l[1:] for l in p.splitlines() if l.startswith('-') and not l.startswith('---')]
        self.assertEqual(added, ['PROG=/opt/mu300/bin/mu300-ntpd', '\tprocd_set_param env "MU300_NTP_SERVERS=$server"',
                                 '\t\tprocd_add_jail_mount /usr/sbin/ntpd /opt/mu300/bin/busybox'])
        self.assertEqual(removed, ['PROG=/usr/sbin/ntpd', '\tfor peer in $server; do',
                                   '\t\tprocd_append_param command -p $peer', '\tdone'])

    def test_applied_only_with_the_static_busybox_and_never_silently(self):
        b = self.BUILD.read_text()
        self.assertIn('-v "$NTPPATCH":/in/sysntpd-ip-first.patch:ro', b)
        hook = b[b.index('if [ -e /in/busybox ]; then\n    patch --batch --fuzz=0 -d $R -p1 -i /in/sysntpd-ip-first.patch'):]
        hook = hook[:hook.index('\nfi\n')]
        self.assertIn('grep -q "^PROG=/opt/mu300/bin/mu300-ntpd" $R/etc/init.d/sysntpd || {', hook)
        self.assertIn('rm -f $R/opt/mu300/bin/mu300-ntpd', hook)   # no wrapper without its busybox
        # before the build container loses its patch tool
        self.assertLess(b.index('-i /in/sysntpd-ip-first.patch'), b.index('apk del patch'))

    def test_nothing_is_exempted_from_the_firewall_or_the_vpn(self):
        # the router own traffic goes through the tunnel, NTP included: the wrapper only picks the peers
        w = WRAPPER.read_text()
        for s in ('nft', 'iptables', 'fw4', 'ip rule', 'ip route', 'mark', 'SO_BINDTODEVICE', '-I '):
            self.assertNotIn(s, w)

    @unittest.skipUnless(shutil.which('patch') and list(TOP.glob('openwrt/openwrt-25.12.*-armsr-armv8-rootfs.tar.gz')),
                         'needs an OpenWrt 25.12 rootfs tarball in openwrt/ and patch')
    def test_applies_to_the_stock_sysntpd(self):
        import tarfile
        tarball = sorted(TOP.glob('openwrt/openwrt-25.12.*-armsr-armv8-rootfs.tar.gz'))[-1]
        with tarfile.open(tarball) as t, tempfile.TemporaryDirectory(prefix='mu300-ntp-') as tmp:
            src = t.extractfile('./etc/init.d/sysntpd').read()
            root = Path(tmp)
            (root / 'etc/init.d').mkdir(parents=True)
            (root / 'etc/init.d/sysntpd').write_bytes(src)
            subprocess.run(['patch', '--batch', '--fuzz=0', '-d', str(root), '-p1', '-i', str(self.PATCH)],
                           check=True, capture_output=True)
            patched = (root / 'etc/init.d/sysntpd').read_text()
            subprocess.run(['sh', '-n', str(root / 'etc/init.d/sysntpd')], check=True)
            for required in ('procd_set_param env "MU300_NTP_SERVERS=$server"',
                             'procd_add_jail_mount /usr/sbin/ntpd /opt/mu300/bin/busybox',
                             '[ $enabled = 0 ] && return', 'get_dhcp_ntp_servers "$dhcp_interface"',
                             'procd_set_param capabilities /etc/capabilities/ntpd.json', 'procd_set_param user ntp'):
                self.assertIn(required, patched)
            self.assertNotIn('procd_append_param command -p $peer', patched)


if __name__ == '__main__':
    unittest.main()
