#!/bin/bash
# Build the shim. Default: full out/shim-boot.img (needs the stock DTB).
#   IMAGE_ONLY=1 ./build.sh          -> out/Image only (for tools/a52q-pack.py)
#   ./build.sh path/to/payload.bin   -> boot.img with an XNU payload ramdisk
#
# Override the cross toolchain with CC/OBJCOPY/READELF/LD (the CI uses the
# Ubuntu aarch64-linux-gnu packages; macOS can use llvm + lld).
set -euo pipefail
cd "$(dirname "$0")"

CC=${CC:-aarch64-linux-gnu-gcc}
OBJCOPY=${OBJCOPY:-aarch64-linux-gnu-objcopy}
READELF=${READELF:-aarch64-linux-gnu-readelf}
NM=${NM:-aarch64-linux-gnu-nm}
MKB=${MKB:-mkbootimg}
BOARD=${BOARD:-a52q}

CFLAGS="-O2 -ffreestanding -nostdlib -fno-pic -mgeneral-regs-only -mstrict-align -fno-stack-protector -Wall -Wextra"
CFLAGS="$CFLAGS -DBOARD_$(echo "$BOARD" | tr a-z A-Z)=1"

mkdir -p out
for f in start.S shim.c console.c mmu.c fdt.c loader.c ufs.c; do
	$CC $CFLAGS -c $f -o out/${f%.*}.o
done
# The image runs wherever ABL puts it with no relocation pass: only the
# header's image_size (start.o, linked at 0) may be an absolute address.
abs=$($READELF -r out/shim.o out/console.o out/mmu.o out/fdt.o out/loader.o out/ufs.o | grep -c ABS64 || true)
[ "$abs" = 0 ] || { echo "error: $abs absolute relocations in C objects" >&2; exit 1; }
$CC $CFLAGS -static -T shim.ld -Wl,--build-id=none -Wl,--no-warn-rwx-segments -Wl,-N \
	out/start.o out/shim.o out/console.o out/mmu.o out/fdt.o out/loader.o out/ufs.o -o out/shim.elf
$OBJCOPY -O binary out/shim.elf out/Image
# ABL copies the file; pad to image_size so .bss/stacks exist as zeroed bytes.
size=$(( $($NM out/shim.elf | awk '$3=="_end"{print "0x"$1}') ))
truncate -s "$size" out/Image
ls -l out/Image

if [ "${IMAGE_ONLY:-0}" = 1 ]; then
	exit 0
fi

# Ramdisk: an xnu payload (tools/mkpayload.py) if given as $1, else an empty
# newc cpio (ABL dislikes a zero-size ramdisk on some builds) -> diagnostics.
if [ -n "${1:-}" ]; then
	cp "$1" out/ramdisk.bin
else
	(cd out && rm -rf rd && mkdir rd && cd rd && find . | cpio -o -H newc --quiet | gzip -9 > ../ramdisk.bin)
fi
if [ ! -f ../dtb/boot_unpacked/dtb ]; then
	echo "note: ../dtb/boot_unpacked/dtb missing; out/Image is ready, use tools/a52q-pack.py with the stock boot.img" >&2
	exit 0
fi
$MKB --header_version 2 --kernel out/Image --ramdisk out/ramdisk.bin \
	--dtb ../dtb/boot_unpacked/dtb --base 0 --kernel_offset 0x8000 --ramdisk_offset 0x1000000 \
	--tags_offset 0x100 --dtb_offset 0x1f00000 --pagesize 4096 \
	--os_version 17.0.0 --os_patch_level 2035-06 \
	--cmdline "console=null" -o out/shim-boot.img
ls -l out/Image out/shim-boot.img
