"""The early recorder: its CPUs, and where its log goes when /dev is replaced."""
import shutil
import unittest
from pathlib import Path
from helpers import ShellTest, BIN

class RecorderCPU(ShellTest):
    def test_lowest_capacity_cluster_and_missing_topology(self):
        text=(BIN/'early-recorder').read_text()
        helper=text[text.index('# --- cpus begin'):text.index('# --- cpus end')]
        for shell in self.each_shell():
            root=self.tmp/'cpus'
            for n,capacity in enumerate(['1024','512','512','invalid']):
                p=root/f'cpu{n}'/'cpu_capacity'
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(capacity+'\n')
            result=self.sh(shell,helper+'\nlittle_cpus',MU300_CPUDIR=root)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout.strip(),'1,2')
            result=self.sh(shell,helper+'\nlittle_cpus',MU300_CPUDIR=self.tmp/'missing')
            self.assertEqual(result.stdout.strip(),'')


@unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'the recorder writes through /proc/self/fd')
class RecorderTarget(ShellTest):
    def test_a_replaced_dev_gets_no_file_in_the_partitions_place(self):
        # procd mounts an empty /dev after preinit. Here the partition (a file) leaves the directory after the first
        # round: the later rounds must still reach it, and nothing may take its name.
        dev, run, lib = self.tmp/'dev', self.tmp/'run', self.tmp/'storage.sh'
        partition, uptime = self.tmp/'partition', self.tmp/'uptime'
        lib.write_text('mu300_storage_disk() { echo mmcblk0; }\nmu300_storage_part() { echo "p-$1"; }\n')
        text = (BIN/'early-recorder').read_text().replace('/run/', f'{run}/').replace('/proc/uptime', str(uptime))
        for old, new in (('. /opt/mu300/lib/storage.sh', f'. "{lib}"'), ('BOOTDEV=/dev/$node', f'BOOTDEV="{dev}/$node"'),
                         ('[ -b "$BOOTDEV" ]', '[ -f "$BOOTDEV" ]')):
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        script = self.tmp/'early-recorder'
        script.write_text(text)
        # a pause moves the uptime on by one second: three seconds are three rounds, and /dev changes in the first pause
        self.stub('sleep', 'read -r now _ < "$STUBLOG/uptime"; echo "$((${now%.*} + 1)).00 0" > "$STUBLOG/uptime"\n'
                           '[ -e "$STUBLOG/partition" ] || mv "$STUBLOG/dev/p-boot_b" "$STUBLOG/partition"')
        self.stub('dmesg', 'echo "kernel log"')
        for name in ('sync', 'taskset', 'ip', 'systemctl', 'logread', 'ps'):
            self.stub(name, ':')
        cpu = self.tmp/'cpus/cpu0'
        cpu.mkdir(parents=True)
        (cpu/'cpu_capacity').write_text('512\n')
        for shell in self.each_shell():
            for path in (dev, run):
                shutil.rmtree(path, ignore_errors=True)
            partition.unlink(missing_ok=True)
            dev.mkdir()
            (run/'mu300').mkdir(parents=True)
            (run/'mu300/linux-slot').write_text('b\n')
            uptime.write_text('10.00 0\n')
            with (dev/'p-boot_b').open('wb') as f:
                f.write(b'ANDROID!')
                f.truncate(64 << 20)
            result = self.script(shell, script, '3', MU300_CPUDIR=cpu.parent)
            self.assertEqual((result.returncode, result.stderr), (0, ''))
            self.assertEqual([p.name for p in dev.iterdir()], [])
            with partition.open('rb') as f:
                self.assertEqual(f.read(8), b'ANDROID!')
                f.seek(48 << 20)
                log = f.read(4096)
                self.assertEqual(f.seek(0, 2), 64 << 20)
            self.assertTrue(log.startswith(b'MU300-PERSIST-BEGIN uptime=12.00 '), log[:60])
            self.assertIn(b'\nkernel log\nMU300-PERSIST-END\n', log)
