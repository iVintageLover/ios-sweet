/*
 * Host test for the shim's FDT reader against tools/make-test-fdt.py.
 *
 *   cc -O1 -Wall -Ishim shim/fdt-test.c shim/fdt.c -o out/fdt-test
 *   ./out/fdt-test /tmp/a52q-test.dtb
 *
 * Checks the exact properties the first a52q probe prints and dies on.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "fdt.h"

static int failures;

static void check_u64(const char *what, uint64_t got, uint64_t want)
{
	if (got == want) {
		printf("ok   %-24s %#llx\n", what, (unsigned long long)got);
	} else {
		printf("FAIL %-24s got %#llx want %#llx\n", what,
		       (unsigned long long)got, (unsigned long long)want);
		failures++;
	}
}

static void check_reg(uintptr_t fdt, const char *prefix, int idx,
		      uint64_t want_base, uint64_t want_size)
{
	uint64_t base = 0, size = 0;
	if (!fdt_node_reg(fdt, prefix, idx, &base, &size)) {
		printf("FAIL %s[%d] not found\n", prefix, idx);
		failures++;
		return;
	}
	check_u64(prefix, base, want_base);
	check_u64(prefix, size, want_size);
}

int main(int argc, char **argv)
{
	if (argc < 2 || argc > 3) {
		fprintf(stderr, "usage: %s test.dtb [--dump]\n", argv[0]);
		return 2;
	}
	int dump = argc == 3 && !strcmp(argv[2], "--dump");
	FILE *f = fopen(argv[1], "rb");
	if (!f) {
		perror(argv[1]);
		return 2;
	}
	fseek(f, 0, SEEK_END);
	long n = ftell(f);
	fseek(f, 0, SEEK_SET);
	unsigned char *buf = malloc(n);
	if (!buf || fread(buf, 1, n, f) != (size_t)n) {
		fprintf(stderr, "read failed\n");
		return 2;
	}
	fclose(f);
	uintptr_t fdt = (uintptr_t)buf;

	check_u64("total size", fdt_totalsize(fdt), (uint64_t)n);

	if (dump) {
		uint64_t base = 0, size = 0;
		printf("DTB at=%#lx size=%u (file %ld)\n", (unsigned long)fdt,
		       fdt_totalsize(fdt), n);
		if (fdt_node_reg(fdt, "cont_splash", 0, &base, &size))
			printf("SPLASH    %#llx size %#llx\n",
			       (unsigned long long)base, (unsigned long long)size);
		else
			printf("SPLASH    absent\n");
		uint64_t mb[6], ms[6];
		int nm = fdt_memory_ranges(fdt, mb, ms, 6);
		for (int i = 0; i < nm; i++)
			printf("MEM[%d]    %#llx size %#llx\n", i,
			       (unsigned long long)mb[i], (unsigned long long)ms[i]);
		if (!nm)
			printf("MEM       absent\n");
		return 0;
	}

	uint64_t v = 0;
	if (fdt_chosen_u64(fdt, "linux,initrd-start", &v))
		check_u64("initrd-start", v, 0x846f0000);
	else {
		printf("FAIL initrd-start missing\n");
		failures++;
	}
	if (fdt_chosen_u64(fdt, "linux,initrd-end", &v))
		check_u64("initrd-end", v, 0x855fe3e0);
	else {
		printf("FAIL initrd-end missing\n");
		failures++;
	}

	check_reg(fdt, "cont_splash", 0, 0x9c000000, 0x1700000);
	check_reg(fdt, "memory@", 0, 0x80000000, 0x80000000);
	check_reg(fdt, "memory@", 1, 0x100000000, 0xfcc00000);

	if (fdt_node_reg(fdt, "memory@", 2, &v, &v)) {
		printf("FAIL memory[2] should not exist\n");
		failures++;
	} else {
		printf("ok   memory[2] absent\n");
	}

	/* Both ABL shapes must produce the same two ranges. */
	uint64_t mb[6], ms[6];
	int nm = fdt_memory_ranges(fdt, mb, ms, 6);
	check_u64("memory ranges", (uint64_t)nm, 2);
	if (nm == 2) {
		check_u64("range0 base", mb[0], 0x80000000);
		check_u64("range0 size", ms[0], 0x80000000);
		check_u64("range1 base", mb[1], 0x100000000);
		check_u64("range1 size", ms[1], 0xfcc00000);
	}

	printf(failures ? "%d FAILURE(S)\n" : "all FDT checks passed\n", failures);
	return failures ? 1 : 0;
}
