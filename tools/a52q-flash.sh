#!/usr/bin/env bash
#
# a52q (Galaxy A52 4G, SM-A525F) boot image helper.
#
#   ./tools/a52q-flash.sh verify          # check the packed image against stock
#   ./tools/a52q-flash.sh pack            # stock boot.img + shim -> out/
#   ./tools/a52q-flash.sh info            # what the device reports (download mode)
#   ./tools/a52q-flash.sh probe           # write BOOT (the only normal write)
#   ./tools/a52q-flash.sh vbmeta          # permissive vbmeta, only if BOOT is refused
#   ./tools/a52q-flash.sh restore         # stock BOOT (+ stock VBMETA if we touched it)
#
# Only the BOOT partition is written in the normal flow, and VBMETA only on
# explicit request. Nothing here touches bootloader/abl/xbl/tz/hyp/devcfg/
# persist/modem or the partition table. Download mode lives in ABL, so every
# outcome of this script is recoverable.
set -euo pipefail

cd "$(dirname "$0")/.."

STOCK=backup/stock/boot.img
STOCK_VBMETA=backup/stock/vbmeta.img
# IMAGE=out/a52q-xnu-boot.img ./tools/a52q-flash.sh probe  flashes another one.
PROBE=${IMAGE:-out/a52q-probe-boot.img}
PERMISSIVE_VBMETA=out/a52q-vbmeta-disabled.img
# Heimdall 1.4.2 (the GitHub master) predates this PIT; use the ~grimler
# fork 2.x. Built here into ~/.local/bin, which may not be on PATH.
if [ -z "${HEIMDALL:-}" ]; then
	for c in heimdall "$HOME/.local/bin/heimdall" /opt/homebrew/bin/heimdall; do
		if command -v "$c" >/dev/null 2>&1; then
			HEIMDALL=$c
			break
		fi
	done
fi
HEIMDALL=${HEIMDALL:-heimdall}
CONFIRM=${CONFIRM:-}

say()  { printf '%s\n' "$*"; }
die()  { printf 'a52q-flash: %s\n' "$*" >&2; exit 1; }

need_heimdall() {
	command -v "$HEIMDALL" >/dev/null 2>&1 ||
		die "heimdall not found (set HEIMDALL=/path/to/heimdall). Odin: use $1 in the AP slot."
}

# Every write goes through this: it names the partition and the file, and
# refuses to continue unless CONFIRM=yes or the user types it out.
confirm() {
	local what=$1
	say ""
	say "  about to write: $what"
	say "  partitions NOT touched: bootloader/abl/xbl/tz/hyp/devcfg, dtbo, persist,"
	say "                          modem, userdata, GPT/PIT"
	if [ "$CONFIRM" = yes ]; then
		say "  CONFIRM=yes, continuing"
		return 0
	fi
	printf '  type "flash" to continue: '
	read -r ans
	[ "$ans" = flash ] || die "cancelled"
}

require_stock() {
	[ -f "$STOCK" ] || die "$STOCK missing (extract boot.img from the AP tar)"
}

cmd_verify() {
	require_stock
	[ -f "$PROBE" ] || die "$PROBE missing"
	[ "$PROBE" = out/a52q-probe-boot.img ] || {
		# Non-probe images (the XNU one) are checked by tools/a52q-xnu.sh.
		python3 - "$STOCK" "$PROBE" <<'EOF'
import sys
sys.path.insert(0, 'tools')
import bootimg
stock = bootimg.parse(open(sys.argv[1], 'rb').read())
img = bootimg.parse(open(sys.argv[2], 'rb').read())
ok = (img['file_size'] == stock['file_size'] and img['blobs']['dtb'] == stock['blobs']['dtb']
      and img['avb_footer'] is False)
print(f"stock : {stock['file_size']} bytes, dtb {len(stock['blobs']['dtb'])}")
print(f"image : {img['file_size']} bytes, dtb {len(img['blobs']['dtb'])}, "
      f"payload {len(img['blobs']['ramdisk'])}, avb {img['avb_footer']}")
print('dtb/size/no-footer checks', 'passed' if ok else 'FAILED')
sys.exit(0 if ok else 1)
EOF
		return
	}
	python3 - "$STOCK" "$PROBE" <<'EOF'
import gzip, sys
sys.path.insert(0, 'tools')
import bootimg
stock = bootimg.parse(open(sys.argv[1], 'rb').read())
probe = bootimg.parse(open(sys.argv[2], 'rb').read())
same = [k for k in ('kernel_addr', 'ramdisk_addr', 'tags_addr', 'dtb_addr',
                    'page_size', 'header_version', 'os_version')
        if stock[k] == probe[k]]
print(f"stock : {stock['file_size']} bytes, hdr v{stock['header_version']}, "
      f"page {stock['page_size']}, dtb {len(stock['blobs']['dtb'])}, "
      f"avb {stock['avb_footer']}")
print(f"probe : {probe['file_size']} bytes, hdr v{probe['header_version']}, "
      f"page {probe['page_size']}, dtb {len(probe['blobs']['dtb'])}, "
      f"avb {probe['avb_footer']}")
ok = True
if probe['blobs']['dtb'] != stock['blobs']['dtb']:
    print('FAIL dtb differs from stock'); ok = False
if len(same) != 7:
    print('FAIL header fields changed:', same); ok = False
if probe['file_size'] != stock['file_size']:
    print('FAIL size differs from stock'); ok = False
if gzip.decompress(probe['blobs']['kernel']) != open('shim/out/Image', 'rb').read():
    print('FAIL kernel blob is not the current shim/out/Image'); ok = False
print('dtb/header/size/kernel checks', 'passed' if ok else 'FAILED')
sys.exit(0 if ok else 1)
EOF
}

cmd_pack() {
	require_stock
	[ -f shim/out/Image ] || die "shim/out/Image missing, run shim/build.sh"
	mkdir -p out
	python3 tools/a52q-pack.py --stock "$STOCK" --kernel shim/out/Image \
		--out "$PROBE" --tar out/AP_a52q_probe.tar
	say ""
	say "Odin path: put out/AP_a52q_probe.tar in AP, options F.Reset Time only."
}

cmd_info() {
	need_heimdall out/AP_a52q_probe.tar
	"$HEIMDALL" detect || die "no device in download mode (power off, hold Vol Down + Vol Up, plug USB)"
	"$HEIMDALL" print-pit --no-reboot | sed -n '1,40p'
}

cmd_probe() {
	need_heimdall out/AP_a52q_probe.tar
	cmd_verify
	say ""
	say "Put the phone in download mode first: power off, hold Vol Down + Vol Up"
	say "and plug USB-C into this Mac. Then press Enter."
	read -r _
	"$HEIMDALL" detect || die "no device in download mode"
	confirm "BOOT <- $PROBE (probe shim)"
	"$HEIMDALL" flash --BOOT "$PROBE" --no-reboot --verbose
	say ""
	say "If it boots the shim, photograph the two screens (DTB dump, quadrants)."
	say "If the screen stays on the Samsung logo and nothing appears, force-reboot"
	say "with Vol Down + Power for 10s and restore:  ./tools/a52q-flash.sh restore"
}

cmd_vbmeta() {
	need_heimdall out/AP_a52q_probe.tar
	[ -f "$STOCK_VBMETA" ] || die "$STOCK_VBMETA missing"
	[ -f "$PERMISSIVE_VBMETA" ] || die "$PERMISSIVE_VBMETA missing"
	say "Stock vbmeta flags/descriptors authenticate the *original* boot image."
	say "This replaces it with an unsigned vbmeta whose flags disable verification."
	say "Restoring: ./tools/a52q-flash.sh restore also writes stock vbmeta back."
	confirm "VBMETA <- $PERMISSIVE_VBMETA (verification disabled)"
	"$HEIMDALL" flash --VBMETA "$PERMISSIVE_VBMETA" --no-reboot --verbose
}

cmd_restore() {
	need_heimdall "$STOCK"
	require_stock
	confirm "BOOT <- $STOCK (stock, unlocks are untouched)"
	"$HEIMDALL" flash --BOOT "$STOCK" --no-reboot
	if [ "$CONFIRM" = yes ] || [ "${RESTORE_VBMETA:-}" = yes ]; then
		[ -f "$STOCK_VBMETA" ] && "$HEIMDALL" flash --VBMETA "$STOCK_VBMETA" --no-reboot
	fi
	say "Stock BOOT written. A full Odin/Heimdall firmware flash of AP+BL+CP+CSC"
	say "is the guaranteed way back to a clean Android install."
}

case ${1:-} in
	verify)  cmd_verify  ;;
	pack)    cmd_pack    ;;
	info)    cmd_info    ;;
	probe)   cmd_probe   ;;
	vbmeta)  cmd_vbmeta  ;;
	restore) cmd_restore ;;
	*)
		sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
		exit 1
		;;
esac
