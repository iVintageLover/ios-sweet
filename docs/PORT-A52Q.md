# Porting ios-sweet to the Galaxy A52 4G (`a52q`, SM-A525F)

Status: **bring-up scaffolding ready; no boot on hardware yet.** This document
records the target's hardware, what has been changed in this tree, and the
exact first-boot procedure. Every claim below is labelled either *from the
vendor kernel sources* or *unknown until the probe boot*.

## Why this port is plausible

`a52q` is Qualcomm **SM7125 (Snapdragon 720G)**, the sibling of sweet's
**SM7150 (Snapdragon 732G)**. Both are "atoll"-generation SoCs with the same
Qualcomm boot architecture, and the addresses ios-sweet depends on match the
A52's vendor device tree:

| Item | sweet (SM7150) | a52q (SM7125) | Source |
| --- | --- | --- | --- |
| GIC distributor | `0x17a00000` | `0x17a00000` | `atoll.dtsi` |
| GIC redistributors | `0x17a60000` + 8×`0x20000` | same | `atoll.dtsi` |
| Arch timer | 19.2 MHz, virt PPI 3 → INTID 19 | same | `atoll.dtsi` timer node |
| UFS host | `ufshc@1d84000` | `ufshc@1d84000` (+ ICE `1d90000`) | `atoll.dtsi` |
| Continuous splash FB | `0x9c000000`, 1080×2400, stride 4320 | `0x9c000000`, size `0x1700000` | `atoll.dtsi`, `atoll-sec-common.dtsi` |
| Touch QUP | GENI SE7 `0xa84000` | GENI SE7 `0xa84000` | `atoll-qupv3.dtsi` |
| CPU | 6× A55 + 2× A76, MPIDR Aff1 0..7 | 6× Kryo 465 Silver + 2× Gold, same layout | `atoll.dtsi` |
| PSCI conduit | `smc` | `smc` (Qualcomm) | expected |

That is why this port starts from the sweet kernel patches almost unchanged:
the first real differences are the display panel, the touch controller and the
Samsung flashing flow.

## Target hardware (Galaxy A52 4G, SM-A525F)

From `LineageOS/android_kernel_samsung_sm7125` (`atoll-sec-a52q*` overlays)
and the LineageOS wiki:

- SoC: SM7125, Snapdragon 720G. 2× Cortex-A76 @ 2.3 GHz + 6× Cortex-A55
  @ 1.8 GHz, Adreno 618.
- RAM: 4/6/8 GB variants. ios-sweet wants the high bank above 4 GiB, so the
  6/8 GB variants are the realistic targets.
- Storage: UFS 2.1.
- Display: Samsung **S6E3FC3 AMS646YD04** FHD+ (1080×2400) octa panel.
  - The vendor DTS uses `dsi_panel_S6E3FC3_AMS646YD04_fhd_octa_cmd.dtsi`
    (**command mode**, DSC). The bootloader's splash panel is
    `dsi_panel_PBA_BOOTING_fhd_video.dtsi` (**video mode**).
  - Panel reset: TLMM GPIO 8; TE: TLMM GPIO 10.
- Touch: **Zinitix ZT7650** on `qupv3_se7_i2c` (GENI SE7, `0xa84000`),
  I²C address `0x20`, IRQ TLMM GPIO 9, AVDD `pm6150l_l7` (3.0 V RPMh LDO7),
  firmware `tsp_zinitix/zt7650_a52.bin`.
  (The A52 also ships an STM FTS variant; its node is disabled on this board
  file, but check the live DTB if the probe finds no Zinitix.)
- Buttons: power and volume-down on PM6150 PON; volume-up on PM6150L GPIO 8.
- Fingerprint: Goodix GW9558 over SPI (out of scope).

## What changed in this tree

- `tools/boards.py` — one board profile (`sweet`, `a52q`) for MKADT and the
  shim build, with sources for each value.
- `tools/mkadt.py --board a52q` — Kryo 465 CPU nodes, SM7125 compatible
  strings, A52 framebuffer/UFS/GIC values, `--dram-base/--dram-size`
  overrides until the live DTB confirms the RAM split.
- `shim/` — the probe shim now reads the framebuffer address, RAM banks and
  initrd from the **live DTB** instead of assuming sweet's layout, dumps them
  on screen, paints four colored quadrants (does ABL's display still scan
  out?), then runs the MMU/GIC/PSCI/UFS probes and reboots after 40 s.
- `shim/build.sh` — `IMAGE_ONLY=1` (no stock DTB needed), `BOARD=a52q`,
  toolchain overrides (`CC/OBJCOPY/READELF/NM`), macOS-awk fix.
- `tools/bootimg.py`, `tools/a52q-pack.py` — parse a stock Samsung boot image
  and replace only the kernel + ramdisk, preserving the `Image.gz-dtb` layout,
  header v2 fields, page size, the board DTB, Samsung's `SEANDROIDENFORCE`
  trailer and (optionally) an explicitly supplied DTB. Also writes an Odin AP
  tar. `--selftest` round-trips a synthetic image.
- `shim/fdt-test.c`, `tools/make-test-fdt.py` — host test of the FDT reader
  against a synthetic Qcom-style tree; `--dump` prints exactly what the probe
  would show.
- `.github/workflows/a52q-shim.yml` — Ubuntu build of the shim + header sanity
  checks + host tests + validation of the tools. Verified green
  (run 48536584436).

## What the vendor DTB contains (verified locally)

Compiled the Samsung sm7125 vendor DTs from
`LineageOS/android_kernel_samsung_sm7125` (aarch64-elf-gcc -E + dtc 1.8.1):

- The **boot.img DTB is the generic base** `atoll-ab-idp.dtb`
  (`arch/arm64/boot/dts/qcom/atoll-ab-idp.dts`, 442 711 bytes), *not* a
  per-phone tree. The A52 variants live in `dtbo.img`
  (`atoll-sec-a52q-{eur,ltn}-overlay-r*.dtbo`, base
  `SEC_ATOLL_BASE_DTB := ../qcom/atoll-ab-idp.dtb`), which ABL overlays by
  `qcom,board-id = <34 0>`.
- That base DTB has **no `/memory@...` nodes and no `/chosen` initrd**: ABL
  injects both at boot from DDR training and the ramdisk it loaded. This is why
  the shim must read the live tree — and why the ADT RAM split cannot be fixed
  until the phone prints it.
- `cont_splash_region@9c000000` (size `0x1700000`, label
  `cont_splash_region`) *is* in the base DTB, so the shim finds the real
  framebuffer even before overlays.
- The shim's FDT reader parses this 442 KB DT correctly (`--dump`:
  `SPLASH 0x9c000000 size 0x1700000`, no `MEM` nodes), and the packer
  reproduces the stock image byte-for-byte in size with the DTB preserved.

## The real stock image, as shipped (SM-A525F / A525FXXU6DWE3)

Extracted from the phone's own `AP_A525FXXU6DWE3_...tar.md5`
(`boot.img.lz4`, `dtbo.img.lz4`, `vbmeta.img.lz4`, `recovery.img.lz4`;
kept in `backup/stock/`, git-ignored):

| Field | Value |
| --- | --- |
| file size | `0x6000000` (96 MiB = the whole `BOOT` partition, zero padded) |
| header | v2, page size 4096 |
| kernel blob | 19 443 956 bytes, **pure gzip, no appended DTB** |
| ramdisk | 810 998 bytes (gzip cpio) |
| DTB | separate header-v2 blob, 442 884 bytes, `dtb_addr 0x1f00000` |
| load addrs | kernel `0x8000`, ramdisk `0x2000000`, tags `0x1e00000` |
| cmdline | `console=null androidboot.hardware=qcom … video=vfb:640x400,bpp=32,` `memsize=3072000 …` |
| trailing block | `SEANDROIDENFORCE` + `SignerVer02` + build number + `SM-A525F_CIS_SER_QKEY0` + a signature, then **an embedded AVB footer and vbmeta struct for `boot`**, then zeros |

Three consequences for the repack (all implemented in `tools/a52q-pack.py`):

1. **The DTB is a header field, not appended to the kernel.** Both layouts are
   supported, detected from the stock image; for this phone the header blob is
   copied byte-for-byte and `dtb_addr`/`dtb_size` are preserved.
2. **The signer block cannot survive.** It authenticates the original kernel
   with Samsung's key, and it also contains an AVB footer + vbmeta describing
   the original image. A half-copied structure is worse than none, so the
   packer drops it and zero-pads to the stock file size. That also removes any
   stale AVB footer from the end of the partition, which is where libavb
   looks (`partition_size - 64`) — otherwise the bootloader would hash a mix
   of our kernel and the old image.
3. **The output is the same 96 MiB as stock**, so a `BOOT` write leaves no
   remnant of the old kernel anywhere in the partition.

The DTB itself has `totalsize = 442 711` inside a 442 884-byte blob (Samsung
pads it); the shim's reader ignores `totalsize` and walks the structure, and
`fdt-test` only warns about the difference.

`vbmeta.img` (9 408 bytes) has `flags = 0` (verification **on**) and
Samsung-format descriptors for `recovery`, `dtbo` and `boot` (`avbtool 1.2.0`,
a vendor fork — the descriptor layout is not upstream AVB). So
*if the bootloader still enforces it*, a repacked `boot` will be refused and
`out/a52q-vbmeta-disabled.img` (upstream avbtool, unsigned, `--flags 2` =
verification disabled, padded to the stock 9 408 bytes) is the fallback. On an
already-unlocked device the usual result is that `BOOT` alone is accepted.

## Dry run of the probe (no phone needed)

`fdt-test --dump` runs the shim's exact parser. Against the stock DTB with
ABL-style `/memory` + `/chosen` nodes added:

```
$ ./out/fdt-test /tmp/live.dtb --dump
ok   total size               0x6c1db
DTB at=… size=442843 (file 442843)
SPLASH    0x9c000000 size 0x1700000
MEM[0]    0x100000000 size 0xfcc00000
MEM[1]    0x40000000 size 0x1e000000
```

Both ABL shapes are handled: one `/memory` node whose `reg` holds every bank,
or one `/memory@<base>` per bank (the old code silently printed only the
second shape's nodes).

## Samsung boot flow (no `fastboot boot`)

Samsung ABL has no fastboot. A custom kernel must be written to the `BOOT`
partition in download mode:

```
ABL (unlocked) -> download mode
  -> Heimdall 2.1.0 / Odin / Odin4  flash --BOOT out/boot.img
     -> ABL: gunzip(shim Image) + appended board DTB, x0 = DTB
        -> shim probe (this milestone)  [XNU payload later]
```

Flashing `boot` does not touch `userdata`, but a wrong image leaves the phone
booting nothing until the stock `boot.img` is flashed back. **Back up
`boot.img`, `dtbo.img`, `vbmeta.img`, `persist` and the modem partitions
first.** Unlocking the bootloader itself wipes data and trips Knox; iOS-root
bring-up later *will* overwrite `userdata` (that step needs an explicit
go-ahead).

Tools:

- **Heimdall 2.x** — upstream `Benjamin-Dobell/Heimdall` master is still 1.4.2
  (2017) and too old for this PIT; the maintained fork is
  `https://git.sr.ht/~grimler/Heimdall` (2.2.2), packaged by Alpine/Fedora/
  MacPorts/Nix. On this Mac it was built from source with Homebrew cmake +
  libusb 1.0.30:

  ```sh
  cmake -DDISABLE_FRONTEND=ON -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
        -DCMAKE_EXE_LINKER_FLAGS="-framework CoreFoundation -framework IOKit \
        -framework Security" .. && make -j4
  ```

  `tools/a52q-flash.sh` finds it in `~/.local/bin` on its own.
  `heimdall print-pit --no-reboot` → the partition is `BOOT`.
- **Odin** on Windows, or **Odin4** on Linux, AP slot, with auto-reboot off.
- LineageOS installs `vbmeta.img` first on this device; if the phone still
  verifies, flash the LineageOS `vbmeta.img` (test key, `--flags 3`) once.

## Build the probe

macOS (verified):

```sh
brew install aarch64-elf-gcc
CC=aarch64-elf-gcc OBJCOPY=aarch64-elf-objcopy \
READELF=aarch64-elf-readelf NM=aarch64-elf-nm \
IMAGE_ONLY=1 BOARD=a52q ./shim/build.sh
```

Linux/CI: `IMAGE_ONLY=1 BOARD=a52q ./shim/build.sh` with
`gcc-aarch64-linux-gnu`.

Pack it around the phone's **own** stock boot image — or just use the helper:

```sh
./tools/a52q-flash.sh pack     # -> out/a52q-probe-boot.img, out/AP_a52q_probe.tar
./tools/a52q-flash.sh verify   # dtb identical, sizes, gzip == shim/out/Image
```

`verify` on this firmware:

```
stock : 100663296 bytes, hdr v2, page 4096, dtb 442884, avb True
probe : 100663296 bytes, hdr v2, page 4096, dtb 442884, avb False
dtb/header/size/kernel checks passed
```

Flash (write only `BOOT`):

```sh
./tools/a52q-flash.sh info     # heimdall print-pit: confirm "BOOT" exists
./tools/a52q-flash.sh probe    # detect, confirm, flash --BOOT, no reboot
# Odin instead: AP = out/AP_a52q_probe.tar (F.Reset Time only, no repartition)
```

If ABL refuses the unsigned kernel (verification failed / no boot):

```sh
./tools/a52q-flash.sh vbmeta   # out/a52q-vbmeta-disabled.img, flags 2
```

Restore Android at any time:

```sh
./tools/a52q-flash.sh restore  # stock backup/stock/boot.img (+ stock vbmeta)
```

Nothing in that flow writes a bootloader partition, `dtbo`, `persist`, `modem`,
`userdata` or the partition table, so download mode always survives and the
worst realistic outcome is "restore the stock boot.img".

## What the first probe boot answers

Photograph the screen; the shim prints, in order:

0. `ENTRY el=…` — the exception level ABL handed over at. The shim drops
   EL2 to EL1 itself (Linux `el2_setup` style) and prints what it entered at;
   `el=1` vs `el=2` says whether a vendor hypervisor is sitting at EL2.
1. `DTB at=… size=…` — ABL passed a live device tree.
2. `SPLASH` / `SPLSZ` — the continuous-splash reserve it found (expect
   `0x9C000000` / `0x1700000`).
3. `MEM` / `MEMSZ` pairs — the real RAM banks (this fixes the ADT's
   `dram-base`/`dram-size` for the 4/6/8 GB variant), or
   `MEM absent (ABL injected none)` if the tree really has no memory nodes.
4. Four colored quadrants — **visibility test**. If they show, ABL's
   video-mode PBA panel is still scanning out and the framebuffer console
   works. If not, the panel is in command mode: the port needs a DSI refresh
   path (or to keep the bootloader's video-mode configuration alive) before
   any on-screen debugging.
5. `INITRD`, `LOADER` — the ramdisk range and whether it contains a payload.
6. `UFS` probe lines — the UFS host ABL left running is usable read-only.
7. `MMU`, `PSCI`, `GIC`, `VTIMER`, `SGI1` — 16K granule, `smc` PSCI and
   Group-1 interrupts, i.e. everything the sweet kernel patches rely on.

The shim resets 40 s after the last line with PSCI `SYSTEM_RESET`. Note what
that actually means: there is no A/B slot pair on this phone, so ABL boots
`BOOT` again — the same probe. **Expect a ~50 s probe loop, not a return to
Android.** To get Android back, write the stock image:

```sh
./tools/a52q-flash.sh restore      # then reboot: Android, unchanged data
```

### Reading the outcome of the first flash

| What happens | Meaning | What to do |
| --- | --- | --- |
| DTB screen, then quadrants, then diagnostics | ABL accepted and ran the shim; display scans out | photograph both screens, note `MEM`/`MEMSZ` |
| Samsung logo, then a **reboot every ~50-60 s with nothing on screen** | the shim ran and its PSCI reset worked, ABL re-boots the same probe — the panel just is not scanning out the framebuffer | record the timing as proof, then port the DSI refresh path; restore stock to stop the loop |
| `SECURE CHECK FAIL : boot` / red hash-mismatch screen | AMB/AVB refused the unsigned kernel | `./tools/a52q-flash.sh vbmeta`, then flash `BOOT` again |
| `KG STATE: Prenormal` / "Custom binary blocked by KG" in download mode | Samsung's KG/RMM lock after unlocking | boot stock Android once with wifi/data, confirm `KG STATE: Checking` → `Normal` in download mode, retry |
| Black screen, phone seems dead but Vol Down + Power reboots it | shim faulted before painting (e.g. bad EL or MMIO) | force reboot, `./tools/a52q-flash.sh restore` |
| Android boots normally, nothing changed | the `BOOT` write did not land (Heimdall error, wrong mode) | re-check `heimdall detect`, reflash |

Nothing in the failure cases is persistent: `BOOT` is one partition and download
mode lives in ABL.

## Milestone 2: the XNU payload (after the probe)

Build the kernel with the existing workflow (machine config `SWEET`), then:

```sh
# RAM numbers from the probe's MEM lines; the 6 GB default is sweet's split.
python3 tools/mkadt.py out/a52q.adt --board a52q --highmem \
    --dram-base 0x100000000 --dram-size 0xfcc00000

python3 tools/mkpayload.py xnu/out/kernel.development.sweet out/a52q.adt out/payload.bin \
  --cmdline 'debug=0xc serial=3 cpus=6 keepsyms=1 -enable_kprintf_spam -noprogress
             rd=ufsroot0 unentitled_ios_sim_launch=1 ignition_level=1
             wdt_test=no_user_checkin ufsrw=1 rootrw=1 launchd_unsecure_cache=1
             wdt=-1 sweetfb_noconsole=1 sweetfb_hz=30'

python3 tools/a52q-pack.py --stock backup/stock/boot.img --kernel shim/out/Image \
    --payload out/payload.bin --out out/boot.img --tar out/AP_a52q_xnu.tar
```

Start with `cpus=6` (the six A55s), as sweet did; the 8-core patch can follow
once the GIC/PSCI probe looks right. `sweettouch=0 sweetkeys=0` disables the
not-yet-ported a52q input drivers.

### Kernel build is currently blocked on the Apple toolchain

`xnu.yml` pins `runs-on: macos-14` because xnu-8796 is built with Xcode 15.x's
`iig`, and the comment in the workflow says Xcode 16's `iig` output is not
compatible with this xnu. **macOS 14 runner images have since been retired**
(only `macos-15` — Xcode 16.0-16.4 — and `macos-26` — Xcode 26.x — remain).
Dispatching the unmodified workflow fails immediately with:

```
The configuration 'macos-14-arm64-us-default' is not supported
```

So there is no hosted runner with Xcode 15 / KDK 13.5 any more, and the same is
true for upstream's sweet builds. Milestone 2 needs one of:

1. a self-hosted macOS runner with Xcode 15.4 + KDK 13.5 (matches upstream),
2. a compatibility patch for the newer `iig` output, or
3. porting the tree to a newer XNU (iOS 18 era) that matches current Xcode.

The probe (milestone 1) does **not** need the XNU build: the shim is a plain
freestanding AArch64 binary and its CI is green.

## First probe on hardware (2026-12-11)

Flashed `out/a52q-probe-boot.img` to `BOOT` with heimdall 2.2.2
(`BOOT upload successful`), bootloader unlocked (`OEM LOCK: OFF (U)`), stock
`vbmeta` untouched — **ABL accepted the unsigned kernel**, so the permissive
vbmeta was never needed. The shim ran and painted a readable console.

| Probe line | Measured | Consequence |
| --- | --- | --- |
| `ENTRY` | `el=1`, `dtb_hi=0` | ABL hands over at **EL1**, same as sweet; the EL2 drop in `start.S` is dead code here but stays |
| `DTB` | `at≈0xABFFD000 size≈0x8BC26` | live tree is ~120 KB bigger than the stock 442 711-byte blob (dtbo overlay applied + nodes injected) |
| `SPLASH`/`SPLSZ` | `0x9C000000` / `0x1700000` | board-profile guess and stock `cont_splash_region` both correct |
| `MEM`/`MEMSZ` ×3 | `0x80000000+0x3DD00000`, `0xC0000000+0x40000000`, `0x100000000+0x80000000` | **4 GB part, 3.92 GB usable**; `0xBDD00000..0xC0000000` is ABL/hyp reserved |
| `INITRD` | `lo=0xA91FE000` | ABL did load a ramdisk; `LOADER "no SWEETXMU payload"` is expected for the probe |
| `UFS …` | UFSHCI 2.1, `cap=0x1587031F`, `TUR/CAP/READ rc=0`, `lastlba=0x1DA33FF`, GPT 36 entries | internal UFS is readable from the shim; `userdata` ≈107 GiB at lba `0x304E00` |
| `MMU`/`TCR`/`SCTLR` | `rc=0`, 1 L3 table, Tg16 supported, PARange 40-bit, `0xC00808`→`0xC0180D` | the same pmap setup sweet uses works here |
| `PSCI`/`GICD`/`SGI1` | PSCI 1.1 / SMCCC 1.1, GICD+GICR ok | kernel patches carry over unchanged |
| quadrants / text | visible on the panel | **the framebuffer console works** — the command-mode-panel risk is retired |

`tools/boards.py` now carries these numbers (`dram_base`/`dram_size`,
`high_mem_size = 0x80000000`), and `tools/mkadt.py` prefers a profile's low
bank when it has one, so `--board a52q` emits
`dram-base 0x80000000 / dram-size 0x3DC00000` (panic log carved off the top)
instead of sweet's `0xb0000000`.

## Milestones

| # | Milestone | State |
| --- | --- | --- |
| 0 | Board profile, DTB-driven probe shim, boot-image packer, local build | **done** |
| 1 | Probe boot on hardware: splash visibility, RAM map, UFS, GIC/PSCI | **done 2026-12-11** — see above |
| 2 | XNU kernel boot with `mkadt.py --board a52q` and the sweet patches | **done 2026-12-11** — CI kernel 48550087981 booted: early stages 1–20, all `SWEET` pseudo-drivers, zone maps, `VM bootstrap done`, then waits for a root device (no `rd=`). Panel console works. |
| 3 | iOS root image + UFS/HFS root (same `sweet_ufs` driver) | next: `rd=md0` + static init (non-destructive), then HFS image in `userdata` (destructive, needs approval) |
| 4 | Touch: Zinitix ZT7650 protocol + RPMh LDO7 rail | kernel patch |
| 5 | Buttons: PM6150 PON + PM6150L GPIO8; battery | kernel patch |
| 6 | Display: cmd-mode panel presentation (may need DSI kick / TE) | research |
| 7 | GPU/audio/Wi-Fi | out of scope (upstream has no GPU either) |

## Known risks / unknowns

- ~~**Splash visibility**~~ **retired 2026-12-11**: the panel scans out the
  framebuffer from the shim and from kprintf, so the command-mode panel is not
  a blocker for a text console.
- **Root device** is the current wall: with no `rd=` the macOS-config arm64
  kernel ends in `IOFindBSDRoot` → `IOSetRecoveryBoot` and stops printing.
  The next milestone is a RAM-disk init (`rd=md0`, mockfs) to prove
  `bsd_init` → exec → PID 1.
- **ABL may not zero-pad the decompressed Image.** The shim's `.bss` and stack
  are part of `image_size` (the file is padded to `_end`), so a correct gunzip
  gives zeroed bytes; no runtime relocation is used (the image is
  position-independent).
- **UFS left running** by ABL is an assumption inherited from sweet; the probe
  checks it.
- **RAM split** differs by variant; do not hardcode the ADT values before the
  probe prints the `MEM` nodes.
- **AVB/vbmeta**: LineageOS uses a test-key `vbmeta.img` with verification
  disabled. If the unlocked A52 still refuses the unsigned boot image, flash
  that `vbmeta.img` first (Odin/Heimdall) — the phone's own vbmeta backup stays
  untouched.
- **Samsung firmware dependence**: the DTB inside `boot.img` must match the
  installed bootloader closely enough for DTBO overlay application. Always
  pack against the phone's current stock `boot.img`.

## Artifacts to collect before milestone 1

From the phone (download mode + Heimdall, or the matching AP firmware):

- `boot.img`, `dtbo.img`, `vbmeta.img`
- `persist`, `modemst1`, `modemst2`, `fsg`, `fsc` (calibration; never commit)
- The exact build number (`Settings → About → Software information`) and the
  RAM variant.

Keep these under `backup/` (git-ignored).
