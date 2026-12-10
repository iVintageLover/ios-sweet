/*
 * Just enough flattened-device-tree parsing to find what ABL put in
 * /chosen (initrd location), in /memory and in /reserved-memory
 * (continuous splash framebuffer). Big-endian, 4-byte aligned tokens.
 */
#include "fdt.h"

#define FDT_MAGIC	0xd00dfeed
#define FDT_BEGIN_NODE	1
#define FDT_END_NODE	2
#define FDT_PROP	3
#define FDT_NOP		4
#define FDT_END		9

static uint32_t be32(uintptr_t a)
{
	return __builtin_bswap32(*(volatile uint32_t *)a);
}

static int streq(const char *a, const char *b)
{
	while (*a && *a == *b)
		a++, b++;
	return *a == *b;
}

static int startswith(const char *s, const char *p)
{
	while (*p)
		if (*s++ != *p++)
			return 0;
	return 1;
}

static uintptr_t align4(uintptr_t a)
{
	return (a + 3) & ~3UL;
}

static uintptr_t skip_str(uintptr_t p)
{
	/* byte loads are fine on Device memory as long as they are aligned to 1 */
	while (*(volatile char *)p)
		p++;
	return p + 1;
}

/* Decode a `reg` property into base/size pairs; returns how many fit. */
static int add_reg_ranges(uintptr_t val, uint32_t len,
			  uint64_t *base, uint64_t *size, int max)
{
	int esz = (len % 16 == 0) ? 16 : (len % 8 == 0) ? 8 : 0;
	int i, n = esz ? (int)(len / esz) : 0;

	if (n > max)
		n = max;
	for (i = 0; i < n; i++) {
		uintptr_t v = val + i * esz;
		if (esz == 16) {
			base[i] = (uint64_t)be32(v) << 32 | be32(v + 4);
			size[i] = (uint64_t)be32(v + 8) << 32 | be32(v + 12);
		} else {
			base[i] = be32(v);
			size[i] = be32(v + 4);
		}
	}
	return n;
}

static int is_mem_node(const char *name)
{
	int i = 0;

	while (name[i] && name[i] != '@')
		i++;
	if (i != 6)
		return 0;
	return name[0] == 'm' && name[1] == 'e' && name[2] == 'm' &&
	       name[3] == 'o' && name[4] == 'r' && name[5] == 'y';
}

int fdt_memory_ranges(uintptr_t fdt, uint64_t *base, uint64_t *size, int max)
{
	uintptr_t p, strings;
	int depth = 0, in_mem = 0, n = 0;

	if (!fdt || be32(fdt) != FDT_MAGIC)
		return 0;
	p = fdt + be32(fdt + 8);		/* off_dt_struct */
	strings = fdt + be32(fdt + 12);		/* off_dt_strings */

	for (;;) {
		uint32_t tok = be32(p);
		p += 4;
		switch (tok) {
		case FDT_BEGIN_NODE: {
			const char *name = (const char *)p;
			depth++;
			if (depth == 2)
				in_mem = is_mem_node(name);
			p = align4(skip_str(p));
			break;
		}
		case FDT_END_NODE:
			if (depth == 2)
				in_mem = 0;
			depth--;
			break;
		case FDT_PROP: {
			uint32_t len = be32(p), nameoff = be32(p + 4);
			uintptr_t v = p + 8;
			if (in_mem && n < max &&
			    streq((const char *)(strings + nameoff), "reg"))
				n += add_reg_ranges(v, len, base + n, size + n,
						    max - n);
			p = align4(v + len);
			break;
		}
		case FDT_NOP:
			break;
		default:		/* FDT_END or garbage */
			return n;
		}
	}
}

uint32_t fdt_totalsize(uintptr_t fdt)
{
	if (!fdt || be32(fdt) != FDT_MAGIC)
		return 0;
	return be32(fdt + 4);
}

/* Property `prop` of the `nth` node whose name starts with `prefix`. */
static int fdt_find_n(uintptr_t fdt, const char *prefix, int nth,
		      const char *prop, uintptr_t *val)
{
	if (!fdt || be32(fdt) != FDT_MAGIC)
		return -1;
	uintptr_t p = fdt + be32(fdt + 8);		/* off_dt_struct */
	uintptr_t strings = fdt + be32(fdt + 12);	/* off_dt_strings */
	int depth = 0, seen = 0, md = -1;

	for (;;) {
		uint32_t tok = be32(p);
		p += 4;
		switch (tok) {
		case FDT_BEGIN_NODE: {
			const char *name = (const char *)p;
			depth++;
			if (md < 0 && startswith(name, prefix)) {
				if (seen++ == nth) {
					if (!prop) {	/* return the name */
						*val = p;
						return 0;
					}
					md = depth;
				}
			}
			p = align4(skip_str(p));
			break;
		}
		case FDT_END_NODE:
			if (depth == md)
				md = -1;
			depth--;
			break;
		case FDT_PROP: {
			uint32_t len = be32(p), nameoff = be32(p + 4);
			uintptr_t v = p + 8;
			if (depth == md && prop &&
			    streq((const char *)(strings + nameoff), prop)) {
				*val = v;
				return (int)len;
			}
			p = align4(v + len);
			break;
		}
		case FDT_NOP:
			break;
		default:
			return -1;
		}
	}
}

int fdt_chosen_u64(uintptr_t fdt, const char *prop, uint64_t *out)
{
	if (!fdt || be32(fdt) != FDT_MAGIC)
		return 0;
	uintptr_t p = fdt + be32(fdt + 8);
	uintptr_t strings = fdt + be32(fdt + 12);
	int depth = 0, in_chosen = 0;

	for (;;) {
		uint32_t tok = be32(p);
		p += 4;
		switch (tok) {
		case FDT_BEGIN_NODE: {
			const char *name = (const char *)p;
			depth++;
			in_chosen = depth == 2 && streq(name, "chosen");
			p = align4(skip_str(p));
			break;
		}
		case FDT_END_NODE:
			if (in_chosen)
				return 0;
			depth--;
			break;
		case FDT_PROP: {
			uint32_t len = be32(p), nameoff = be32(p + 4);
			uintptr_t val = p + 8;
			if (in_chosen && streq((const char *)(strings + nameoff), prop)) {
				if (len == 4)
					*out = be32(val);
				else if (len == 8)
					*out = (uint64_t)be32(val) << 32 | be32(val + 4);
				else
					return 0;
				return 1;
			}
			p = align4(val + len);
			break;
		}
		case FDT_NOP:
			break;
		default:	/* FDT_END or garbage */
			return 0;
		}
	}
}

int fdt_node_prop(uintptr_t fdt, const char *prefix, const char *prop,
		  uintptr_t *val)
{
	return fdt_find_n(fdt, prefix, 0, prop, val);
}

int fdt_node_reg(uintptr_t fdt, const char *prefix, int index,
		 uint64_t *base, uint64_t *size)
{
	uintptr_t val;
	int len = fdt_find_n(fdt, prefix, index, "reg", &val);

	if (len == 16) {
		*base = (uint64_t)be32(val) << 32 | be32(val + 4);
		*size = (uint64_t)be32(val + 8) << 32 | be32(val + 12);
	} else if (len == 8) {
		*base = be32(val);
		*size = be32(val + 4);
	} else {
		return 0;
	}
	return 1;
}
