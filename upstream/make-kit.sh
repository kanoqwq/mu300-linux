#!/bin/bash
# Make the module build kit of the mainline kernel just built (build.sh, then build-modules.sh): what an out-of-tree
# module needs to be built against exactly this kernel, and nothing else. Run inside the mu300-mainline-build
# container, right after build-modules.sh and before another kernel is built in the same volume (/src/mod-build is
# shared by the kernels):
#
#   docker run --rm -e KV=6.18.67 -e KEY=6.18 [-e OUTDIR=out-7.3] -v mu300-mainline:/src -v "$PWD/upstream":/work \
#       mu300-mainline-build bash /work/make-kit.sh
#
# It writes /work/$OUTDIR/mu300-kernel-kit-$KEY.tar.xz (one directory kit-$KEY/), which tools/make-release.sh checks
# against the kernel bundle (tools/check-kernel-kit.py) and publishes beside it:
#   build/          the kernel's own external-module tree (scripts/package/install-extmod-build: headers, scripts,
#                   Module.symvers, include/config, include/generated) with .config, and vmlinux without its DWARF
#                   (the base a module's BTF is made against)
#   ext/sprd_modem/ the modem stack's headers and Module.symvers, as build-modules.sh built them for this kernel (a
#                   module that calls its exports links against them)
#   ext/wcn_bsp/    the headers the modem stack's headers include
#   ext/dma/        the kernel's virt-dma.c, virt-dma.h and dmaengine.h, for a DMA driver that compiles them in
#   ext/sound/      the kernel's ASoC core (soc/), compress layer (core/) and loopback and dummy cards (drivers/),
#                   which this kernel does not build: a sound driver out of tree brings them as its own modules
#   KIT             KEY, KREL (uname -r), CONFIG (the sha256 of the sorted CONFIG_ lines of .config: what
#                   /proc/config.gz says on the device), TAG (empty: the release fills in nothing here)
# Before the kit is packed, a test module is built against it as a module out of tree would be (the kit's build/ at
# another path, no access to the tree) and its vermagic must be this kernel's: a kit that cannot build a module that
# loads stops the release here.
set -euo pipefail
KV=${KV:?KV: the kernel version build.sh built}
KEY=${KEY:?KEY: 6.18 or 7.3}
K=/src/linux-$KV
O=/src/out-$KV
OUT=/work/${OUTDIR:-out}
MB=/src/mod-build
W=/tmp/kit-$KEY
D=$W/kit-$KEY
rm -rf "$W"; mkdir -p "$D/build" "$D/ext/dma" "$D/ext/sprd_modem" "$D/ext/wcn_bsp" "$D/ext/sound/soc" "$D/ext/sound/core" \
    "$D/ext/sound/drivers"
krel=$(cat "$O/include/config/kernel.release")
# (a mainline release's tree is linux-7.3, its kernel release 7.3.0)
[ "$krel" = "$KV" ] || [ "$krel" = "$KV.0" ] || { echo "$O is $krel, not $KV" >&2; exit 1; }
case $krel in "$KEY".*) ;; *) echo "$O is $krel, not a $KEY kernel" >&2; exit 1 ;; esac

# the kernel's own recipe for a tree to build modules against
(cd "$O" && srctree=$K objtree=$O SRCARCH=arm64 KBUILD_EXTMOD= CC=gcc HOSTCC=gcc MAKE=make \
    sh "$K/scripts/package/install-extmod-build" "$D/build")
cp "$O/.config" "$D/build/.config"
strip --strip-debug -o "$D/build/vmlinux" "$O/vmlinux"

# the modem stack as build-modules.sh built it for this kernel: its Module.symvers must be of this kernel's build
for m in wcn_bsp sprd_modem; do
    [ -f "$MB/$m/Module.symvers" ] || { echo "$MB/$m has no Module.symvers: run build-modules.sh first" >&2; exit 1; }
    v=$(find "$MB/$m" -name '*.ko' -print -quit)
    [ -n "$v" ] && modinfo -F vermagic "$v" | grep -q "^$krel " ||
        { echo "$MB/$m was not built for $krel (another kernel's build-modules.sh ran since)" >&2; exit 1; }
done
cp "$MB/sprd_modem/Module.symvers" "$D/ext/sprd_modem/Module.symvers"
cp -r "$MB/sprd_modem/kinclude" "$D/ext/sprd_modem/kinclude"
cp -r "$MB/wcn_bsp/kinclude" "$D/ext/wcn_bsp/kinclude"
cp "$K/drivers/dma/virt-dma.c" "$K/drivers/dma/virt-dma.h" "$K/drivers/dma/dmaengine.h" "$D/ext/dma/"
cp "$K"/sound/soc/soc-*.c "$D/ext/sound/soc/"
cp "$K/sound/core/compress_offload.c" "$D/ext/sound/core/"
cp "$K/sound/drivers/aloop.c" "$K/sound/drivers/dummy.c" "$D/ext/sound/drivers/"

cfg=$(grep -E '^(CONFIG_|# CONFIG_)' "$O/.config" | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
printf 'KEY=%s\nKREL=%s\nCONFIG=%s\nTAG=\n' "$KEY" "$krel" "$cfg" > "$D/KIT"
cat "$D/KIT"

# the test: a module built against the kit alone, at another path, must carry this kernel's vermagic
T=$W/test && mkdir -p "$T/build" "$T/mod"
cp -a "$D/build/." "$T/build/"
cat > "$T/mod/kittest.c" <<'C'
#include <linux/module.h>
#include <linux/init.h>
static int __init kittest_init(void) { return 0; }
static void __exit kittest_exit(void) { }
module_init(kittest_init);
module_exit(kittest_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("module build kit test");
C
echo 'obj-m := kittest.o' > "$T/mod/Makefile"
make -C "$T/build" ARCH=arm64 M="$T/mod" -j"$(nproc)" modules > "$W/test.log" 2>&1 || { tail -30 "$W/test.log"; exit 1; }
vm=$(modinfo -F vermagic "$T/mod/kittest.ko")
case $vm in "$krel "*) echo "kit test module: vermagic '$vm'" ;;
    *) echo "a module built against the kit has vermagic '$vm', not $krel" >&2; exit 1 ;; esac
rm -rf "$T"

# a fixed order, owner and time: the same tree makes the same kit
mkdir -p "$OUT"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$W" -cf - "kit-$KEY" | xz -9e -T0 \
    > "$OUT/mu300-kernel-kit-$KEY.tar.xz"
ls -la "$OUT/mu300-kernel-kit-$KEY.tar.xz"
rm -rf "$W"
