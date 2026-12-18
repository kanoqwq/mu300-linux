#!/bin/sh
# Build/staging only: install the reviewed core and matching existing plugins.
set -eu
root=${1:-/}
mode=${2:-install}
artifacts=${3:-/uhttpd-apks}
case "$mode" in install|check) ;; *) exit 2 ;; esac
db="$root/lib/apk/db/installed"
[ -f "$db" ] || { echo 'Missing target APK database' >&2; exit 1; }
[ -s "$artifacts/version" ] || { echo 'Missing patched uhttpd APK set; run openwrt/build-uhttpd.sh' >&2; exit 1; }
(cd "$artifacts" && sha256sum -c SHA256SUMS >/dev/null)
required=$(cat "$artifacts/version")
version() {
    awk -v package="$1" 'BEGIN { RS=""; FS="\n" }
        { name=""; value=""; for (i=1;i<=NF;i++) {
            if ($i ~ /^P:/) name=substr($i,3);
            if ($i ~ /^V:/) value=substr($i,3);
        } if (name==package) print value; }' "$db"
}
packages='uhttpd uhttpd-mod-ubus'
for package in uhttpd-mod-ucode uhttpd-mod-lua; do
    [ -z "$(version "$package")" ] || packages="$packages $package"
done
needs_update=0
for package in $packages; do
    [ "$(version "$package")" = "$required" ] || needs_update=1
    file="$artifacts/$package-$required.apk"
    [ -s "$file" ] || { echo "Missing patched $package APK" >&2; exit 1; }
done
if [ "$needs_update" = 1 ]; then
    [ "$mode" = install ] || { echo 'uhttpd request-body/listener fix is missing or plugins differ' >&2; exit 1; }
    # No system-wide upgrade, target service hooks or kernel metadata changes.
    feeds="$root/etc/apk/repositories.d/distfeeds.list"
    [ -s "$feeds" ] || { echo 'Missing distribution feeds for uhttpd dependencies' >&2; exit 1; }
    saved=$(mktemp -d)
    trap 'rm -rf "$saved"' EXIT
    # APK may replace an unmodified distribution default. This is a component
    # fix: retain even that exact existing HTTP configuration in prepared roots.
    [ ! -f "$root/etc/config/uhttpd" ] || cp -p "$root/etc/config/uhttpd" "$saved/uhttpd"
    apk --root "$root" --repositories-file "$feeds" update
    # Named constraints through a local index avoid apk add file.apk inserting
    # exact version pins into world. The target's installed plugins stay paired.
    apk --root "$root" --repositories-file "$feeds" --repository "$artifacts/packages.adb" \
        --scripts=no --commit-hooks=no add --upgrade --allow-untrusted $packages
    [ ! -f "$saved/uhttpd" ] || cp -p "$saved/uhttpd" "$root/etc/config/uhttpd"
fi
for package in $packages; do
    [ "$(version "$package")" = "$required" ] || { echo "uhttpd update incomplete: $package" >&2; exit 1; }
done
echo "uhttpd body timeout/listener/SSE fixes verified: $required ($packages)"
