#!/usr/bin/env python3
"""Check a module build kit (kernel/make-kit.sh, upstream/make-kit.sh) against the kernel bundle of the same release.

    tools/check-kernel-kit.py KIT.tar.xz BUNDLE.tar.gz KEY

A kit is only of use when a module built against it loads into the kernel the bundle ships, so this checks that the
kit is that kernel's, by everything the bundle says about its kernel:
  * the kit is kit-KEY/ with KIT, build/.config and build/Module.symvers, and KIT names KEY;
  * KIT's CONFIG is the sha256 of the sorted CONFIG_ lines of the kit's .config, and of the bundle's kernel.config
    when it has one (the mainline bundles: what /proc/config.gz says on the device);
  * KIT's KREL is the kernel release of every module in the bundle (their vermagic) and of its kernel.release;
  * with CONFIG_MODVERSIONS (5.4): every CRC the bundle's modules carry for a symbol of the kit's Module.symvers is
    the kit's, and there are some (a module with another CRC is refused by the kernel).
Prints what it checked; exits 1 with the reasons when the kit is not the bundle's kernel's.
"""
import hashlib
import struct
import sys
import tarfile


def config_hash(text):
    lines = [l for l in text.splitlines() if l.startswith('CONFIG_') or l.startswith('# CONFIG_')]
    return hashlib.sha256(''.join(l + '\n' for l in sorted(lines, key=lambda s: s.encode())).encode()).hexdigest()


def vermagic(data):
    i = data.find(b'vermagic=')
    if i < 0:
        return None
    return data[i + 9:data.index(b'\0', i)].decode(errors='replace')


def versions(data):
    """The __versions section of an ELF64 little-endian module: (symbol, crc) pairs."""
    if data[:4] != b'\x7fELF' or data[4] != 2 or data[5] != 1:
        return
    shoff, = struct.unpack_from('<Q', data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from('<HHH', data, 0x3a)
    sh = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + i * shentsize) for i in range(shnum)]
    names = sh[shstrndx]
    for s in sh:
        if data[names[4] + s[0]:].split(b'\0', 1)[0] == b'__versions':
            for o in range(s[4], s[4] + s[5], 64):
                crc, = struct.unpack_from('<Q', data, o)
                yield data[o + 8:o + 64].split(b'\0', 1)[0].decode(), crc


def symvers(text):
    out = {}
    for l in text.splitlines():
        f = l.split('\t')
        if len(f) >= 2:
            out[f[1]] = int(f[0], 16)
    return out


def check(kit_path, bundle_path, key):
    bad = []
    with tarfile.open(kit_path, 'r:xz') as t:
        def get(name):
            try:
                return t.extractfile('kit-%s/%s' % (key, name)).read().decode()
            except (KeyError, AttributeError):
                bad.append('the kit has no kit-%s/%s' % (key, name))
                return ''
        kit = dict(l.split('=', 1) for l in get('KIT').splitlines() if '=' in l)
        kconfig = get('build/.config')
        ksyms = symvers(get('build/Module.symvers'))
    if bad:
        return bad
    if kit.get('KEY') != key:
        bad.append('KIT says KEY=%s, not %s' % (kit.get('KEY'), key))
    krel, cfg = kit.get('KREL', ''), kit.get('CONFIG', '')
    if config_hash(kconfig) != cfg:
        bad.append("KIT's CONFIG is not the hash of the kit's .config")
    modversions = 'CONFIG_MODVERSIONS=y' in kconfig.splitlines()

    rels, crcs, mods = set(), 0, 0
    with tarfile.open(bundle_path, 'r:gz') as b:
        for m in b.getmembers():
            name = m.name[2:] if m.name.startswith('./') else m.name
            if name == 'kernel.release':
                r = b.extractfile(m).read().decode().strip()
                if r != krel:
                    bad.append('the bundle is kernel %s, the kit %s' % (r, krel))
            elif name == 'kernel.config':
                if config_hash(b.extractfile(m).read().decode()) != cfg:
                    bad.append("the bundle's kernel.config is not the kit's (CONFIG differs)")
            elif name.startswith('modules/') and name.endswith('.ko') and m.isfile():
                data = b.extractfile(m).read()
                mods += 1
                v = vermagic(data)
                if v:
                    rels.add(v.split(' ', 1)[0])
                for sym, crc in versions(data):
                    if sym == 'module_layout' or sym not in ksyms:
                        continue
                    crcs += 1
                    if ksyms[sym] & 0xffffffff != crc & 0xffffffff:
                        bad.append('modules/%s: CRC of %s is not the kit\'s' % (name[8:], sym))
    if not mods:
        bad.append('the bundle has no modules/*.ko')
    if rels and rels != {krel}:
        bad.append('the bundle\'s modules are for %s, the kit for %s' % (' '.join(sorted(rels)), krel))
    if modversions and not crcs:
        bad.append('CONFIG_MODVERSIONS is on, but no CRC of the bundle\'s modules was checked against the kit')
    print('%s kit: kernel %s, config %s..., %d modules of the bundle, %d CRCs checked: %s' %
          (key, krel, cfg[:12], mods, crcs, 'not the bundle\'s kernel' if bad else 'the bundle\'s kernel'))
    return bad


def main(argv):
    if len(argv) != 4:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    bad = check(argv[1], argv[2], argv[3])
    for b in bad[:20]:
        print('  ' + b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
