#!/bin/sh
set -eu
export FORCE_UNSAFE_CONFIGURE=1
cd /build
exec 9>/build/unisoc-hostapd.lock
flock 9
[ -d openwrt/.git ] || git clone -q --depth 1 --branch "v$VER" https://git.openwrt.org/openwrt/openwrt.git openwrt
cd openwrt
[ "$(git rev-parse HEAD)" = "$(git rev-parse "v$VER^{commit}")" ] || { echo 'Unexpected OpenWrt build source' >&2; exit 1; }
P=package/network/services/uhttpd
cp /src/uhttpd/Makefile "$P/Makefile"
mkdir -p "$P/patches"
cp /src/uhttpd/*.patch "$P/patches/"
if [ ! -s .config ]; then
    printf '%s\n' 'CONFIG_TARGET_armsr=y' 'CONFIG_TARGET_armsr_armv8=y' 'CONFIG_TARGET_armsr_armv8_DEVICE_generic=y' 'CONFIG_ALL_KMODS=n' 'CONFIG_ALL_NONSHARED=n' > .config
fi
sed -i -E '/^CONFIG_PACKAGE_uhttpd[^=]*=/d' .config
printf '%s\n' 'CONFIG_PACKAGE_uhttpd=m' 'CONFIG_PACKAGE_uhttpd-mod-ubus=m' \
    'CONFIG_PACKAGE_uhttpd-mod-ucode=m' 'CONFIG_PACKAGE_uhttpd-mod-lua=m' 'CONFIG_SIGNED_PACKAGES=n' >> .config
make defconfig
grep -qx 'CONFIG_TARGET_armsr_armv8=y' .config
ls staging_dir/host/bin/openssl >/dev/null 2>&1 || make -j"$JOBS" tools/install
ls staging_dir/toolchain-*/bin/*-gcc >/dev/null 2>&1 || make -j"$JOBS" toolchain/install
make "$P/clean"
make -j"$JOBS" "$P/compile" V=s
stage=$(mktemp -d /out/.uhttpd.XXXXXX)
trap 'rm -rf "$stage"' EXIT
version='2026.11.05~93b05e0b-r1001'
for pkg in uhttpd uhttpd-mod-ubus uhttpd-mod-ucode uhttpd-mod-lua; do
    apk=$(find bin -type f -name "$pkg-$version.apk")
    [ -n "$apk" ] && [ "$(printf '%s\n' "$apk" | wc -l)" = 1 ] || { echo "Missing/ambiguous $pkg APK" >&2; exit 1; }
    cp "$apk" "$stage/"
done
(cd "$stage" && /build/openwrt/staging_dir/host/bin/apk mkndx --allow-untrusted --output packages.adb ./*.apk && sha256sum ./*.apk packages.adb > SHA256SUMS)
printf '%s\n' "$version" > "$stage/version"
printf '%s\n' "$BUILD_ID" > "$stage/build-id"
printf '%s\n' 'uhttpd 93b05e0b65d91c23c5aa8fdde378df1f174ec71d' \
    'PR #50: 2060df7cc6561320985f6f1cf9a84c4907d02da8' \
    'listen: count an already blocked listener only once' > "$stage/source-info"
cp "$stage/"*.apk "$stage/packages.adb" "$stage/SHA256SUMS" "$stage/version" "$stage/source-info" /out/
mv "$stage/build-id" /out/build-id
