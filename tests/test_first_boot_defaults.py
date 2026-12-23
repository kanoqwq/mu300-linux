"""uci-defaults 90-mu300 runs on the first boot and again after every full update, over the kept /etc/config: the
defaults are for the first boot only, the user's settings stay."""
import re
import shutil
import subprocess
import unittest

from helpers import TOP, ShellTest

DEFAULTS = TOP / 'openwrt/overlay/etc/uci-defaults/90-mu300'
# What the script looks for: in OpenWrt's own first configuration, and after a first boot with another LAN address.
FRESH = "network.@device[0].name='br-lan'\nnetwork.lan.ipaddr='192.168.1.1'\nfirewall.@zone[1].name='wan'\n"
LACKING = FRESH.replace('192.168.1.1', '10.8.0.1/24') + 'system.mu300_leds=mu300_leds\n'
KEPT = LACKING + "dhcp.mu300_usb=host\nfirewall.@zone[2].name='earlyusb'\nfirewall.@zone[2].device='usb0 rndis0'\n"
# uci: answers show and get from the file "config", records everything that writes
UCI = r'''
[ "$1" = -q ] && shift
case $1 in
    show) grep "^$2\." "$STUBLOG/config" ;;
    get) v=$(grep -F "$2=" "$STUBLOG/config") || exit 1; v=${v#*=\'}; echo "${v%\'}" ;;
    batch) cat >> "$STUBLOG/written" ;;
    add) echo "$*" >> "$STUBLOG/written"; echo new ;;
    *) echo "$*" >> "$STUBLOG/written" ;;
esac
'''


class Defaults(ShellTest):
    def run_defaults(self, shell, board='f50'):
        self.stub('mu300-lan-ip', 'echo 192.168.77.1')
        self.stub('mu300-device', 'echo ' + board)
        (self.tmp / 'run').mkdir(exist_ok=True)
        (self.tmp / 'run/mu300-usb-host-mac').write_text('02:50:aa:bb:cc:02\n')
        (self.tmp / 'inittab').write_text('')
        body = DEFAULTS.read_text(encoding='utf-8').replace('/opt/mu300/bin/', f'{self.stubs}/').replace(
            '/run/', f'{self.tmp}/run/').replace('/sys/', f'{self.tmp}/sys/').replace('/etc/inittab', f'{self.tmp}/inittab')
        body = body.replace('/tmp/mu300-first-setup', str(self.tmp / 'first-setup'))
        (self.tmp / 'kmsg').write_text('')
        body = body.replace('/dev/kmsg', str(self.tmp / 'kmsg'))
        r = self.sh(shell, body)
        self.assertEqual(0, r.returncode, r.stderr)
        # the console is not in /etc/config: every new image needs it
        self.assertEqual('ttyGS0::askfirst:/usr/libexec/login.sh\n', (self.tmp / 'inittab').read_text())

    def written(self, shell, config):
        self.stub('uci', UCI)
        (self.tmp / 'config').write_text(config)
        (self.tmp / 'written').write_text('')
        self.run_defaults(shell)
        return [line for line in (self.tmp / 'written').read_text().splitlines() if line and not line.startswith('#')]

    def test_a_first_boot_writes_the_defaults(self):
        for shell in self.each_shell():
            lines = self.written(shell, FRESH)
            for line in ("set system.@system[0].hostname='mu300'", "set system.@system[0].zonename='Europe/Istanbul'",
                         "set system.mu300_leds=mu300_leds", "set network.lan.ipaddr='192.168.77.1'",
                         "set network.wan.proto='mu300cell'", "set network.wan.apn=''", "set network.wan.pdptype='IPV4V6'",
                         "set dhcp.lan.dhcpv4='server'",
                         "set dhcp.lan.dhcpv6='relay'", 'set dhcp.mu300_usb=host', 'set firewall.@zone[1].masq6=1',
                         'set firewall.@defaults[0].flow_offloading=1', 'add firewall zone',
                         'add_list network.@device[0].ports=usb0', 'set network.@device[0].bridge_empty=1'):
                self.assertIn(line, lines)

    def test_kept_settings_are_not_written_over(self):
        for shell in self.each_shell():
            self.assertEqual([], [line for line in self.written(shell, KEPT) if not line.startswith('commit ')])

    def test_kept_early_usb_zone_gains_rndis_without_changing_user_policy(self):
        for shell in self.each_shell():
            config=KEPT.replace("firewall.@zone[2].device='usb0 rndis0'\n", "firewall.@zone[2].device='usb0'\n")
            lines=[line for line in self.written(shell,config) if not line.startswith('commit ')]
            self.assertEqual(lines,['add_list firewall.@zone[2].device=rndis0'])

    def test_kept_settings_get_a_missing_lease_and_zone(self):
        for shell in self.each_shell():
            lines = [line for line in self.written(shell, LACKING) if not line.startswith('commit ')]
            self.assertIn("set dhcp.mu300_usb.ip='10.8.0.200'", lines)
            self.assertIn('set firewall.new.name=earlyusb', lines)
            self.assertEqual([], [line for line in lines if not re.match(
                r'set dhcp\.mu300_usb[.=]|add firewall zone$|(set|add_list) firewall\.new\.', line)])

    def test_a_users_host_with_the_leases_address_or_mac_wins(self):
        # dnsmasq does not start with two hosts on one address: the LAN had no DHCP and no DNS
        hosts = ("dhcp.router=domain\ndhcp.router.ip='10.8.0.200'\ndhcp.@host[0]=host\ndhcp.@host[0].ip='10.8.0.20'\n"
                 "dhcp.nas=host\ndhcp.nas.mac='AA:BB:CC:DD:EE:FF {}'\ndhcp.nas.ip='10.8.0.{}'\n")
        for shell in self.each_shell():
            for mac, last, taken in (('02:50:AA:BB:CC:03', 200, True), ('02:50:AA:BB:CC:02', 50, True),
                                     ('02:50:AA:BB:CC:03', 20, False)):
                lines = self.written(shell, LACKING + hosts.format(mac, last))
                self.assertEqual(not taken, 'set dhcp.mu300_usb=host' in lines, (mac, last))
                self.assertEqual('mu300: no lease for the USB host: dhcp.nas has 10.8.0.200 or 02:50:aa:bb:cc:02\n' * taken,
                                 (self.tmp / 'kmsg').read_text())

    def test_99_u30pro_learns_of_a_first_setup(self):
        for shell in self.each_shell():
            for config, first in ((FRESH, True), (KEPT, False)):
                (self.tmp / 'first-setup').unlink(missing_ok=True)
                self.written(shell, config)
                self.assertEqual(first, (self.tmp / 'first-setup').exists())

    def test_the_lamp_section_is_saved_last(self):
        # it marks the settings as the user's: a first boot that is cut off before that has to run again in full
        for shell in self.each_shell():
            commits = [line for line in self.written(shell, FRESH) if line.startswith('commit ')]
            self.assertEqual(['commit dhcp', 'commit firewall', 'commit network'], sorted(commits[:-1]))
            self.assertEqual('commit system', commits[-1])

    @unittest.skipUnless(shutil.which('uci'), 'needs uci')
    def test_with_uci_the_second_run_changes_no_file(self):
        config, delta = self.tmp / 'etc', self.tmp / 'delta'
        uci = [shutil.which('uci'), '-c', str(config), '-t', str(delta)]
        files = {'system': "config system\n\toption hostname 'OpenWrt'\n",
                 'network': "config device\n\toption name 'br-lan'\n\tlist ports 'eth0'\n\nconfig interface 'lan'\n"
                            "\toption device 'br-lan'\n\nconfig interface 'wan6'\n\toption proto 'dhcpv6'\n",
                 'dhcp': "config dhcp 'lan'\n\toption interface 'lan'\n",
                 'firewall': "config defaults\n\nconfig zone\n\toption name 'lan'\n\nconfig zone\n\toption name 'wan'\n"}
        changes = ('system.@system[0].hostname=Kitchen', 'system.@system[0].zonename=Europe/Berlin',
                   'system.mu300_leds.signal=0', 'network.lan.ipaddr=10.8.0.1', 'network.wan.apn=private.example',
                   'network.wan.pdptype=IP', 'dhcp.lan.dhcpv4=disabled', 'dhcp.lan.dhcpv6=server',
                   'firewall.@defaults[0].flow_offloading=0')
        for shell in self.each_shell():
            for directory in (config, delta):
                shutil.rmtree(directory, ignore_errors=True)
                directory.mkdir()
            for name, text in files.items():
                (config / name).write_text(text)
            self.stub('uci', f"exec {' '.join(uci)} \"$@\"")
            self.run_defaults(shell)
            for change in changes:
                subprocess.run([*uci, 'set', change], check=True)
            for name in files:
                subprocess.run([*uci, 'commit', name], check=True)
            before = {name: (config / name).read_text() for name in files}
            self.assertIn("option apn 'private.example'", before['network'])
            self.run_defaults(shell)
            self.assertEqual(before, {name: (config / name).read_text() for name in files})
            # the user deleted the lease and gave the address to a host of their own
            for change in (['delete', 'dhcp.mu300_usb'], ['add', 'dhcp', 'host'], ['set', 'dhcp.@host[-1].name=nas'],
                           ['set', 'dhcp.@host[-1].mac=aa:bb:cc:dd:ee:ff'], ['set', 'dhcp.@host[-1].ip=10.8.0.200'],
                           ['commit', 'dhcp']):
                subprocess.run([*uci, *change], check=True, stdout=subprocess.DEVNULL)
            before['dhcp'] = (config / 'dhcp').read_text()
            self.run_defaults(shell)
            self.assertEqual(before, {name: (config / name).read_text() for name in files})


if __name__ == '__main__':
    unittest.main()
