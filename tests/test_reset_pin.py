"""mu300-reset (the release's settings back, and undo) and the reset pin in mu300-buttons (held 10 s: reset;
pressed 5 times: Android)."""
import os
import unittest

from helpers import BIN, ShellTest


class ResetBase(ShellTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'root'
        self.disk = self.tmp / 'disk'
        self.disk.mkdir()
        for name in ('logger', 'reboot', 'chpasswd'):
            self.stub(name, f'echo "{name} $*" >> "$STUBLOG/calls"')

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def read(self, rel):
        return (self.root / rel).read_text()

    def run_reset(self, shell, *args):
        return self.script(shell, BIN / 'mu300-reset', *args, MU300_SYSROOT=self.root, MU300_DISK=self.disk)

    def openwrt_image(self, shell):
        """the image as the release builds it, packed; then the user's changes on top"""
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.disk / '.mu300-reset', ignore_errors=True)
        self.put('etc/openwrt_release', 'DISTRIB_ID=OpenWrt\n')
        self.put('etc/config/network', 'release network\n')
        self.put('etc/config/wireless', 'release wireless\n')
        self.put('etc/uci-defaults/90-mu300', 'first boot\n')
        self.put('etc/mu300/update-source.example', 'example\n')
        self.put('etc/dropbear/dropbear_ed25519_host_key', 'image host key\n')
        self.put('etc/rc.local', 'exit 0\n')
        self.put('etc/passwd', 'root:x:0:0:root:/root:/bin/ash\nnobody:*:65534:65534:nobody:/var:/bin/false\n')
        self.put('etc/shadow', 'root:::0:99999:7:::\nnobody:*:0:0:99999:7:::\n')
        r = self.script(shell, BIN / 'mu300-reset', 'pack', self.root, 'openwrt')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / 'opt/mu300/factory/settings.tar.gz').is_file())
        # the device in use
        (self.root / 'etc/uci-defaults/90-mu300').unlink()              # ran at the first boot
        self.put('etc/config/network', "my network\n\nconfig interface 'lan'\n\toption ipaddr '10.0.0.1'\n\n"
                 "config interface 'wan'\n\toption proto 'mu300cell'\n\toption sim_slot '0'\n\toption v50_card '3'\n"
                 "\toption apn 'it'\\''s'\n\tlist dns '9.9.9.9'\n\tlist dns '1.1.1.1'\n\n"
                 "config interface 'wan6'\n\toption proto 'none'\n")
        self.put('etc/mu300/sim-radio', '1 0\n')
        self.put('etc/config/mypkg', 'a package of mine\n')                # no file of the release's
        self.put('etc/config/system', 'made at the first boot\n')         # not in the image, nor a package's
        self.put('etc/board.json', '{}\n')                                 # made at the first boot (board_detect)
        self.put('etc/mu300/tap-login.conf', 'SSH=1\n')
        self.put('etc/mu300/image-version', 'v2026.12.07.1\n')
        self.put('etc/mu300/vpn.conf', 'kept\n')
        self.put('etc/mu300/hotspot.conf', 'SSID=mine\nPSK=changed-later\nCOUNTRY=DE\n')
        self.put('etc/mu300/hotspot.factory', 'SSID=ZTE_61A78C\nPSK=label-pass\n')
        self.put('etc/mu300/wifi-configured', '')
        self.put('etc/mu300/sms-pool/1', 'message\n')
        self.put('etc/dropbear/dropbear_ed25519_host_key', 'device host key\n')
        self.put('etc/dropbear/authorized_keys', 'ssh-ed25519 AAAA mine\n')
        self.put('etc/passwd', 'root:x:0:0:root:/root:/opt/mu300/bin/mu300-tapshell\n'
                               'nobody:*:65534:65534:nobody:/var:/bin/false\ndockerd:x:500:500::/:/bin/false\n')
        self.put('etc/shadow', 'root:$6$salt$hash:0:0:99999:7:::\nnobody:*:0:0:99999:7:::\ndockerd:*:0:0:99999:7:::\n')


class Reset(ResetBase):
    def test_settings_then_undo(self):
        for shell in self.each_shell():
            self.openwrt_image(shell)
            (self.tmp / 'calls').unlink(missing_ok=True)
            r = self.run_reset(shell, 'settings', '--yes')
            self.assertEqual(r.returncode, 0, r.stderr)
            # the release's settings
            self.assertEqual(self.read('etc/config/network'), 'release network\n')
            self.assertEqual(self.read('etc/uci-defaults/90-mu300'), 'first boot\n')   # runs again at the next boot
            # the mobile data connection survives: which SIM and card, the APN, as the file wrote them
            wan = self.read('etc/uci-defaults/99-mu300-reset-wan')
            for line in ("uci -q set network.wan.sim_slot='0'", "uci -q set network.wan.v50_card='3'",
                         "uci -q set network.wan.proto='mu300cell'", "uci -q set network.wan.apn='it'\\''s'",
                         "uci -q delete network.wan.dns", "uci -q add_list network.wan.dns='1.1.1.1'"):
                self.assertIn(line + '\n', wan)
            self.assertNotIn('10.0.0.1', wan)
            self.assertNotIn("'none'", wan)
            self.assertEqual(oct((self.root / 'etc/uci-defaults/99-mu300-reset-wan').stat().st_mode & 0o777), '0o600')
            self.assertEqual(self.read('etc/mu300/sim-radio'), '1 0\n')
            # and for the boot before that script runs: the card is chosen before the modem starts
            self.assertEqual(self.read('etc/mu300/sim-reset'), 'slot=0\ncard=3\n')
            self.assertIn('uci commit network && rm -f /etc/mu300/sim-reset\n', wan)
            self.assertFalse((self.root / 'etc/mu300/tap-login.conf').exists())
            self.assertFalse((self.root / 'etc/dropbear/authorized_keys').exists())
            # kept: a package's own config, the update state, the VPN, the SMS store, the host key
            self.assertEqual(self.read('etc/config/mypkg'), 'a package of mine\n')
            self.assertFalse((self.root / 'etc/config/system').exists())   # made again at the next boot
            # without it preinit makes no network and no system (82_config_generate): the device would have no LAN
            self.assertFalse((self.root / 'etc/board.json').exists())
            self.assertEqual(self.read('etc/mu300/image-version'), 'v2026.12.07.1\n')
            self.assertEqual(self.read('etc/mu300/vpn.conf'), 'kept\n')
            # the label's hotspot again (what the installer took from Android), in the country it was in
            self.assertEqual(self.read('etc/mu300/hotspot.conf'),
                             'SSID=ZTE_61A78C\nPSK=label-pass\nBAND=5\nCHANNEL=auto\nCOUNTRY=DE\n')
            self.assertEqual(self.read('etc/mu300/hotspot.factory'), 'SSID=ZTE_61A78C\nPSK=label-pass\n')
            self.assertFalse((self.root / 'etc/mu300/wifi-configured').exists())   # OpenWrt's Wi-Fi made from it again
            self.assertEqual(self.read('etc/mu300/sms-pool/1'), 'message\n')
            self.assertEqual(self.read('etc/dropbear/dropbear_ed25519_host_key'), 'device host key\n')
            # the account: no password, the image's shell; the other accounts as they were
            self.assertIn('root:x:0:0:root:/root:/bin/ash\n', self.read('etc/passwd'))
            self.assertIn('dockerd:x:500:500', self.read('etc/passwd'))
            self.assertTrue(self.read('etc/shadow').startswith('root::0:'))
            self.assertIn('dockerd:*', self.read('etc/shadow'))
            self.assertIn('reboot', (self.tmp / 'calls').read_text())
            # set aside on the Linux disk
            kept = [d for d in (self.disk / '.mu300-reset').iterdir()]
            self.assertEqual(len(kept), 1)
            self.assertTrue((kept[0] / 'etc/config/network').read_text().startswith('my network\n'))

            r = self.run_reset(shell, 'undo', '--no-reboot')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(self.read('etc/config/network').startswith('my network\n'))
            self.assertFalse((self.root / 'etc/uci-defaults/99-mu300-reset-wan').exists())
            self.assertFalse((self.root / 'etc/mu300/sim-reset').exists())
            self.assertEqual(self.read('etc/mu300/tap-login.conf'), 'SSH=1\n')
            self.assertEqual(self.read('etc/dropbear/authorized_keys'), 'ssh-ed25519 AAAA mine\n')
            self.assertFalse((self.root / 'etc/uci-defaults/90-mu300').exists())
            self.assertEqual(self.read('etc/config/mypkg'), 'a package of mine\n')
            self.assertEqual(self.read('etc/config/system'), 'made at the first boot\n')
            self.assertEqual(self.read('etc/board.json'), '{}\n')
            self.assertIn('mu300-tapshell', self.read('etc/passwd'))
            self.assertIn('root:$6$salt$hash', self.read('etc/shadow'))
            r = self.run_reset(shell, 'undo', '--no-reboot')
            self.assertNotEqual(r.returncode, 0)   # one undo per reset

    def test_hotspot_without_a_label_copy(self):
        # installed before hotspot.factory: the install's hotspot.conf; no password at all: 1234567890, as stock
        for shell in self.each_shell():
            self.openwrt_image(shell)
            (self.root / 'etc/mu300/hotspot.factory').unlink()
            r = self.run_reset(shell, 'settings', '--yes', '--no-reboot')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('SSID=mine\nPSK=changed-later\n', self.read('etc/mu300/hotspot.conf'))
            self.openwrt_image(shell)
            (self.root / 'etc/mu300/hotspot.factory').unlink()
            self.put('etc/mu300/hotspot.conf', 'SSID=mine\n')
            r = self.run_reset(shell, 'settings', '--yes', '--no-reboot')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('SSID=mine\nPSK=1234567890\n', self.read('etc/mu300/hotspot.conf'))

    def test_no_release_settings_no_change(self):
        for shell in self.each_shell():
            self.openwrt_image(shell)
            (self.root / 'opt/mu300/factory/settings.tar.gz').unlink()
            r = self.run_reset(shell, 'settings', '--yes')
            self.assertNotEqual(r.returncode, 0)
            self.assertTrue(self.read('etc/config/network').startswith('my network\n'))

    def test_pin_switch(self):
        for shell in self.each_shell():
            self.put('etc/mu300/x', '')
            self.assertEqual(self.run_reset(shell, 'pin').stdout.strip(), 'on')
            self.assertEqual(self.run_reset(shell, 'pin-on').returncode, 0)
            self.run_reset(shell, 'pin', 'off')
            self.assertEqual(self.run_reset(shell, 'pin').stdout.strip(), 'off')
            self.assertNotEqual(self.run_reset(shell, 'pin-on').returncode, 0)
            self.run_reset(shell, 'pin', 'on')
            self.assertEqual(self.run_reset(shell, 'pin').stdout.strip(), 'on')

    def test_build_packs_it_before_the_manifest(self):
        from helpers import TOP
        for f in ('openwrt/build-rootfs.sh', 'rootfs/assemble.sh'):
            s = (TOP / f).read_text()
            self.assertLess(s.index('mu300-reset pack'), s.index('mu300-carry manifest'), f)
        self.assertIn('mu300-reset', (TOP / 'rootfs/overlay/opt/mu300/lib/path-commands').read_text().split())


class Pin(ResetBase):
    def run_keys(self, shell, events, pin='on'):
        self.stub('mu300-keys', 'cat "$STUBLOG/keys.in"')
        self.stub('setsid', 'exec "$@"')
        for name in ('mu300-led', 'mu300-power', 'mu300-next-boot', 'systemctl', 'mu300-reset-real'):
            self.stub(name, f'echo "{name} $*" >> "$STUBLOG/calls"')
        self.stub('mu300-reset', f'[ "$1" = pin-on ] && {{ [ {pin} = on ]; exit; }}; echo "mu300-reset $*" >> "$STUBLOG/calls"')
        (self.tmp / 'keys.in').write_text(''.join(e + '\n' for e in events))
        (self.tmp / 'calls').unlink(missing_ok=True)
        r = self.script(shell, BIN / 'mu300-buttons', MU300_RUN=self.tmp / 'run')
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.tmp / 'calls'
        return c.read_text().splitlines() if c.exists() else []

    def test_held_resets(self):
        for shell in self.each_shell():
            calls = self.run_keys(shell, ['115 long', '115 xlong'])
            self.assertIn('mu300-reset settings --yes', calls)
            self.assertIn('mu300-led alarm on', calls)
            self.assertFalse([c for c in calls if c.startswith('mu300-next-boot')])

    def test_five_presses_android(self):
        for shell in self.each_shell():
            calls = self.run_keys(shell, ['115 short'] * 5)
            self.assertIn('mu300-next-boot android', calls)
            self.assertTrue([c for c in calls if c.startswith('systemctl reboot') or c.startswith('reboot')], calls)
            self.assertNotIn('mu300-reset settings --yes', calls)

    def test_four_presses_nothing(self):
        for shell in self.each_shell():
            calls = self.run_keys(shell, ['115 short'] * 4)
            self.assertNotIn('mu300-next-boot android', calls)

    def test_pin_off(self):
        for shell in self.each_shell():
            calls = self.run_keys(shell, ['115 short'] * 5 + ['115 xlong'], pin='off')
            self.assertNotIn('mu300-next-boot android', calls)
            self.assertNotIn('mu300-reset settings --yes', calls)

    def test_other_keys_ignore_xlong(self):
        for shell in self.each_shell():
            calls = self.run_keys(shell, ['116 xlong', '138 xlong'])
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
