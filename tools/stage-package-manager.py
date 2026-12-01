#!/usr/bin/env python3
"""Default LuCI APK installs to allow-untrusted; retain the stock dispatcher."""
import argparse
from pathlib import Path
import re


def transform(source):
    pattern = r'(^[ \t]*install\)[ \t]*\n[ \t]*action=)"add(?: --allow-untrusted)?"'
    updated, count = re.subn(pattern, r'\1"add --allow-untrusted"', source, flags=re.M)
    if count != 1:
        raise ValueError('Unsupported LuCI APK install branch; review package-manager-call')
    return updated


def stage(root):
    path = Path(root) / 'usr/libexec/package-manager-call'
    if path.is_symlink():
        raise ValueError('Package manager script must be a regular image file')
    original = path.read_text(encoding='utf-8')
    updated = transform(original)
    if updated != original:
        path.write_bytes(updated.encode())
    return updated != original


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    print('LuCI APK install default: ' + ('updated' if stage(args.root) else 'current'))
