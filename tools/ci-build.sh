#!/bin/bash
# Compile hosted MU300 release inputs through the existing build scripts.
set -euo pipefail
top=$(cd "$(dirname "$0")/.." && pwd)
cd "$top"
workspace=${1:?absolute CI workspace}
profile=${2:?firmware profile}
case "$profile" in
    mu300-7.2) version=7.2.8 ;;
    mu300-6.18) version=6.18.54 ;;
    *) echo "Invalid hosted build profile: $profile" >&2; exit 2 ;;
esac
python3 tools/ci-prepare.py "$workspace"

docker import --platform linux/arm64 "$workspace/downloads/openwrt.tar.gz" mu300-hosted-openwrt:25.12.5 >/dev/null
mkdir "$workspace/repair"
docker run --rm --platform linux/arm64 -v "$workspace/repair:/repair" --entrypoint /bin/sh \
    mu300-hosted-openwrt:25.12.5 -ec '
        apk add --no-cache f2fs-tools f2fsck e2fsprogs resize2fs ucode ucode-mod-fs
        mkdir -p /repair/sbin /repair/lib /repair/usr/sbin /repair/usr/bin /repair/usr/lib/ucode
        for file in sbin/fsck.f2fs sbin/resize.f2fs lib/ld-musl-aarch64.so.1 lib/libf2fs.so.10 \
                   lib/libuuid.so.1 lib/libgcc_s.so.1 usr/bin/ucode lib/libucode.so.20230711 \
                   lib/libjson-c.so.5 usr/lib/ucode/fs.so usr/sbin/resize2fs usr/sbin/e2fsck \
                   lib/libe2p.so.2 lib/libext2fs.so.2 lib/libcom_err.so.0 lib/libblkid.so.1; do
            if [ -f "/$file" ]; then
                cp -L "/$file" "/repair/$file"
            else
                cp -L "/usr/$file" "/repair/$file"
            fi
        done
    '
sh tools/build-static-helper.sh tools/logdw/logdw.c "$workspace/inputs/tools/logdw/logdw"
for helper in atd-io bt-init keys; do
    sh "tools/$helper/build.sh" "$workspace/inputs/tools/$helper"
done

docker build -t mu300-mainline-build upstream/
mkdir -p "$workspace/kernel-source" "$workspace/kernels/mu300-$version"
for build in build.sh build-modules.sh; do
    docker run --rm -e KV="$version" -e MU300_OUT_DIR=/output \
        -v "$workspace/kernel-source:/src" -v "$top/upstream:/work:ro" \
        -v "$workspace/kernels/mu300-$version:/output" mu300-mainline-build bash "/work/$build"
done
python3 upstream/check-container-support.py "$workspace/kernels/mu300-$version"

sh openwrt/build-block-mount.sh work/block-mount-mu300.apk
sh openwrt/build-hostapd.sh work/wifi-sae
sh openwrt/build-iwinfo-ap-scan.sh work/iwinfo-ap-scan
sh openwrt/build-lpac.sh "$workspace/artifacts/lpac"
sh openwrt/build-uhttpd.sh "$workspace/artifacts/uhttpd"
python3 tools/ble-decoder/build.py --output "$workspace/artifacts/bluetooth-decoder"
