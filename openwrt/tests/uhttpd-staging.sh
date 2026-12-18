#!/bin/sh
# Inside an isolated ARM64 container. A thin fixture tests apk --root /target
# and its external local repository without duplicating a complete rootfs.
set -eu
root=/tmp/uhttpd-target
mkdir -p "$root/etc/config" "$root/lib/apk" "$root/usr/sbin" "$root/root"
cp -a /etc/apk "$root/etc/"
cp -a /lib/apk/db "$root/lib/apk/"
cp -p /etc/config/uhttpd "$root/etc/config/uhttpd"
cp -p /usr/sbin/uhttpd "$root/usr/sbin/uhttpd"
printf 'user data\n' > "$root/root/personal"
cp -p "$root/etc/apk/world" /tmp/world.before
cp -p "$root/etc/config/uhttpd" /tmp/config.before
sh /source/upgrade-uhttpd.sh "$root"
sh /source/upgrade-uhttpd.sh "$root" check
cmp /tmp/world.before "$root/etc/apk/world"
cmp /tmp/config.before "$root/etc/config/uhttpd"
[ "$(cat "$root/root/personal")" = 'user data' ]
if cmp /usr/sbin/uhttpd "$root/usr/sbin/uhttpd" >/dev/null; then
    echo 'Target root still contains the old uhttpd' >&2
    exit 1
fi
sha256sum "$root/usr/sbin/uhttpd" "$root/lib/apk/db/installed" >/tmp/staged.sha
sh /source/upgrade-uhttpd.sh "$root"
sha256sum -c /tmp/staged.sha
echo 'PASS separate target root, external local APK repository, default config/world/data preservation and idempotence'
