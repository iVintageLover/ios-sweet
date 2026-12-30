#!/usr/bin/env python3
"""Board profiles for the ios-sweet kernel + shim.

One place for the per-board hardware facts, so tools/mkadt.py and the shim
build agree. Values are from the vendor kernel device tree (LineageOS
android_kernel_samsung_sm7125, arch/arm64/boot/dts/qcom/atoll*.dtsi and the
Samsung sec-a52q overlays) and from the ios-sweet NOTES.md for sweet.

  sweet  Redmi Note 10 Pro        SM7150  Snapdragon 732G (2x A76 + 6x A55)
  a52q   Galaxy A52 4G (A525F)    SM7125  Snapdragon 720G (2x A76 + 6x A55)
"""

BOARDS = {
    'sweet': dict(
        name='sweet',
        soc='qcom,sm7150',
        cpu_compatible='qcom,kryo470',
        big_clock=2304000000,
        little_clock=1804800000,
        # Continuous splash framebuffer left running by ABL.
        fb=0x9c000000,
        fb_size=0x1700000,
        fb_w=1080,
        fb_h=2400,
        fb_stride=1080 * 4,
        gicd=0x17a00000,
        gicd_size=0x10000,
        gicr=0x17a60000,
        gicr_size=0x100000,
        vtimer_intid=19,
        timebase=19200000,
        ufs=0x01d84000,
        ufs_size=0x3000,
        # QUSB2 PHY (sweet: sdm845-style wrapper, PHY left powered by ABL).
        # No DT init sequence retained for sweet; the driver only probes it.
        qusb2=0x088e2000,
        qusb2_size=0x400,
        # 6 GB variant: 2 GB low bank + 3.95 GB usable high bank.
        high_phys_base=0x100000000,
        high_mem_size=0xfcc00000,
        # Touch: Goodix GT9896 on QUP SE7, PM6150L LDO11 rail.
        touch_bus='i2c',
        touch_addr=0x5d,
        touch_se=0xa84000,
        panel_reset_gpio=None,
    ),
    'a52q': dict(
        name='a52q',
        soc='qcom,sm7125',
        cpu_compatible='qcom,kryo465',
        big_clock=2304000000,
        little_clock=1804800000,
        # atoll-sec-common / atoll.dtsi: cont_splash_region@9c000000.
        fb=0x9c000000,
        fb_size=0x1700000,
        fb_w=1080,
        fb_h=2400,
        fb_stride=1080 * 4,
        gicd=0x17a00000,
        gicd_size=0x10000,
        gicr=0x17a60000,
        gicr_size=0x100000,
        vtimer_intid=19,
        timebase=19200000,
        # atoll.dtsi ufshc@1d84000 (+ ICE @1d90000, unused by the driver).
        ufs=0x01d84000,
        ufs_size=0x3000,
        # atoll.dtsi qusb@88e3000: QUSB2 PHY (0x88e2000 is EUD, not PHY),
        # efuse tune1 at 0x780258 bits 0x19/3, GCC_QUSB2PHY_PRIM_BCR at
        # 0x26000. reg-offset order is Linux enum qusb_phy_reg (v2).
        # init-seq is the stock DTBO overlay (merged DTB on normal boot),
        # which overrides the boot DTB values.
        qusb2=0x088e3000,
        qusb2_size=0x400,
        qusb2_efuse=0x0780258,
        qusb2_efuse_size=4,
        qusb2_efuse_bit_pos=0x19,
        qusb2_efuse_num_bits=3,
        qusb2_gcc_reset=0x26000,
        qusb2_reg_offset=(0x240, 0x1a0, 0x210, 0x230, 0xa8, 0x254,
                          0x198, 0x27c, 0x280, 0x284, 0x288, 0x2a0),
        qusb2_init_seq=(0x23, 0x210, 0x03, 0x04, 0x7c, 0x18c, 0x80, 0x2c,
                        0x0a, 0x184, 0x19, 0xb4, 0x40, 0x194, 0x18, 0x198,
                        0x21, 0x214, 0x08, 0x220, 0x58, 0x224, 0x46, 0x240,
                        0x2b, 0x244, 0xca, 0x248, 0x00, 0x24c, 0x03, 0x250,
                        0x30, 0x23c, 0x22, 0x210),
        # dwc3@a600000: snps,has-lpm-erratum, snps,hird-threshold = [10]
        # (0x10), dis_u2_susphy_quirk, dis_enblslpm_quirk; dtbo sets
        # maximum-speed = "high-speed".
        usb_hird_threshold=0x10,
        usb_has_lpm_erratum=True,
        usb_dis_u2_susphy=True,
        usb_dis_enblslpm=True,
        # Measured by the 2026-12-11 probe (4 GB part, three banks):
        #   0x80000000 + 0x3dd00000, 0xc0000000 + 0x40000000,
        #   0x100000000 + 0x80000000   (3.92 GB usable, 0xbdd00000..0xc0000000
        #   is ABL/hyp reserved). The ADT carries one range; it must NOT include
        #   the framebuffer at 0x9c000000+0x1700000 (sweet's layout puts the
        #   kernel above its display memory for the same reason), so use the
        #   middle bank: 1 GB, bank-aligned, entirely below 4 GB.
        dram_base=0xc0000000,
        dram_size=0x40000000,
        high_phys_base=0x100000000,
        high_mem_size=0x80000000,
        # Touch: Zinitix ZT7650 @0x20 on QUP SE7 (a84000), IRQ tlmm gpio 9,
        # AVDD pm6150l_l7 (RPMh LDO7, 3.0 V). Display reset tlmm gpio 8.
        touch_bus='i2c',
        touch_addr=0x20,
        touch_se=0xa84000,
        panel_reset_gpio=8,
        # Samsung S6E3FC3 AMS646YD04 FHD+ octa panel, command mode (DSC),
        # bootloader PBA_BOOTING_FHD uses video mode for the splash.
        panel='S6E3FC3',
    ),
}


def get(name):
    try:
        return BOARDS[name]
    except KeyError:
        raise SystemExit(f'unknown board {name!r}; known: {", ".join(BOARDS)}')


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('board', nargs='?', default='a52q')
    ap.add_argument('--cflags', action='store_true',
                    help='emit -D flags for shim/build.sh')
    a = ap.parse_args()
    b = get(a.board)
    if a.cflags:
        print(' '.join(f'-D{k.upper()}=0x{v:x}' if isinstance(v, int) else
                       f'-D{k.upper()}=\\"{v}\\"'
                       for k, v in b.items() if isinstance(v, (int, str))))
    else:
        for k, v in b.items():
            print(f'{k:18s} {v:#x}' if isinstance(v, int) else f'{k:18s} {v}')
