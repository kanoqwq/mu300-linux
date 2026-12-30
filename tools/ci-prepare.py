#!/usr/bin/env python3
"""Register the public, reusable inputs for a hosted MU300 build."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tarfile
import urllib.request
import zipfile
import zlib

TOP = Path(__file__).resolve().parents[1]
OPENWRT_URL = ('https://downloads.openwrt.org/releases/25.12.5/targets/armsr/armv8/'
               'openwrt-25.12.5-armsr-armv8-rootfs.tar.gz')
OPENWRT_SHA256 = '493336e176fdc1d6a377763e87a58c5854c24f51e83e586b209783e4bb648d42'
UPSTREAM_ZIP = ('https://github.com/dikeckaan/mu300-linux/releases/download/v2026.12.21.1/'
                'mu300-magisk-v2026.12.21.1-openwrt-k5.4.zip')
UPSTREAM_SHA256 = '4cdefb46dbd98d9fe729e859eea5bf1f0ee5a634e0864d8f93cd8be2d2d5ede5'
PLATFORMS = {'windows': 'windows-x64', 'macos-arm64': 'macos-arm64', 'android': 'android-aarch64'}


def download(url, sha256, path):
    if not url.startswith('https://') or not re.fullmatch(r'[0-9a-f]{64}', sha256):
        raise ValueError('Download requires a verified HTTPS source and SHA-256')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.partial')
    if not path.exists():
        subprocess.run(['curl', '--fail', '--location', '--retry', '5', '--proto', '=https',
                        '--proto-redir', '=https', '-o', str(temporary), url], check=True)
    candidate = path if path.exists() else temporary
    digest = hashlib.sha256()
    with candidate.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        raise ValueError('Hosted input checksum mismatch: ' + candidate.name)
    if candidate != path:
        candidate.rename(path)
    return path


def template(directory):
    with gzip.open(TOP/'tools/ci-templates/mu300.gz', 'rb') as source:
        boot = source.read(64 << 20)
        misc = source.read(4096)
        if len(boot) != 64 << 20 or len(misc) != 4096 or source.read(1):
            raise ValueError('Unexpected public template length')
    offset, size = struct.unpack_from('>QQ', boot, len(boot)-44)
    if (boot[:8] != b'ANDROID!' or struct.unpack_from('<II', boot, 8) != (0, 0) or
            struct.unpack_from('<I', boot, 40)[0] != 4 or boot[-64:-60] != b'AVBf' or
            offset != 4096 or not 256 <= size <= 65536 or boot[offset:offset+4] != b'AVB0' or
            any(boot[44:offset]) or any(boot[offset+size:-64])):
        raise ValueError('Public template contains a donor payload or has an invalid header')
    control = misc[2048:2080]
    if (control[4:8] != b'BCAB' or zlib.crc32(control[:28]) != struct.unpack_from('<I', control, 28)[0]
            or any(misc[:2048]) or any(misc[2080:])):
        raise ValueError('Public misc template contains data outside boot control')
    directory.mkdir(parents=True)
    (directory/'boot_a.img').write_bytes(boot)
    (directory/'misc-head.bin').write_bytes(misc)


def busybox(workspace, destination):
    package = download(UPSTREAM_ZIP, UPSTREAM_SHA256, workspace/'downloads/upstream-magisk.zip')
    with zipfile.ZipFile(package) as archive:
        entries = [member for member in archive.infolist()
                   if member.filename == 'mu300/busybox' and 0 < member.file_size < 8 << 20]
        if len(entries) != 1:
            raise ValueError('Public Magisk ZIP is missing the expected static BusyBox')
        with archive.open(entries[0]) as source, destination.open('xb') as target:
            shutil.copyfileobj(source, target)
    destination.chmod(0o755)


def prepare_installers(workspace):
    commit = subprocess.check_output(['git', '-C', str(TOP/'installer'), 'rev-parse', 'HEAD'], text=True).strip()
    expected = subprocess.check_output(['git', '-C', str(TOP), 'ls-tree', 'HEAD', 'installer'], text=True).split()[2]
    if commit != expected:
        raise ValueError('Installer checkout must match the firmware gitlink')
    tag = 'build-tools-' + commit[:7]
    api = 'https://api.github.com/repos/kanoqwq/openwrt-tools/releases/tags/' + tag
    request = urllib.request.Request(api, headers={'User-Agent': 'MU300-hosted-build', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=45) as stream:
        release = json.load(stream)
    if release.get('draft') or release['tag_name'] != tag:
        raise ValueError('Expected a public installer release for the pinned commit')
    for platform, variant in PLATFORMS.items():
        name = 'installer-' + variant + '-' + commit[:7] + '.tar.gz'
        matches = [asset for asset in release['assets'] if asset['name'] == name]
        url = 'https://github.com/kanoqwq/openwrt-tools/releases/download/' + tag + '/' + name
        if len(matches) != 1 or matches[0]['browser_download_url'] != url:
            raise ValueError('Missing official installer build: ' + name)
        prefix, _, checksum = (matches[0].get('digest') or '').partition(':')
        if prefix != 'sha256' or not checksum:
            raise ValueError('Missing installer SHA-256: ' + name)
        path = download(url, checksum, workspace/'downloads'/name)
        root = workspace/'installers'/platform
        root.mkdir(parents=True)
        with tarfile.open(path) as archive:
            archive.extractall(root, filter='data')
        for file in root.rglob('*'):
            if file.is_file() and not file.is_symlink() and file.stat().st_mtime < 315619200:
                os.utime(file, (315619200, 315619200))


def prepare(workspace):
    template(workspace/'inputs/dumps')
    busybox(workspace, workspace/'inputs/busybox')
    download(OPENWRT_URL, OPENWRT_SHA256, workspace/'downloads/openwrt.tar.gz')
    layout = json.loads((TOP/'tools/build-layout.json').read_text())
    layout.update(inputs='{workspace}/inputs', desktop_tools='{workspace}/repair')
    (workspace/'hosted.json').write_text(json.dumps(layout, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--installers', action='store_true', help='fetch the native installers only')
    args = parser.parse_args()
    action = prepare_installers if args.installers else prepare
    action(args.workspace.resolve())
