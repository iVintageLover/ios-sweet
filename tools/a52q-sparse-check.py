#!/usr/bin/env python3
"""Decode an Android sparse image from stdin, verify structure, print expanded SHA256."""
import hashlib, struct, sys

inp = sys.stdin.buffer
h = inp.read(28)
if len(h) != 28:
    sys.exit(f"short header: {len(h)}")
magic, major, minor, fhs, chs, blk_sz, total_blks, total_chunks, checksum = struct.unpack("<I4H4I", h)
assert magic == 0xED26FF3A, hex(magic)
assert major == 1 and minor == 0, (major, minor)
assert fhs >= 28 and chs >= 12, (fhs, chs)
assert blk_sz == 4096, blk_sz
if fhs > 28:
    inp.read(fhs - 28)

sha = hashlib.sha256()
blocks_done = 0
chunks_seen = 0
raw_bytes = 0
fill_bytes = 0


def read_exact(n):
    while n:
        b = inp.read(min(n, 1 << 20))
        if not b:
            raise EOFError("unexpected EOF")
        n -= len(b)
        yield b


for i in range(total_chunks):
    ch = inp.read(chs)
    if len(ch) < chs:
        sys.exit(f"short chunk header {i}: {len(ch)}")
    ctype, reserved, chunk_sz, total_sz = struct.unpack_from("<HHII", ch, 0)
    assert reserved == 0, (i, reserved)
    if chs > 12:
        inp.read(chs - 12)
    chunks_seen += 1
    if ctype == 0xCAC1:  # RAW
        assert total_sz == 12 + chunk_sz * blk_sz, (i, total_sz, chunk_sz)
        left = chunk_sz * blk_sz
        raw_bytes += left
        for b in read_exact(left):
            sha.update(b)
        blocks_done += chunk_sz
    elif ctype == 0xCAC2:  # FILL
        assert total_sz == 16, (i, total_sz)
        fv = inp.read(4)
        if len(fv) != 4:
            sys.exit("short fill")
        left = chunk_sz * blk_sz
        fill_bytes += left
        unit = fv * (min(left, 1 << 20) // 4)
        while left:
            n = min(left, len(unit))
            sha.update(unit[:n])
            left -= n
        blocks_done += chunk_sz
    elif ctype == 0xCAC3:  # DONT_CARE
        assert total_sz == 12, (i, total_sz)
        left = chunk_sz * blk_sz
        zero = b"\0" * (1 << 20)
        while left:
            n = min(left, len(zero))
            sha.update(zero[:n])
            left -= n
        blocks_done += chunk_sz
    else:
        sys.exit(f"unexpected chunk type {ctype:#x} at {i}")

extra = inp.read(1)
assert not extra, "trailing data after chunks"
assert blocks_done == total_blks, (blocks_done, total_blks)
print(f"chunks={chunks_seen} blocks={blocks_done} expanded_bytes={blocks_done * blk_sz}")
print(f"raw_bytes={raw_bytes} fill_bytes={fill_bytes}")
print(f"sha256={sha.hexdigest()}")
