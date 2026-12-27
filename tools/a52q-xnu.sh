#!/usr/bin/env bash
#
# Build the XNU boot image for the a52q:
#   kernel Mach-O -> ADT (mkadt --board a52q) -> shim payload (mkpayload)
#   -> BOOT image + Odin tar (a52q-pack --payload).
#
#   ./tools/a52q-xnu.sh KERNEL [--cmdline "..."] [--ramdisk IMAGE] [--adt ADT] [--tag NAME]
#
# KERNEL is the Mach-O from CI (artifact "xnu-kernel": kernel.development,
# or kernel.release for a RELEASE build). Output:
#   out/a52q.adt                 the Apple device tree handed to xnu
#   out/payload-a52q.bin         what the shim's loader_boot() copies + jumps to
#   out/a52q-xnu-boot.img        flash to BOOT
#   out/AP_a52q_xnu.tar          same, for Odin's AP slot
#
# The stock boot.img is the restore path and is never modified.
set -euo pipefail

cd "$(dirname "$0")/.."

KERNEL=${1:-}
shift || true
[ -n "$KERNEL" ] && [ -f "$KERNEL" ] || {
	printf 'usage: %s KERNEL [--cmdline "..."] [--tag NAME]\n' "$0" >&2
	exit 2
}

# Defaults: 6 cores like sweet's working image, console left on the panel (a
# panic before the fb driver is up still prints), touch/keys off until the
# Zinitix/PM6150 paths are written.
CMDLINE=${CMDLINE:-"cpus=6 sweetfb_noconsole=0 sweettouch=0 sweetkeys=0"}
TAG=a52q
RAMDISK=
ADT=out/a52q.adt
while [ $# -gt 0 ]; do
	case $1 in
	--cmdline) CMDLINE=$2; shift 2 ;;
	--ramdisk) RAMDISK=$2; shift 2 ;;
	--adt)     ADT=$2; shift 2 ;;
	--tag)     TAG=$2; shift 2 ;;
	*) printf 'unknown argument: %s\n' "$1" >&2; exit 2 ;;
	esac
done

STOCK=backup/stock/boot.img
PAYLOAD=out/payload-a52q.bin
BOOTIMG=out/a52q-xnu-boot.img
TAR=out/AP_a52q_xnu.tar

[ -f "$STOCK" ] || { printf 'missing %s (extract it from the AP tar)\n' "$STOCK" >&2; exit 1; }
[ -f shim/out/Image ] || { printf 'missing shim/out/Image, run shim/build.sh\n' >&2; exit 1; }
mkdir -p out

if [ "${ADT_BUILT:-}" != 1 ]; then
	printf '== ADT (--board a52q)\n'
	python3 tools/mkadt.py "$ADT" --board a52q
fi

printf '== payload\n'
if [ -n "$RAMDISK" ]; then
	[ -f "$RAMDISK" ] || { printf 'missing ramdisk %s\n' "$RAMDISK" >&2; exit 1; }
	python3 tools/mkpayload.py "$KERNEL" "$ADT" "$PAYLOAD" --cmdline "$CMDLINE" --ramdisk "$RAMDISK"
else
	python3 tools/mkpayload.py "$KERNEL" "$ADT" "$PAYLOAD" --cmdline "$CMDLINE"
fi

printf '== boot image\n'
python3 tools/a52q-pack.py --stock "$STOCK" --kernel shim/out/Image \
	--payload "$PAYLOAD" --out "$BOOTIMG" --tar "$TAR"

printf '\n== summary\n'
python3 - "$BOOTIMG" "$PAYLOAD" "$KERNEL" <<'EOF'
import os, sys
sys.path.insert(0, 'tools')
import bootimg
img, payload, kernel = sys.argv[1:4]
p = bootimg.parse(open(img, 'rb').read())
print(f"kernel   {os.path.getsize(kernel)} bytes ({os.path.basename(kernel)})")
print(f"payload  {os.path.getsize(payload)} bytes (in the ramdisk slot)")
print(f"image    {p['file_size']} bytes, dtb {len(p['blobs']['dtb'])}, "
      f"ramdisk {len(p['blobs']['ramdisk'])}, avb {p['avb_footer']}")
assert p['file_size'] == 100663296, 'image is not the full 96 MiB BOOT partition'
assert p['avb_footer'] is False, 'stale AVB footer survived'
EOF

printf '\nFlash with:  IMAGE=%s ./tools/a52q-flash.sh probe\n' "$BOOTIMG"
printf 'Restore with: ./tools/a52q-flash.sh restore\n'
