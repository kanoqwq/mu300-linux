"""The order in which mu300-lowlatency and cpu-idle.uc switch CPU0's idle states.

At no moment may WFI be off while a power-down state is on: the menu governor then powers CPU0 down, on newer kernels
(6.18.67) whatever latency a driver asks for, and the secure OS loses the timer it waits on while the modem loads.
inotify reports the writes in the order they happened."""
import ctypes
import json
import os
import shutil
import struct
import subprocess
import sys
import unittest

from helpers import BIN, TOP, ShellTest

LIB = TOP/'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem/cpu-idle.uc'


class Writes:
    """The files closed after writing, in order."""

    def __init__(self, files):
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK)
        self.names = {self.libc.inotify_add_watch(self.fd, os.fsencode(p), 0x8): i for i, p in enumerate(files)}

    def take(self):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            data = b''
        os.close(self.fd)
        out, at = [], 0
        while at < len(data):
            wd, _, _, size = struct.unpack_from('iIII', data, at)
            out.append(self.names[wd])
            at += 16 + size
        return out


@unittest.skipUnless(sys.platform.startswith('linux'), 'inotify reports the order of the writes')
class IdleOrder(ShellTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp/'root with space'
        self.nodes = []
        for i, name in enumerate(('WFI', 'core-sleep-lit', 'cluster-pd')):
            state = self.root/f'sys/devices/system/cpu/cpu0/cpuidle/state{i}'
            state.mkdir(parents=True)
            (state/'name').write_text(name+'\n')
            self.nodes.append(state/'disable')
        tree = self.root/'sys/firmware/devicetree/base'
        tree.mkdir(parents=True)
        (tree/'compatible').write_bytes(b'zte,test\0sprd,ums9620\0')
        (self.root/'etc').mkdir()

    def values(self):
        return tuple(int(p.read_text()) for p in self.nodes)

    def watch(self, before, run):
        """RUN with the nodes at BEFORE; its result and the states after each write."""
        for p, v in zip(self.nodes, before):
            p.write_text(f'{v}\n')
        writes = Writes(self.nodes)
        result, order = run(), writes.take()
        after, now, seen = self.values(), list(before), [tuple(before)]
        self.assertEqual(len(order), len(set(order)), order)
        for i in order:
            now[i] = after[i]
            seen.append(tuple(now))
        return result, seen

    def assert_never_power_down_only(self, seen):
        for state in seen:
            self.assertFalse(state[0] == 1 and 0 in state[1:], f'CPU0 can only power down at {state}: {seen}')

    def lowlatency(self, shell, root=None):
        return self.script(shell, BIN/'mu300-lowlatency', MU300_SYSROOT=root or self.root)

    def test_lowlatency_goes_from_the_deepest_state_to_wfi(self):
        for shell in self.each_shell():
            r, seen = self.watch((0, 0, 0), lambda: self.lowlatency(shell))
            self.assertEqual((r.returncode, r.stderr), (0, ''))
            self.assertEqual(seen, [(0, 0, 0), (0, 0, 1), (0, 1, 1), (1, 1, 1)])
            for before in ((0, 0, 1), (0, 1, 0), (1, 1, 1)):
                r, seen = self.watch(before, lambda: self.lowlatency(shell))
                self.assertEqual((r.returncode, seen[-1]), (0, (1, 1, 1)), r.stderr)
                self.assert_never_power_down_only(seen)
            r = self.lowlatency(shell, self.tmp/'kernel without cpuidle')
            self.assertEqual((r.returncode, r.stderr), (0, ''))

    def test_lowlatency_keeps_wfi_when_a_deep_state_is_refused(self):
        # /dev/full refuses the write; it is no regular file, so the copy under test takes any file there
        script = (BIN/'mu300-lowlatency').read_text()
        self.assertEqual(script.count('[ -f "$node" ]'), 1)
        copy = self.tmp/'lowlatency-full'
        copy.write_text(script.replace('[ -f "$node" ]', '[ -e "$node" ]').replace('$(cat "$node" 2>/dev/null)', '0'))
        self.stub('cat', 'echo 0')
        self.nodes[0].write_text('0\n')
        self.nodes[1].write_text('0\n')
        self.nodes[2].symlink_to('/dev/full')
        for shell in self.each_shell():
            r = self.script(shell, copy, MU300_SYSROOT=self.root)
            self.assertEqual(r.returncode, 1)
            self.assertIn('cannot disable CPU0 idle', r.stderr)
            self.assertEqual([p.read_text() for p in self.nodes[:2]], ['0\n', '0\n'])

    def cpu_idle(self, action, **request):
        r = subprocess.run(['ucode', str(LIB), action], input=json.dumps(request), capture_output=True, text=True,
                           env=dict(os.environ, UNISOC_IDLE_ROOT=str(self.root)), timeout=20)
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which('ucode'), 'runs the production cpu-idle.uc')
    def test_web_switch_and_its_boot_replay_keep_wfi_on(self):
        for enabled, after in ((True, (0, 0, 0)), (False, (0, 1, 1))):
            for before in ((1, 1, 1), (0, 1, 1), (0, 0, 0)):
                with self.subTest(enabled=enabled, before=before):
                    result, seen = self.watch(before, lambda: self.cpu_idle('apply', enabled=enabled))
                    self.assertEqual((result['enabled'], seen[-1]), (enabled, after))
                    self.assert_never_power_down_only(seen)
            _, seen = self.watch((0, 0, 0), lambda: self.cpu_idle('boot'))
            self.assertEqual(seen[-1], after)   # a reboot gives what the switch gave
            self.assert_never_power_down_only(seen)


if __name__ == '__main__':
    unittest.main()
