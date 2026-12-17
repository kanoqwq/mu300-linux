#!/usr/bin/env python3
"""Build-only source and artifact checks for the shared uhttpd APK set."""
import hashlib
import json
import os
from pathlib import Path
import sys

TOP = Path(__file__).resolve().parents[1]
VERSION = '2026.11.05~93b05e0b-r1001'
PACKAGES = ('uhttpd', 'uhttpd-mod-ubus', 'uhttpd-mod-ucode', 'uhttpd-mod-lua')
FILES = ('openwrt/build-uhttpd.sh', 'openwrt/build-uhttpd-inner.sh',
         'openwrt/uhttpd-state.py', 'openwrt/hostapd.Dockerfile',
         'openwrt/uhttpd/Makefile', 'openwrt/uhttpd/901-client-body-timeout.patch',
         'openwrt/uhttpd/902-listener-block-once.patch')


def fingerprint():
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(name.encode()+b'\0'+(TOP/name).read_bytes().replace(b'\r\n', b'\n')+b'\0')
    return digest.hexdigest()


def artifact_path():
    config = Path(os.environ.get('E5_BUILD_LAYOUT',
                    os.environ.get('U30PRO_BUILD_CONFIG', TOP/'tools/build-layout.json')))
    data = json.loads(config.read_text())
    if 'extends' in data:
        if data['extends'] != 'build-layout.json' or config.resolve().parent != TOP/'tools':
            raise ValueError('Unsupported build layout extension')
        data = {**json.loads((TOP/'tools/build-layout.json').read_text()), **data}
    workspace = os.environ.get('OPENWRT_BUILD_WORKSPACE',
                  os.environ.get('U30PRO_WORKSPACE',
                    os.environ.get('UNISOC_WORKSPACE', str(Path.home()/'openwrt-build'))))
    return Path(data['uhttpd_apks'].format(workspace=workspace, repo=str(TOP)))


def inspect(directory):
    directory = Path(directory)
    if (directory/'build-id').read_text().strip() != fingerprint():
        raise ValueError('uhttpd inputs changed; run openwrt/build-uhttpd.sh')
    if (directory/'version').read_text().strip() != VERSION:
        raise ValueError('Unexpected uhttpd APK version')
    expected = {name+'-'+VERSION+'.apk' for name in PACKAGES}
    expected.add('packages.adb')
    files = {}
    for line in (directory/'SHA256SUMS').read_text().splitlines():
        digest, name = line.split()
        name = name.removeprefix('./')
        if name not in expected or name in files:
            raise ValueError('Unexpected/duplicate uhttpd APK: '+name)
        if hashlib.sha256((directory/name).read_bytes()).hexdigest() != digest:
            raise ValueError('uhttpd APK checksum mismatch: '+name)
        files[name] = digest
    if set(files) != expected:
        raise ValueError('Incomplete uhttpd APK set')
    return {'version': VERSION, 'apks': files, 'source_fingerprint': fingerprint()}


if __name__ == '__main__':
    if sys.argv[1:] == ['--path']:
        print(artifact_path())
    elif sys.argv[1:] == ['--fingerprint']:
        print(fingerprint())
    else:
        print(json.dumps(inspect(sys.argv[1])))
