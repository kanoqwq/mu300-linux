"""Real shell/FIFO lifecycle checks; never opens modem or host /dev nodes."""
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
import unittest

from helpers import BIN, ShellTest


def until(fn, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(.02)
    return bool(fn())


@unittest.skipUnless(os.name == 'posix', 'requires POSIX pipes and process signals')
class LogDrain(ShellTest):
    def setUp(self):
        super().setUp()
        self.script = self.tmp / 'modem-log-drain'
        self.nr, self.phy = self.tmp/'slog_nr', self.tmp/'slog_phy'
        self.devices = self.tmp/'devices'
        self.devices.write_text('201 spool-5-5\n202 spool-7-5\n')
        source = (BIN/'modem-log-drain').read_text()
        for old, new in [('/proc/devices', self.devices), ('/dev/slog_nr', self.nr), ('/dev/slog_phy', self.phy)]:
            source = source.replace(old, str(new))
        # BusyBox ash prefers its built-in applets over PATH. Point only these
        # test I/O boundaries at stubs; run all lifecycle logic unmodified.
        for command in ['mknod', 'dd', 'sleep']:
            source=source.replace(command+' ',str(self.stubs/command)+' ')
        self.script.write_text(source)
        self.stub('mknod', 'mkfifo "$1"')
        self.stub('dd', 'echo "$$ $*" >> "$STUBLOG/readers"\nexec /bin/dd "$@"')
        self.stub('sleep', 'echo "$$" >> "$STUBLOG/sleepers"\nexec /bin/sleep "${TEST_SLEEP:-0.04}"')

    def launch(self, shell, *args, **env):
        return subprocess.Popen(shell+[str(self.script), *map(str,args)], env=self.env(**env),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def count(self, name='readers'):
        p=self.tmp/name
        return len(p.read_text().splitlines()) if p.exists() else 0

    def consume(self, node):
        errors=[]
        def write():
            try:
                with open(node, 'wb', buffering=0) as stream:
                    stream.write(b'log data\n' * 32768)
            except Exception as error:
                errors.append(error)
        thread=threading.Thread(target=write,daemon=True)
        thread.start();thread.join(5)
        self.assertFalse(thread.is_alive(), 'reader did not drain data beyond the pipe capacity')
        self.assertEqual(errors,[])

    def stop(self, process):
        process.terminate();process.wait(5)
        pids=[]
        for name in ['readers','sleepers']:
            p=self.tmp/name
            if p.exists():pids += [int(line.split()[0]) for line in p.read_text().splitlines()]
        def gone():
            for pid in pids:
                try:os.kill(pid,0)
                except ProcessLookupError:continue
                return False
            return True
        self.assertTrue(until(gone), 'service left a reader or retry child behind')

    def cleanup_group(self, process):
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.wait()

    def test_both_channels_reopen_and_stop_without_orphans(self):
        for shell in self.shells:
            with self.subTest(shell=shell):
                before=self.count();process=self.launch(shell)
                try:
                    self.assertTrue(until(lambda:self.count()>=before+2))
                    self.consume(self.nr);self.consume(self.phy)
                    self.assertTrue(until(lambda:self.count()>=before+4))
                    self.consume(self.nr);self.consume(self.phy)
                    self.stop(process)
                finally:self.cleanup_group(process)

    def test_explicit_channel_preserves_single_reader_contract(self):
        for shell in self.shells:
            with self.subTest(shell=shell):
                before=self.count();process=self.launch(shell,'spool-7-5',self.phy)
                try:
                    self.assertTrue(until(lambda:self.count()>before))
                    self.assertIn(str(self.phy),(self.tmp/'readers').read_text().splitlines()[-1])
                    self.consume(self.phy);self.stop(process)
                finally:self.cleanup_group(process)

    def test_stop_while_driver_is_not_registered(self):
        self.devices.write_text('')
        for shell in self.shells:
            with self.subTest(shell=shell):
                before=self.count('sleepers');process=self.launch(shell,TEST_SLEEP='20')
                try:
                    self.assertTrue(until(lambda:self.count('sleepers')>=before+2))
                    self.stop(process)
                finally:self.cleanup_group(process)

    def test_missing_phy_does_not_stop_nr(self):
        self.devices.write_text('201 spool-5-5\n')
        process=self.launch(self.shells[0])
        try:
            self.assertTrue(until(lambda:self.count()>=1))
            self.consume(self.nr)
            self.assertTrue(until(lambda:self.count()>=2))
            self.stop(process)
        finally:self.cleanup_group(process)


if __name__=='__main__':unittest.main()
