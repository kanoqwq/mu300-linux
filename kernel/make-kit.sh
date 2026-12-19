#!/bin/bash
# Make the module build kit of the vendor 5.4 kernel just built (kernel/build-all.sh): what an out-of-tree module needs
# to be built against exactly this kernel. Run inside the mu300-kbuild image with the volume the kernel was built in:
#
#   docker run --rm -v mu300-kernel:/src:ro -v "$PWD/kernel":/k:ro -v "$PWD/out":/out mu300-kbuild bash /k/make-kit.sh
#
#   /src   the volume (zte-u30air: the source, out-linux: the build), read only
#   /out   where mu300-kernel-kit-5.4.tar.xz goes (kernel/build-all.sh's out/: tools/make-release.sh takes it from there)
#
# The kit (one directory kit-5.4/; upstream/make-kit.sh says what a kit is):
#   build/              the tree 5.4's own scripts/package/builddeb packs as linux-headers (deploy_kernel_headers),
#                       with .config, Module.symvers and the headers under drivers/ and sound/ (the vendor's own
#                       headers include some of them by relative path)
#   ext/sound/drivers/  the loopback and dummy cards' sources, which this kernel does not build
#   KIT                 KEY=5.4, KREL, CONFIG, TAG (empty)
# 5.4 has modversions: a module carries the CRC of every kernel symbol it uses, and the kernel refuses one whose CRCs
# are not its own. tools/check-kernel-kit.py checks this kit's Module.symvers against the CRCs the release's modules
# carry. Before the kit is packed a test module is built against it alone (at another path) and must carry this
# kernel's vermagic, with the CRCs of this Module.symvers.
set -euo pipefail
S=/src/zte-u30air
O=/src/out-linux
W=/tmp/kit-5.4
D=$W/kit-5.4
rm -rf "$W"; mkdir -p "$D/build"
krel=$(cat "$O/include/config/kernel.release")
case $krel in 5.4.*) ;; *) echo "$O is $krel, not a 5.4 kernel" >&2; exit 1 ;; esac
(
    cd "$S"
    find . -path ./.git -prune -o \( -name 'Makefile*' -o -name 'Kconfig*' -o -name '*.pl' \) -print
    find arch/*/include include scripts -type f -o -type l
    find arch/arm64 -name module.lds -o -name Kbuild.platforms -o -name Platform
    find $(find arch/arm64 -name include -o -name scripts -type d) -type f
    # the vendor's headers include drivers' own headers by relative path (asm/io.h: ../drivers/soc/sprd/...)
    find drivers sound -name '*.h'
) | sort -u > "$W/src.list"
(cd "$S" && tar -cf - -T "$W/src.list") | (cd "$D/build" && tar -xf -)
(
    cd "$O"
    find arch/arm64/include Module.symvers include scripts -type f
) | sort -u > "$W/obj.list"
(cd "$O" && tar -cf - -T "$W/obj.list") | (cd "$D/build" && tar -xf -)
cp "$O/.config" "$D/build/.config"
mkdir -p "$D/ext/sound/drivers"
cp "$S/sound/drivers/aloop.c" "$S/sound/drivers/dummy.c" "$D/ext/sound/drivers/"
find "$D/build" \( -name '.*.cmd' -o -name '*.o' \) -delete

cfg=$(grep -E '^(CONFIG_|# CONFIG_)' "$O/.config" | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
printf 'KEY=5.4\nKREL=%s\nCONFIG=%s\nTAG=\n' "$krel" "$cfg" > "$D/KIT"
cat "$D/KIT"

# the test: a module built against the kit alone, at another path, carries this kernel's vermagic
T=$W/test && mkdir -p "$T/build" "$T/mod"
cp -a "$D/build/." "$T/build/"
cat > "$T/mod/kittest.c" <<'C'
#include <linux/module.h>
#include <linux/init.h>
#include <linux/slab.h>
static int __init kittest_init(void) { kfree(kmalloc(16, GFP_KERNEL)); return 0; }
static void __exit kittest_exit(void) { }
module_init(kittest_init);
module_exit(kittest_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("module build kit test");
C
echo 'obj-m := kittest.o' > "$T/mod/Makefile"
make -C "$T/build" ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang LD=ld.lld M="$T/mod" -j"$(nproc)" modules > "$W/test.log" 2>&1 ||
    { tail -30 "$W/test.log"; exit 1; }
vm=$(modinfo -F vermagic "$T/mod/kittest.ko")
case $vm in "$krel "*) echo "kit test module: vermagic '$vm'" ;;
    *) echo "a module built against the kit has vermagic '$vm', not $krel" >&2; exit 1 ;; esac
rm -rf "$T"

tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$W" -cf - kit-5.4 | xz -9e -T0 \
    > /out/mu300-kernel-kit-5.4.tar.xz
ls -la /out/mu300-kernel-kit-5.4.tar.xz
rm -rf "$W"
