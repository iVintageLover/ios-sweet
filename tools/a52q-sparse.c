/*
 * Streaming Android sparse image encoder for a raw image.
 *
 * Usage:
 *   sparse_stream RAW size   print total sparse byte size to stdout
 *   sparse_stream RAW emit   write sparse image stream to stdout
 *
 * Every 4096-byte block whose 32-bit words are all identical becomes a FILL
 * chunk (so zero blocks are explicitly written as zero, unlike DONT_CARE).
 * Other blocks become RAW chunks. Consecutive chunks are merged, with RAW
 * chunks capped to keep individual chunks modest.
 */
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#define BLK_SIZE 4096u
#define IO_BLOCKS 1024u
#define MAX_RAW_BLOCKS 2048u    /* 8 MiB */
#define MAX_FILL_BLOCKS 16384u  /* 64 MiB */

#define CHUNK_RAW 0xCAC1u
#define CHUNK_FILL 0xCAC2u

struct chunk {
    uint32_t start;
    uint32_t count;
    uint32_t type;
    uint32_t fill;
};

static void put16(unsigned char *p, uint16_t v) {
    p[0] = (unsigned char)(v & 0xff);
    p[1] = (unsigned char)((v >> 8) & 0xff);
}

static void put32(unsigned char *p, uint32_t v) {
    p[0] = (unsigned char)(v & 0xff);
    p[1] = (unsigned char)((v >> 8) & 0xff);
    p[2] = (unsigned char)((v >> 16) & 0xff);
    p[3] = (unsigned char)((v >> 24) & 0xff);
}

static int classify_block(const unsigned char *b, uint32_t *fill_out) {
    uint32_t w;
    memcpy(&w, b, 4);
    const uint32_t *words = (const uint32_t *)b;
    for (unsigned i = 1; i < BLK_SIZE / 4; i++) {
        if (words[i] != w)
            return CHUNK_RAW;
    }
    *fill_out = w;
    return CHUNK_FILL;
}

static struct chunk *chunks;
static size_t nchunks, capchunks;

static void add_chunk(uint32_t start, uint32_t count, uint32_t type, uint32_t fill) {
    if (nchunks && chunks[nchunks - 1].type == type &&
        chunks[nchunks - 1].fill == fill &&
        chunks[nchunks - 1].start + chunks[nchunks - 1].count == start &&
        chunks[nchunks - 1].count + count <= (type == CHUNK_RAW ? MAX_RAW_BLOCKS : MAX_FILL_BLOCKS)) {
        chunks[nchunks - 1].count += count;
        return;
    }
    if (nchunks == capchunks) {
        capchunks = capchunks ? capchunks * 2 : 65536;
        chunks = realloc(chunks, capchunks * sizeof(*chunks));
        if (!chunks) { perror("realloc"); exit(1); }
    }
    chunks[nchunks].start = start;
    chunks[nchunks].count = count;
    chunks[nchunks].type = type;
    chunks[nchunks].fill = fill;
    nchunks++;
}

static int scan_file(const char *path, uint64_t *total_size_out, uint32_t *total_blks_out) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); return -1; }
    struct stat st;
    if (fstat(fileno(f), &st) != 0) { perror("fstat"); return -1; }
    if ((uint64_t)st.st_size % BLK_SIZE != 0) {
        fprintf(stderr, "size %llu not a multiple of %u\n", (unsigned long long)st.st_size, BLK_SIZE);
        return -1;
    }
    uint64_t total_blocks = (uint64_t)st.st_size / BLK_SIZE;
    if (total_blocks > 0xffffffffULL) {
        fprintf(stderr, "too many blocks\n");
        return -1;
    }

    unsigned char *buf = malloc((size_t)IO_BLOCKS * BLK_SIZE);
    if (!buf) { perror("malloc"); return -1; }

    uint64_t block = 0;
    while (block < total_blocks) {
        size_t want = (size_t)((total_blocks - block) < IO_BLOCKS ? (total_blocks - block) : IO_BLOCKS);
        size_t got = fread(buf, BLK_SIZE, want, f);
        if (got != want) {
            fprintf(stderr, "short read at block %llu: got %zu want %zu\n",
                    (unsigned long long)block, got, want);
            return -1;
        }
        for (size_t i = 0; i < got; i++) {
            uint32_t fill = 0;
            uint32_t type = classify_block(buf + i * BLK_SIZE, &fill);
            if (type == CHUNK_RAW) {
                /* Merge RAW only up to MAX_RAW_BLOCKS via add_chunk. */
                add_chunk((uint32_t)(block + i), 1, CHUNK_RAW, 0);
            } else {
                add_chunk((uint32_t)(block + i), 1, CHUNK_FILL, fill);
            }
        }
        block += got;
    }
    free(buf);
    fclose(f);

    uint64_t total_size = 28;
    uint64_t raw_blocks = 0, fill_blocks = 0;
    for (size_t i = 0; i < nchunks; i++) {
        if (chunks[i].type == CHUNK_RAW) {
            total_size += 12 + (uint64_t)chunks[i].count * BLK_SIZE;
            raw_blocks += chunks[i].count;
        } else {
            total_size += 16;
            fill_blocks += chunks[i].count;
        }
    }
    fprintf(stderr, "raw_blks=%llu fill_blks=%llu chunks=%zu sparse_size=%llu expanded=%llu\n",
            (unsigned long long)raw_blocks, (unsigned long long)fill_blocks, nchunks,
            (unsigned long long)total_size, (unsigned long long)total_blocks * BLK_SIZE);
    *total_size_out = total_size;
    *total_blks_out = (uint32_t)total_blocks;
    return 0;
}

static int emit_sparse(const char *path, uint64_t total_size, uint32_t total_blks) {
    FILE *in = fopen(path, "rb");
    if (!in) { perror(path); return -1; }

    unsigned char hdr[28];
    put32(hdr + 0, 0xed26ff3au);
    put16(hdr + 4, 1);
    put16(hdr + 6, 0);
    put16(hdr + 8, 28);
    put16(hdr + 10, 12);
    put32(hdr + 12, BLK_SIZE);
    put32(hdr + 16, total_blks);
    put32(hdr + 20, (uint32_t)nchunks);
    put32(hdr + 24, 0);
    if (fwrite(hdr, 1, sizeof(hdr), stdout) != sizeof(hdr)) { perror("write header"); return -1; }

    unsigned char chdr[12];
    unsigned char *data = malloc(1024 * 1024);
    if (!data) { perror("malloc"); return -1; }
    uint64_t written = 28;

    for (size_t i = 0; i < nchunks; i++) {
        const struct chunk *c = &chunks[i];
        put16(chdr + 0, (uint16_t)c->type);
        put16(chdr + 2, 0);
        put32(chdr + 4, c->count);
        if (c->type == CHUNK_FILL) {
            put32(chdr + 8, 16);
            if (fwrite(chdr, 1, 12, stdout) != 12) { perror("write fill hdr"); return -1; }
            unsigned char fv[4];
            put32(fv, c->fill);
            if (fwrite(fv, 1, 4, stdout) != 4) { perror("write fill"); return -1; }
            written += 16;
        } else {
            uint64_t bytes = (uint64_t)c->count * BLK_SIZE;
            put32(chdr + 8, (uint32_t)(12 + bytes));
            if (fwrite(chdr, 1, 12, stdout) != 12) { perror("write raw hdr"); return -1; }
            written += 12;
            if (fseeko(in, (off_t)((uint64_t)c->start * BLK_SIZE), SEEK_SET) != 0) {
                perror("fseeko"); return -1;
            }
            uint64_t left = bytes;
            while (left) {
                size_t n = left > 1024 * 1024 ? 1024 * 1024 : (size_t)left;
                if (fread(data, 1, n, in) != n) { perror("read raw"); return -1; }
                if (fwrite(data, 1, n, stdout) != n) { perror("write raw"); return -1; }
                left -= n;
            }
            written += bytes;
        }
    }
    fflush(stdout);
    fclose(in);
    free(data);
    if (written != total_size) {
        fprintf(stderr, "size mismatch: wrote %llu expected %llu\n",
                (unsigned long long)written, (unsigned long long)total_size);
        return -1;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "Usage: %s RAW size|emit\n", argv[0]);
        return 2;
    }
    uint64_t total_size = 0;
    uint32_t total_blks = 0;
    if (scan_file(argv[1], &total_size, &total_blks) != 0)
        return 1;
    if (strcmp(argv[2], "size") == 0) {
        printf("%llu\n", (unsigned long long)total_size);
        return 0;
    } else if (strcmp(argv[2], "emit") == 0) {
        return emit_sparse(argv[1], total_size, total_blks) == 0 ? 0 : 1;
    }
    fprintf(stderr, "unknown mode %s\n", argv[2]);
    return 2;
}
