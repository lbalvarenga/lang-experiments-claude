// What the C versions share: argument parsing and the arena from lib/std.lge.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int32_t i32;
typedef int64_t i64;

static inline i64 arg_int(int argc, char **argv, int i, i64 otherwise) {
  return i < argc ? atoll(argv[i]) : otherwise;
}

typedef struct Chunk {
  struct Chunk *prev;
  i64 size;
} Chunk;

typedef struct {
  i64 cur, end;
  Chunk *chunk;
} Arena;

static __attribute__((unused)) void *arena_grow(Arena *a, i64 size) {
  i64 want = a->chunk ? a->chunk->size * 2 : 1 << 20;
  if (want > 1 << 28) want = 1 << 28;
  if (want < size + (i64)sizeof(Chunk)) want = (size + sizeof(Chunk) + 4095) & ~4095l;
  Chunk *c = mmap(0, want, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (c == MAP_FAILED) exit(1);
  c->prev = a->chunk;
  c->size = want;
  a->chunk = c;
  a->cur = (i64)c + sizeof(Chunk) + size;
  a->end = (i64)c + want;
  return c + 1;
}

static inline void *arena_alloc(Arena *a, i64 size) {
  i64 n = (size + 7) & ~7l;
  i64 p = a->cur;
  if (n > a->end - p) return arena_grow(a, n);
  a->cur = p + n;
  return (void *)p;
}

static __attribute__((unused)) void arena_reset(Arena *a) {
  Chunk *c = a->chunk;
  if (!c) return;
  for (Chunk *o = c->prev; o;) {
    Chunk *prev = o->prev;
    munmap(o, o->size);
    o = prev;
  }
  c->prev = 0;
  i64 start = (i64)(c + 1);
  memset((void *)start, 0, a->cur - start);
  a->cur = start;
}

#define NEW(a, T) ((T *)arena_alloc(a, sizeof(T)))
#define MAKE(a, T, n) ((T *)arena_alloc(a, (n) * sizeof(T)))
