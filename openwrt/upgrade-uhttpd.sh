#!/bin/sh
# Build-time only: update the HTTP server and its installed plugins together.
# 3c48b9e17d2086f9756b97e5825c2ebdf3ed233a releases the successful SSE
# subscription's client reference. The official 60f64bec release contains it.
set -eu
root=${1:-/}
mode=${2:-install}
case "$mode" in install|check) ;; *) exit 2 ;; esac
db="$root/lib/apk/db/installed"
[ -f "$db" ] || { echo 'Missing target APK database' >&2; exit 1; }
minimum='2026.08.03~60f64bec-r1'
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
server=$(version uhttpd)
for package in $packages; do
    current=$(version "$package")
    if [ -z "$current" ]; then
        needs_update=1
    elif [ "$(apk version --test "$current" "$minimum")" = '<' ] || [ "$current" != "$server" ]; then
        needs_update=1
    fi
done
if [ "$needs_update" = 1 ]; then
    [ "$mode" = install ] || { echo 'uhttpd/SSE packages need the official connection cleanup fix' >&2; exit 1; }
    # Only distribution feeds and these packages; no system-wide apk upgrade,
    # service starts, changes to HTTP configuration, or kernel package changes.
    feeds="$root/etc/apk/repositories.d/distfeeds.list"
    [ -s "$feeds" ] || { echo 'Missing distribution feeds for uhttpd update' >&2; exit 1; }
    apk --root "$root" --repositories-file "$feeds" update
    apk --root "$root" --repositories-file "$feeds" --scripts=no --commit-hooks=no \
        add --upgrade $packages
fi
server=$(version uhttpd)
for package in $packages; do
    current=$(version "$package")
    [ -n "$current" ] && [ "$current" = "$server" ] && \
        [ "$(apk version --test "$current" "$minimum")" != '<' ] || {
        echo "uhttpd update incomplete: $package" >&2; exit 1;
    }
done
echo "uhttpd/SSE cleanup verified: $server ($packages)"
