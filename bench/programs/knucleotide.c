// The hash-table core of k-nucleotide, Computer Language Benchmarks Game:
// counts every 12-mer of a pseudorandom sequence in an open-addressing table.
#include "common.h"

typedef struct { u64 key; i64 count; } Entry;

static Entry *lookup(Entry *table, u64 mask, u64 key) {
  u64 h = key * 0x9e3779b97f4a7c15ull;
  for (u64 i = h >> 40 & mask;; i = (i + 1) & mask) {
    Entry *e = &table[i];
    if (e->key == key) return e;
    if (e->key == 0) {
      e->key = key;
      return e;
    }
  }
}

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 40000000);
  Arena a = {0};
  i64 size = 1 << 21;
  Entry *table = MAKE(&a, Entry, size);
  u32 seed = 42;
  u64 kmer = 0;
  for (i64 i = 0; i < n; i++) {
    seed = (seed * 3877 + 29573) % 139968;
    u64 base = (seed >> 3 ^ seed >> 9) & 3;
    kmer = (kmer << 2 | base) & 0xffffff;
    if (i >= 11) lookup(table, size - 1, kmer + 1)->count++;
  }
  i64 distinct = 0, most = 0;
  u64 sum = 0;
  for (i64 i = 0; i < size; i++) {
    if (!table[i].key) continue;
    distinct++;
    if (table[i].count > most) most = table[i].count;
    sum += table[i].key * table[i].count;
  }
  printf("%ld %ld %lu\n", distinct, most, sum);
}
