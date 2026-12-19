"""Every release publishes a module build kit per kernel, and it must be the kernel of that release's bundle.

A kit that is another build's kernel (another release, another config) builds modules the release's kernel refuses
or that call into a kernel they were not built for: tools/check-kernel-kit.py stops such a release before it is
published. These tests run the checker on synthetic kits and bundles, and check that the release builds, checks and
publishes a kit for each kernel it ships.
"""
import hashlib
import io
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from helpers import TOP

CHECK = TOP / 'tools' / 'check-kernel-kit.py'
CONFIG = 'CONFIG_A=y\n# CONFIG_B is not set\nCONFIG_MODVERSIONS=y\nCONFIG_C="x"\n'


def config_hash(text):
    lines = sorted(l for l in text.splitlines() if l.startswith('CONFIG_') or l.startswith('# CONFIG_'))
    return hashlib.sha256(''.join(l + '\n' for l in lines).encode()).hexdigest()


def module(vermagic, crcs=()):
    """A minimal ELF64 little-endian module: .modinfo with vermagic, and __versions with the (symbol, crc) pairs."""
    shstr = b'\0.shstrtab\0.modinfo\0__versions\0'
    modinfo = b'license=GPL\0vermagic=' + vermagic.encode() + b'\0'
    vers = b''.join(struct.pack('<Q', c) + s.encode().ljust(56, b'\0') for s, c in crcs)
    body = shstr + modinfo + vers
    shoff = 64 + len(body)
    def sh(name, off, size, typ=1):
        return struct.pack('<IIQQQQIIQQ', name, typ, 0, 0, off, size, 0, 0, 1, 0)
    shdrs = (b'\0' * 64 + sh(1, 64, len(shstr), 3) + sh(11, 64 + len(shstr), len(modinfo)) +
             sh(20, 64 + len(shstr) + len(modinfo), len(vers)))
    hdr = bytearray(64)
    hdr[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<Q', hdr, 0x28, shoff)
    struct.pack_into('<HHH', hdr, 0x3a, 64, 4, 1)
    return bytes(hdr) + body + shdrs


def add(t, name, data):
    i = tarfile.TarInfo(name)
    i.size = len(data)
    t.addfile(i, io.BytesIO(data))


class KitCheck(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(self.d))

    def kit(self, key='5.4', krel='5.4.254-gabc', config=CONFIG, kit_config=None, symvers='0x00001234\tkfree\tvmlinux\tEXPORT_SYMBOL\t\n'):
        p = self.d / ('kit-%s.tar.xz' % key)
        cfg = kit_config if kit_config is not None else config_hash(config)
        with tarfile.open(p, 'w:xz') as t:
            add(t, 'kit-%s/KIT' % key, ('KEY=%s\nKREL=%s\nCONFIG=%s\nTAG=\n' % (key, krel, cfg)).encode())
            add(t, 'kit-%s/build/.config' % key, config.encode())
            add(t, 'kit-%s/build/Module.symvers' % key, symvers.encode())
        return p

    def bundle(self, krel='5.4.254-gabc', crcs=(('kfree', 0x1234),), config=None, release=None):
        p = self.d / 'bundle.tar.gz'
        with tarfile.open(p, 'w:gz') as t:
            add(t, './modules/a.ko', module(krel + ' SMP preempt mod_unload modversions aarch64', crcs))
            add(t, './modules/b.ko', module(krel + ' SMP preempt mod_unload modversions aarch64', crcs))
            if config is not None:
                add(t, './kernel.config', config.encode())
            if release is not None:
                add(t, './kernel.release', (release + '\n').encode())
        return p

    def run_check(self, kit, bundle, key='5.4'):
        return subprocess.run([sys.executable, str(CHECK), str(kit), str(bundle), key], capture_output=True, text=True)

    def test_the_bundles_kernel_passes(self):
        r = self.run_check(self.kit(), self.bundle())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('2 CRCs checked', r.stdout)

    def test_another_kernel_release_fails(self):
        r = self.run_check(self.kit(), self.bundle(krel='5.4.254-gdef'))
        self.assertEqual(r.returncode, 1)
        self.assertIn('modules are for 5.4.254-gdef', r.stderr)

    def test_a_crc_that_differs_fails(self):
        r = self.run_check(self.kit(), self.bundle(crcs=(('kfree', 0x9999),)))
        self.assertEqual(r.returncode, 1)
        self.assertIn('CRC of kfree', r.stderr)

    def test_modversions_without_any_crc_checked_fails(self):
        r = self.run_check(self.kit(), self.bundle(crcs=()))
        self.assertEqual(r.returncode, 1)
        self.assertIn('no CRC', r.stderr)

    def test_kit_config_must_be_its_own_hash(self):
        r = self.run_check(self.kit(kit_config='0' * 64), self.bundle())
        self.assertEqual(r.returncode, 1)
        self.assertIn("not the hash of the kit's .config", r.stderr)

    def test_wrong_key_fails(self):
        r = self.run_check(self.kit(), self.bundle(), key='6.18')
        self.assertEqual(r.returncode, 1)

    def test_mainline_checks_kernel_config_and_release(self):
        cfg = 'CONFIG_A=y\n# CONFIG_MODVERSIONS is not set\n'
        kit = self.kit(key='6.18', krel='6.18.67', config=cfg, symvers='')
        ok = self.bundle(krel='6.18.67', crcs=(), config=cfg, release='6.18.67')
        r = self.run_check(kit, ok, '6.18')
        self.assertEqual(r.returncode, 0, r.stderr)
        # the release after: another stable update and a changed option (what left v2026.12 without matching kits)
        newer = self.bundle(krel='6.18.68', crcs=(), config=cfg + 'CONFIG_D=y\n', release='6.18.68')
        r = self.run_check(kit, newer, '6.18')
        self.assertEqual(r.returncode, 1)
        self.assertIn('kernel.config is not the kit', r.stderr)
        self.assertIn('the bundle is kernel 6.18.68, the kit 6.18.67', r.stderr)

    def test_hash_is_the_one_the_kit_scripts_write(self):
        # make-kit.sh: grep -E '^(CONFIG_|# CONFIG_)' .config | LC_ALL=C sort | sha256sum
        f = self.d / 'config'
        f.write_text(CONFIG + 'CONFIG_a=y\n# comment\n\n')
        sh = subprocess.run(['sh', '-c', "grep -E '^(CONFIG_|# CONFIG_)' \"$1\" | LC_ALL=C sort | "
                             "{ sha256sum 2>/dev/null || shasum -a 256; } | cut -d' ' -f1", 'sh', str(f)],
                            capture_output=True, text=True).stdout.strip()
        sys.path.insert(0, str(CHECK.parent))
        spec = __import__('importlib.util').util.spec_from_file_location('ckk', CHECK)
        m = __import__('importlib.util').util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.config_hash(f.read_text()), sh)


class ReleaseHasKits(unittest.TestCase):
    """Every release: each kernel's kit is built after its kernel, checked against its bundle, signed and published."""

    def test_workflow_builds_a_kit_after_each_kernel(self):
        wf = (TOP / '.github/workflows/release.yml').read_text()
        self.assertIn('bash /k/make-kit.sh', wf)
        for key, extra in (('6.18', ''), ('7.3', '-e OUTDIR=out-7.3 ')):
            mods = wf.index('%s-v mu300-mainline:/src -v "$PWD/upstream":/work mu300-mainline-build bash /work/build-modules.sh' % extra)
            kit = wf.index('-e KEY=%s %s-v mu300-mainline:/src' % (key, extra))
            self.assertLess(mods, kit)
        # the 7.3 build takes /src/mod-build: 6.18's kit is made before it
        self.assertLess(wf.index('-e KEY=6.18'), wf.index('-e OUTDIR=out-7.3 -v mu300-mainline:/src -v "$PWD/upstream":/work mu300-mainline-build bash /work/build.sh'))
        # a cache entry from before the kits has none: the keys say they hold a kit
        for k in re.findall(r'key: (kernel-.*)', wf):
            self.assertIn('-kit-', k)

    def test_mainline_ci_builds_the_kit(self):
        self.assertIn('bash /work/make-kit.sh', (TOP / '.github/workflows/mainline.yml').read_text())

    def test_make_release_checks_and_publishes_every_kit(self):
        s = (TOP / 'tools/make-release.sh').read_text()
        for k, b in (('5.4', 'mu300-kernel'), ('6.18', 'mu300-kernel-6.18'), ('7.3', 'mu300-kernel-7.3')):
            self.assertRegex(s, r'%s:[^ ]*:%s[ ;]' % (re.escape(k), re.escape(b)))
        self.assertIn('check-kernel-kit.py', s)
        self.assertIn('[ "$PUBLISH" != --publish ]', s[s.index('MU300_NO_KERNEL_KITS'):])
        self.assertEqual(s.count('"$D"/mu300-kernel-kit-*.tar.xz'), 2)   # upload and create
        sums = [l for l in s.splitlines() if '> SHA256SUMS)' in l][0]
        self.assertIn('$xz', sums)

    def test_kit_scripts_parse_and_test_a_module(self):
        for p in ('kernel/make-kit.sh', 'upstream/make-kit.sh'):
            self.assertEqual(subprocess.run(['bash', '-n', str(TOP / p)]).returncode, 0, p)
            s = (TOP / p).read_text()
            self.assertIn('kittest.ko', s)
            self.assertIn('modinfo -F vermagic', s)
            self.assertIn('mu300-kernel-kit-', s)


if __name__ == '__main__':
    unittest.main()
