#!/usr/bin/env python3
"""Minimal Android boot image (v0/v1/v2) reader and writer.

Only what the a52q port needs: parse a stock Samsung boot.img, replace the
kernel and ramdisk, and write a header byte-identical in layout to AOSP
mkbootimg's. No dependencies.

  bootimg.py stock.img [--json]
"""
import argparse, gzip, io, json, struct, sys, tarfile, zlib

MAGIC = b'ANDROID!'
V0_SIZE = 8 + 4 * 10 + 16 + 512 + 32 + 1024        # 1632
V1_SIZE = V0_SIZE + 4 + 8 + 4                      # 1648
V2_SIZE = V1_SIZE + 4 + 8                          # 1660


def parse(data):
    if data[:8] != MAGIC:
        raise ValueError('not an Android boot image')
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
     second_size, second_addr, tags_addr, page_size, header_version,
     os_version) = struct.unpack_from('<10I', data, 8)
    name = data[48:64]
    cmdline = data[64:576]
    id_ = data[576:608]
    extra = data[608:1632]
    hdr = dict(kernel_size=kernel_size, kernel_addr=kernel_addr,
               ramdisk_size=ramdisk_size, ramdisk_addr=ramdisk_addr,
               second_size=second_size, second_addr=second_addr,
               tags_addr=tags_addr, page_size=page_size,
               header_version=header_version, os_version=os_version,
               name=name, cmdline=cmdline, id=id_, extra_cmdline=extra,
               recovery_dtbo_size=0, recovery_dtbo_offset=0, header_size=V0_SIZE,
               dtb_size=0, dtb_addr=0)
    if header_version >= 1:
        hdr['recovery_dtbo_size'], hdr['recovery_dtbo_offset'], hdr['header_size'] = \
            struct.unpack_from('<IQI', data, 1632)
    if header_version >= 2:
        hdr['dtb_size'], hdr['dtb_addr'] = struct.unpack_from('<IQ', data, 1648)
    off = page_size
    blobs = {}
    for k in ('kernel', 'ramdisk', 'second', 'recovery_dtbo', 'dtb'):
        n = hdr[k + '_size'] if k + '_size' in hdr else 0
        blobs[k] = data[off:off + n] if n else b''
        off += (n + page_size - 1) // page_size * page_size
    hdr['blobs'] = blobs
    hdr['total_size'] = off
    hdr['file_size'] = len(data)
    hdr['tail'] = data[off:]
    # Samsung firmware appends the ASCII marker "SEANDROIDENFORCE" so the
    # bootloader accepts a stock image; keep it. An AVB footer, if present,
    # describes the original image and cannot survive a repack.
    hdr['avb_footer'] = len(data) >= 64 and data[-64:-60] == b'AVBf'
    return hdr


def build(kernel=b'', ramdisk=b'', second=b'', recovery_dtbo=b'', dtb=b'',
          kernel_addr=0x8000, ramdisk_addr=0x1000000, second_addr=0x0,
          tags_addr=0x100, dtb_addr=0x0, page_size=4096, header_version=2,
          os_version=0, name=b'', cmdline=b'', id_=None, extra_cmdline=b'',
          tail=b''):
    if header_version not in (0, 1, 2):
        raise ValueError('header_version must be 0, 1 or 2')
    hdr_size = {0: V0_SIZE, 1: V1_SIZE, 2: V2_SIZE}[header_version]
    # AOSP stores kernel_addr/tags_addr etc. as 32-bit; reject silent truncation.
    for v in (kernel_addr, ramdisk_addr, second_addr, tags_addr, dtb_addr):
        if v >> 32:
            raise ValueError('addresses must fit in 32 bits')
    hdr = bytearray(hdr_size)
    struct.pack_into('<8s10I', hdr, 0, MAGIC, len(kernel), kernel_addr,
                     len(ramdisk), ramdisk_addr, len(second), second_addr,
                     tags_addr, page_size, header_version, os_version)
    hdr[48:64] = name[:16].ljust(16, b'\0')
    hdr[64:576] = cmdline[:512].ljust(512, b'\0')
    if id_ is None:
        # mkbootimg's id: sha1 over the size/addr header words and the payloads.
        import hashlib
        h = hashlib.sha1()
        h.update(struct.pack('<10I', len(kernel), kernel_addr, len(ramdisk),
                             ramdisk_addr, len(second), second_addr, tags_addr,
                             page_size, header_version, os_version))
        for blob in (kernel, ramdisk, second):
            h.update(blob)
        id_ = h.digest()
    hdr[576:608] = id_[:32].ljust(32, b'\0')
    hdr[608:1632] = extra_cmdline[:1024].ljust(1024, b'\0')
    if header_version >= 1:
        struct.pack_into('<IQI', hdr, 1632, len(recovery_dtbo), 0, hdr_size)
    if header_version == 2:
        struct.pack_into('<IQ', hdr, V1_SIZE, len(dtb), dtb_addr)

    out = bytearray(hdr.ljust(page_size, b'\0'))
    for blob in (kernel, ramdisk, second, recovery_dtbo, dtb):
        if blob:
            out += blob
            out += b'\0' * (-len(out) % page_size)
    # Stock trailers such as Samsung's "SEANDROIDENFORCE" go after the blobs.
    out += tail
    return bytes(out)


def gzip_bytes(data, mtime=0):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode='wb', mtime=mtime, compresslevel=9) as g:
        g.write(data)
    return buf.getvalue()


def gzip_split(blob):
    """Split an Image.gz[-dtb] into (gzip stream, trailing bytes)."""
    if blob[:2] != b'\x1f\x8b':
        return None, blob
    # gzip.GzipFile treats the appended DTB as another member and raises
    # BadGzipFile, so use zlib, which exposes unused_data.
    z = zlib.decompressobj(16 + zlib.MAX_WBITS)
    z.decompress(blob)
    if not z.eof:
        raise ValueError('truncated gzip stream')
    end = len(blob) - len(z.unused_data)
    return blob[:end], blob[end:]


def empty_ramdisk():
    """A minimal newc cpio with no entries, gzipped (ABL dislikes size 0)."""
    hdr = b'070701' + b'0' * 104
    trailer = b'070701' + b'0' * 104 + b'TRAILER!!!\0'
    trailer += b'\0' * (-len(trailer) % 512)
    return gzip_bytes(hdr + trailer)


def make_tar(path, members):
    with tarfile.open(path, 'w', format=tarfile.USTAR_FORMAT) as t:
        for name, blob in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(blob)
            ti.mtime = 0
            ti.mode = 0o644
            t.addfile(ti, io.BytesIO(blob))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='inspect an Android boot image')
    ap.add_argument('image')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    h = parse(open(a.image, 'rb').read())
    blobs = h.pop('blobs')
    h['name'] = h['name'].rstrip(b'\0').decode('utf-8', 'replace')
    h['cmdline'] = h['cmdline'].rstrip(b'\0').decode('utf-8', 'replace')
    h['extra_cmdline'] = h['extra_cmdline'].rstrip(b'\0').decode('utf-8', 'replace')
    h['id'] = h['id'].hex()
    h['blobs'] = {k: {'size': len(v),
                      'gzip': v[:2] == b'\x1f\x8b',
                      'dtb': v.find(b'\xd0\x0d\xfe\xed')}
                  for k, v in blobs.items()}
    if a.json:
        print(json.dumps(h, indent=2, default=str))
    else:
        for k, v in h.items():
            print(f'{k}: {v}')
