#pragma once
#include <stdint.h>

/* /chosen property as a 32- or 64-bit big-endian integer. */
int fdt_chosen_u64(uintptr_t fdt, const char *prop, uint64_t *out);

/*
 * First property `prop` of the node whose name starts with `prefix`
 * (e.g. "memory@", "cont_splash_region@"). Values are returned as raw
 * big-endian bytes; callers decode to the width they expect.
 * Returns the value length, or -1 if the node/property is not present.
 */
int fdt_node_prop(uintptr_t fdt, const char *prefix, const char *prop,
		  uintptr_t *val);

/*
 * `index`-th node named `prefix@...` with a `reg` property laid out as
 * <addr-hi addr-lo size-hi size-lo> (2/2 cells, the Qcom reserved-memory
 * and /memory convention) or, if only 8 bytes, <addr size> (1/1 cells).
 * Returns 1 on success, 0 when there is no such node.
 */
int fdt_node_reg(uintptr_t fdt, const char *prefix, int index,
		 uint64_t *base, uint64_t *size);

/*
 * Every range of every root-level /memory or /memory@... node, in tree
 * order. ABL fills one of two shapes depending on the LK version: a single
 * /memory node whose `reg` holds all banks, or one /memory@<base> per bank.
 * Returns the number of ranges written (at most `max`).
 */
int fdt_memory_ranges(uintptr_t fdt, uint64_t *base, uint64_t *size, int max);

/* Total FDT blob size from the header, 0 if the magic is wrong. */
uint32_t fdt_totalsize(uintptr_t fdt);
