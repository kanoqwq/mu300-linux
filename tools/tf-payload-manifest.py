#!/usr/bin/env python3
"""Validate a TF payload at packaging time; emit size/inode and integrity data."""
import argparse
import hashlib
import posixpath
import tarfile
from pathlib import Path


DEVICE_FIRMWARE = {
    'wcnmodem.bin', 'gnssmodem.bin', 'wifi_board_config.ini', 'wifi_board_config_ab.ini',
    'bt_configure_pskey.ini', 'bt_configure_rf.ini',
}


def manifest(stage, *, generic_device_runtime=False):
    stage = Path(stage)
    members = {}
    kib = 0
    with tarfile.open(stage / 'mu300-openwrt.tar.gz', 'r:gz') as archive:
        for m in archive:
            name = posixpath.normpath(m.name)
            if name.startswith('/') or name == '..' or name.startswith('../'):
                raise ValueError(f'unsafe archive path: {m.name}')
            if generic_device_runtime and (
                    name == 'opt/mu300/android' or name.startswith('opt/mu300/android/') or
                    name.startswith('lib/firmware/') and posixpath.basename(name) in DEVICE_FIRMWARE):
                raise ValueError(f'generic firmware contains a device runtime file: {name}')
            # Do not extract through a parent symlink, whatever archive order.
            members[name] = m
            kib += ((m.size + 4095) // 4096) * 4 if m.isfile() else 4
        for name in members:
            parent = posixpath.dirname(name)
            while parent and parent != '.':
                if parent in members and members[parent].issym():
                    raise ValueError(f'archive entry traverses symlink: {name}')
                parent = posixpath.dirname(parent)
        # network is generated on first boot; its defaults, not an already
        # materialized /etc/config/network, must exist in a fresh rootfs.
        for name in ('bin/busybox', 'sbin/procd', 'etc/uci-defaults/90-mu300', 'etc/init.d/mu300-vendor'):
            if name not in members or not members[name].isfile() or not members[name].size:
                raise ValueError(f'missing boot-critical file: {name}')
        if 'sbin/init' not in members:
            raise ValueError('missing sbin/init')
        # Readback checks cover the boot-critical regular files, unaffected by
        # device-specific hotspot/password/fstab edits during installation.
        with (stage / 'rootfs-critical.sha256').open('w', newline='\n') as checks:
            for name in ('bin/busybox', 'sbin/procd', 'etc/init.d/mu300-vendor'):
                digest = hashlib.sha256(archive.extractfile(members[name]).read()).hexdigest()
                checks.write(f'{digest}  {name}\n')
    # Space for vendor runtime, metadata and configuration; inode count is
    # explicit at format time, so a small card need not be limited to 1 inode/MiB.
    (stage / 'rootfs.requirements').write_text(
        f'{kib + max(kib // 4, 262144)} {len(members) + 16384}\n', encoding='ascii', newline='\n')
    names = ['mu300-openwrt.tar.gz', 'boot-linux.img', 'rootfs.requirements', 'rootfs-critical.sha256',
             'android-bootchain.sh', 'bootchain.sh']
    with (stage / 'payload.sha256').open('w', newline='\n') as checks:
        for name in names:
            with (stage / name).open('rb') as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            checks.write(f'{digest.hexdigest()}  {name}\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('--generic-device-runtime', action='store_true')
    args = parser.parse_args()
    manifest(args.stage, generic_device_runtime=args.generic_device_runtime)
