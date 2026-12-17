#!/bin/sh
# Build once for all three armsr rootfs users; reuse the existing SDK/toolchain.
set -eu
TOP=$(cd "$(dirname "$0")/.." && pwd)
VER=${UNISOC_WRT_VER:-25.12.5}
[ "$VER" = 25.12.5 ] || { echo 'Review uhttpd recipe for the selected OpenWrt release' >&2; exit 1; }
OUT=${1:-${UNISOC_UHTTPD_APKS:-$(python3 "$TOP/openwrt/uhttpd-state.py" --path)}}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
if python3 "$TOP/openwrt/uhttpd-state.py" "$OUT" >/dev/null 2>&1; then
    echo 'uhttpd: verified patched APK cache'
    exit 0
fi
stamp=$(python3 "$TOP/openwrt/uhttpd-state.py" --fingerprint)
case "$(uname -m)" in x86_64) PLAT=linux/amd64;; aarch64|arm64) PLAT=linux/arm64;; *) exit 1;; esac
docker build --platform "$PLAT" -t unisoc-hostapd-build -f "$TOP/openwrt/hostapd.Dockerfile" "$TOP/openwrt"
docker run --rm --platform "$PLAT" -v "${UNISOC_WRT_CACHE:-e5-openwrt-src}:/build" \
    -v "$TOP/openwrt:/src:ro" -v "$OUT:/out" -e "VER=$VER" -e "BUILD_ID=$stamp" \
    -e "JOBS=${UNISOC_JOBS:-4}" unisoc-hostapd-build sh /src/build-uhttpd-inner.sh
python3 "$TOP/openwrt/uhttpd-state.py" "$OUT"
