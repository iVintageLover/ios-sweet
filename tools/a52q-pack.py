#!/usr/bin/env python3
"""Wrap the shim (or an XNU payload boot image) for a Samsung Galaxy A52 4G.

Samsung ABL has no `fastboot boot`: a boot image has to be flashed to the
BOOT partition with Odin/Heimdall. The stock a52q boot image is a header v2
`Image.gz-dtb`: gzip(Image) followed by the board DTB, which ABL also hands
to the kernel in x0. This script keeps that structure and swaps only the
kernel and the ramdisk, so nothing about the Samsung header or DTB changes.

  # first bring-up probe: shim as kernel, empty ramdisk
  tools/a52q-pack.py --stock boot.img --kernel shim/out/Image \
      --out out/boot.img --tar out/AP_a52q_probe.tar

  # XNU: payload from tools/mkpayload.py in the ramdisk
  tools/a52q-pack.py --stock boot.img --kernel shim/out/Image \
      --payload out/payload.bin --out out/boot.img --tar out/AP_a52q_xnu.tar

The stock boot.img is never modified. Keep a copy; it is the way back.
"""
import argparse, hashlib, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bootimg  # noqa: E402


def die(msg):
    raise SystemExit(f'a52q-pack: {msg}')


def pack(stock, kernel, payload=None, cmdline=None, label='shim', dtb=None, pad=True):
    h = bootimg.parse(stock)
    if h['header_version'] < 2:
        die(f"stock boot.img is header v{h['header_version']}, expected v2")
    stock_kernel = h['blobs']['kernel']
    gz, rest = bootimg.gzip_split(stock_kernel)
    # Two layouts exist: Image.gz-dtb (DTB appended to the kernel blob, the
    # sm7125 BoardConfig) and a separate header v2 dtb blob.
    stock_dtb = h['blobs']['dtb'] or None
    if dtb is None:
        if stock_dtb is not None:
            dtb = stock_dtb
        else:
            if gz is None:
                die('stock kernel is not gzip; pass --dtb with the board DTB')
            dtb_off = rest.find(b'\xd0\x0d\xfe\xed')
            if dtb_off < 0:
                die('no FDT (d00dfeed) after the stock gzip stream; pass --dtb')
            dtb = rest[dtb_off:]
    separate = stock_dtb is not None
    layout = ('header dtb' if separate else 'Image.gz-dtb')
    if dtb[:4] != b'\xd0\x0d\xfe\xed':
        die('--dtb is not a flattened device tree')
    print(f"stock: hdr v{h['header_version']} page {h['page_size']} "
          f"kernel {len(stock_kernel)} (gz {len(gz) if gz else 0}, "
          f"dtb {len(dtb)}, {layout})")
    new_kernel = bootimg.gzip_bytes(kernel) + (b'' if separate else dtb)
    ramdisk = payload if payload is not None else bootimg.empty_ramdisk()
    cmd = h['cmdline'] if cmdline is None else cmdline.encode()
    tail = h['tail']
    if h['avb_footer']:
        # Samsung stock images end with a signer block that authenticates the
        # original kernel and an embedded AVB footer + vbmeta struct, all
        # followed by zero padding to the partition size. None of it can be
        # regenerated for a different kernel, and a half-parsed copy is worse
        # than none: drop it and zero-pad, which is what a custom ROM image
        # for this device looks like.
        print(f'note: dropping the stock signer trailer + AVB footer '
              f'({len(tail)} bytes, first {tail[:32].strip()!r}) and '
              f'zero-padding to the stock image size')
        tail = b''
    elif tail:
        print(f'note: keeping {len(tail)} trailing bytes: '
              f'{tail[:32].strip()!r}')
    out = bootimg.build(
        tail=tail, kernel=new_kernel, ramdisk=ramdisk,
        second=h['blobs']['second'], recovery_dtbo=h['blobs']['recovery_dtbo'],
        kernel_addr=h['kernel_addr'], ramdisk_addr=h['ramdisk_addr'],
        second_addr=h['second_addr'], tags_addr=h['tags_addr'],
        dtb=dtb if separate else b'', dtb_addr=h['dtb_addr'], page_size=h['page_size'],
        header_version=h['header_version'], os_version=h['os_version'],
        name=h['name'], cmdline=cmd, extra_cmdline=h['extra_cmdline'])
    if pad and len(out) < len(stock):
        # Samsung boot images fill the partition. Keeping the stock length
        # leaves no room for a stale AVB footer or an old kernel at the end,
        # which is what libavb looks at (offset = partition_size - 64).
        out = out + b'\0' * (len(stock) - len(out))
    check = bootimg.parse(out)
    assert len(check['blobs']['kernel']) == len(new_kernel)
    assert check['blobs']['ramdisk'] == ramdisk
    assert check['page_size'] == h['page_size']
    print(f'new: kernel {len(new_kernel)} ramdisk {len(ramdisk)} '
          f'cmdline {cmd.rstrip(chr(0).encode()).decode(errors="replace")!r} '
          f'total {len(out)} sha256 {hashlib.sha256(out).hexdigest()[:16]}')
    return out, (f'a52q {label}', new_kernel, ramdisk)


def selftest():
    """Build a synthetic Samsung-style stock image and round-trip it."""
    kernel = bootimg.gzip_bytes(b'ARM\x64 fake kernel payload\n' * 100)
    dtb = b'\xd0\x0d\xfe\xed' + b'\x00' * 60
    stock = bootimg.build(kernel=kernel + dtb, ramdisk=b'stock ramdisk',
                          header_version=2, tail=b'SEANDROIDENFORCE')
    shim = b'\x1f\x8b pretend shim image' * 3
    out, _ = pack(stock, shim, payload=b'SWEETXNU payload')
    h = bootimg.parse(out)
    gz, tail = bootimg.gzip_split(h['blobs']['kernel'])
    assert gz and tail.startswith(b'\xd0\x0d\xfe\xed'), 'dtb tail lost'
    assert h['blobs']['ramdisk'] == b'SWEETXNU payload'
    assert h.get('tail') == b'SEANDROIDENFORCE', h.get('tail')
    # same kernel blob with an explicit --dtb must give the same kernel
    out2, _ = pack(stock, shim, payload=b'SWEETXNU payload', dtb=dtb)
    assert bootimg.parse(out2)['blobs']['kernel'] == h['blobs']['kernel']
    # header-v2 separate dtb blob: kernel stays gz only, dtb goes in its field
    stock3 = bootimg.build(kernel=kernel, ramdisk=b'stock', dtb=dtb,
                           header_version=2, dtb_addr=0x1f00000)
    out3, _ = pack(stock3, shim, payload=b'SWEETXNU payload')
    h3 = bootimg.parse(out3)
    assert h3['blobs']['dtb'] == dtb, 'separate dtb lost'
    assert h3['blobs']['kernel'][:2] == b'\x1f\x8b'
    assert h3['dtb_addr'] == 0x1f00000
    # Samsung production layout: whole-partition padding, marker, AVB footer.
    stock4 = bootimg.build(kernel=kernel, ramdisk=b'stock', dtb=dtb,
                           header_version=2, tail=b'SEANDROIDENFORCESignerVer02')
    stock4 = stock4 + b'\0' * (65536 - len(stock4) - 64) + b'AVBf' + b'\1' * 60
    h4 = bootimg.parse(stock4)
    assert h4['avb_footer']
    out4, _ = pack(stock4, shim, payload=b'SWEETXNU payload')
    assert len(out4) == len(stock4), (len(out4), len(stock4))
    assert not bootimg.parse(out4)['avb_footer'], 'stale AVB footer kept'
    assert not any(bootimg.parse(out4)['tail']), 'stale signer trailer kept'
    assert out4[-64:] == b'\0' * 64, 'not zero-padded'
    print('selftest: ok')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--stock', help='stock a52q boot.img (read-only template)')
    ap.add_argument('--kernel', default='shim/out/Image', help='shim Image (raw)')
    ap.add_argument('--payload', help='mkpayload.py output for the ramdisk')
    ap.add_argument('--dtb', help='board DTB to embed instead of the stock one')
    ap.add_argument('--cmdline', help='override the header cmdline')
    ap.add_argument('--label', default='shim', help='name in the summary/tar')
    ap.add_argument('--out', default='out/boot.img')
    ap.add_argument('--tar', help='also write an Odin AP tar (e.g. out/AP_a52q_shim.tar)')
    ap.add_argument('--no-pad', action='store_true',
                    help='do not zero-pad the output to the stock image size')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        selftest()
        sys.exit(0)
    if not a.stock:
        ap.error('--stock is required (the phone\'s own boot.img)')
    payload = open(a.payload, 'rb').read() if a.payload else None
    dtb = open(a.dtb, 'rb').read() if a.dtb else None
    image, members = pack(open(a.stock, 'rb').read(), open(a.kernel, 'rb').read(),
                          payload, a.cmdline, a.label, dtb, not a.no_pad)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    open(a.out, 'wb').write(image)
    print(f'wrote {a.out}')
    if a.tar:
        bootimg.make_tar(a.tar, [('boot.img', image)])
        print(f'wrote {a.tar} (Odin AP slot, contains boot.img)')
