#!/usr/bin/env python3
"""Write a small flattened device tree used by shim/fdt-test.c.

It mimics the subset of the Qcom ABL tree the probe reads: /chosen initrd
addresses, two /memory banks and /reserved-memory/cont_splash_region.

  tools/make-test-fdt.py /tmp/a52q-test.dtb
"""
import struct, sys

BEGIN, END_NODE, PROP, END = 1, 2, 3, 9


def be32(*v):
    return struct.pack('>%dI' % len(v), *v)


def be64(v):
    return struct.pack('>Q', v)


class Builder:
    def __init__(self):
        self.struct = bytearray()
        self.strings = bytearray()
        self.stroff = {}

    def nameoff(self, name):
        if name not in self.stroff:
            self.stroff[name] = len(self.strings)
            self.strings += name.encode() + b'\0'
        return self.stroff[name]

    def begin(self, name):
        self.struct += be32(BEGIN) + name.encode() + b'\0'
        self.struct += b'\0' * (-len(self.struct) % 4)

    def end(self):
        self.struct += be32(END_NODE)

    def prop(self, name, value):
        self.struct += be32(PROP, len(value), self.nameoff(name)) + value
        self.struct += b'\0' * (-len(self.struct) % 4)


def build():
    b = Builder()
    b.begin('')                       # root
    b.prop('#address-cells', be32(2))
    b.prop('#size-cells', be32(2))

    b.begin('chosen')
    b.prop('linux,initrd-start', be64(0x846f0000))
    b.prop('linux,initrd-end', be64(0x855fe3e0))
    b.end()

    b.begin('memory@80000000')
    b.prop('device_type', b'memory\0')
    b.prop('reg', be32(0, 0x80000000, 0, 0x80000000))
    b.end()

    b.begin('memory@100000000')
    b.prop('device_type', b'memory\0')
    b.prop('reg', be32(1, 0x00000000, 0, 0xfcc00000))
    b.end()

    b.begin('reserved-memory')
    b.prop('#address-cells', be32(2))
    b.prop('#size-cells', be32(2))
    b.prop('ranges', b'')
    b.begin('cont_splash_region@9c000000')
    b.prop('reg', be32(0, 0x9c000000, 0, 0x1700000))
    b.prop('label', b'cont_splash_region\0')
    b.end()
    b.end()

    b.end()
    b.struct += be32(END)

    off_rsv = 40                      # header + one empty memreserve entry
    off_struct = off_rsv + 16
    struct_block = b.struct
    off_strings = off_struct + len(struct_block)
    strings = b.strings
    total = off_strings + len(strings)
    hdr = be32(0xd00dfeed, total, off_struct, off_strings, off_rsv, 17, 16,
               0, len(strings), len(struct_block))
    return hdr + b'\0' * 16 + bytes(struct_block) + bytes(strings)


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else '/tmp/a52q-test.dtb'
    open(out, 'wb').write(build())
    print(out)
