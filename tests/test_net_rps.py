"""lib/mu300/net-rps.sh, OpenWrt's packet steering hook and the hotplug script (logirl's #512): RPS of the modem and
USB devices on the fast cores, against a fake sysfs."""
import shutil
import unittest
from helpers import ShellTest, TOP

OV = TOP / 'openwrt' / 'overlay'
LIB = OV / 'lib' / 'mu300' / 'net-rps.sh'
HOOK = OV / 'usr' / 'libexec' / 'platform' / 'packet-steering.sh'
HOTPLUG = OV / 'etc' / 'hotplug.d' / 'net' / '99-mu300-net-rps'


class NetRps(ShellTest):
    def tree(self, caps, offline=(), devs=('sipa_eth0', 'usb0', 'wlan0', 'sipa_dummy0'), irq=34):
        cpu, net, proc = self.tmp / 'cpu', self.tmp / 'net', self.tmp / 'proc'
        for n, cap in enumerate(caps):
            d = cpu / f'cpu{n}'; d.mkdir(parents=True)
            (d / 'cpu_capacity').write_text(f'{cap}\n')
            if n:                       # CPU0 has no online file on this SoC
                (d / 'online').write_text('0\n' if n in offline else '1\n')
        (cpu / 'online').write_text('0-%d\n' % (len(caps) - 1))
        for dev in devs:
            for q in ('rx-0', 'rx-1'):
                f = net / dev / 'queues' / q / 'rps_cpus'; f.parent.mkdir(parents=True); f.write_text('00\n')
        (proc / 'irq' / str(irq)).mkdir(parents=True)
        (proc / 'irq' / str(irq) / 'smp_affinity_list').write_text('0-7\n')
        (proc / 'interrupts').write_text(f' {irq}:  11757  0  GICv3  dwc3\n 35:  1  0  GICv3  dwc3-phy\n')
        return dict(MU300_SYS_CPU=cpu, MU300_SYS_NET=net, MU300_PROC=proc)

    def rps(self, dev, q='rx-0'):
        return (self.tmp / 'net' / dev / 'queues' / q / 'rps_cpus').read_text().strip()

    def lib(self, shell, code, env):
        r = self.sh(shell, f'. "{LIB}"\n' + code, **env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    UMS9620 = [363, 363, 363, 363, 1024, 1024, 1024, 985]   # read on an F50 (7.3.1)

    def test_the_mask(self):
        for shell in self.each_shell():
            for caps, offline, want in [
                    (self.UMS9620, (), 'f0'),                    # the A76 cluster; 985 is within 75 % of 1024
                    (self.UMS9620, (4, 5), 'c0'),                # only the online fast cores
                    (self.UMS9620, (4, 5, 6, 7), 'e'),           # all alike: every online core but CPU0
                    ([100, 100, 100, 100], (), 'e'),
                    ([363, 1024], (1,), '1'),                    # CPU0 alone
                    ]:
                for d in ('cpu', 'net', 'proc'):
                    shutil.rmtree(self.tmp / d, ignore_errors=True)
                env = self.tree(caps, offline)
                self.assertEqual(self.lib(shell, 'mu300_rps_mask', env), want, (caps, offline))

    def test_apply_all_and_the_dwc3_interrupt(self):
        env = self.tree(self.UMS9620)
        for shell in self.each_shell():
            self.lib(shell, 'mu300_rps_apply_all; mu300_dwc3_pin', env)
            for dev in ('sipa_eth0', 'usb0'):
                self.assertEqual((self.rps(dev), self.rps(dev, 'rx-1')), ('f0', 'f0'))
            # not ours: Wi-Fi is OpenWrt's packet steering's, sipa_dummy0 is the driver's
            self.assertEqual((self.rps('wlan0'), self.rps('sipa_dummy0')), ('00', '00'))
            self.assertEqual((self.tmp / 'proc/irq/34/smp_affinity_list').read_text().strip(), '4')

    def stubs_for_hook(self, steering=''):
        self.stub('uci', f'case "$*" in *packet_steering*) [ -n "{steering}" ] && echo "{steering}" ;; esac; exit 0')
        self.stub('logger', 'exit 0')

    def run_hook(self, shell, arg, env):
        uc = self.stubs / 'uc'
        self.stub('uc', 'echo "$*" >> "$STUBLOG/uc"')
        code = HOOK.read_text().replace('/usr/libexec/network/packet-steering.uc', str(uc)) \
                               .replace('. /lib/mu300/net-rps.sh', f'. "{LIB}"')
        script = self.tmp / 'hook.sh'; script.write_text(code)
        r = self.script(shell, script, arg, **env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_hook_runs_openwrts_steering_first_and_honours_off(self):
        env = self.tree(self.UMS9620)
        self.stubs_for_hook()
        for shell in self.each_shell():
            self.run_hook(shell, '', env)
            self.assertEqual(self.rps('usb0'), 'f0')
            self.run_hook(shell, '0', env)
            self.assertEqual((self.rps('usb0'), self.rps('sipa_eth0')), ('0', '0'))
            calls = (self.tmp / 'uc').read_text().splitlines()
            self.assertEqual(calls[-2:], ['', '0'])        # OpenWrt's own script ran each time, with the same word

    def test_hotplug_only_for_our_devices_and_not_when_off(self):
        env = self.tree(self.UMS9620)
        code = HOTPLUG.read_text().replace('. /lib/mu300/net-rps.sh', f'. "{LIB}"').replace(') </dev/null >/dev/null 2>&1 &', ')')
        script = self.tmp / 'hp.sh'; script.write_text(code)
        for shell in self.each_shell():
            for steering, dev, want in [('0', 'sipa_eth0', '00'), ('', 'wlan0', '00'), ('', 'sipa_eth0', 'f0')]:
                self.stubs_for_hook(steering)
                (self.tmp / 'net' / dev / 'queues/rx-0/rps_cpus').write_text('00\n')
                r = self.script(shell, script, ACTION='add', INTERFACE=dev, **env)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.rps(dev), want, (steering, dev))


if __name__ == '__main__':
    unittest.main()
