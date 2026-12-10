// Towers of Hanoi, from the Stanford small integer benchmarks.
#include "common.h"

static i32 stack[4][32], top[4];
static i64 moves;

static void push(i64 disc, i64 s) {
  if (top[s] > 0 && stack[s][top[s] - 1] <= disc) exit(1);
  stack[s][top[s]++] = disc;
}

static i64 pop(i64 s) {
  if (top[s] == 0) exit(1);
  return stack[s][--top[s]];
}

static void tower(i64 from, i64 to, i64 n) {
  if (n == 1) {
    push(pop(from), to);
    moves++;
    return;
  }
  i64 other = 6 - from - to;
  tower(from, other, n - 1);
  push(pop(from), to);
  moves++;
  tower(other, to, n - 1);
}

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 27);
  for (i64 d = n; d > 0; d--) push(d, 1);
  tower(1, 2, n);
  printf("%ld %d\n", moves, top[2]);
}
