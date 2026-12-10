// Queens, from the Stanford small integer benchmarks (Hennessy and Nye),
// generalized to any board size and counting every solution.
#include "common.h"

static u8 column[32], up[64], down[64];
static i64 size;

static i64 place(i64 row) {
  if (row == size) return 1;
  i64 found = 0;
  for (i64 c = 0; c < size; c++) {
    if (!column[c] && !up[row + c] && !down[row - c + size]) {
      column[c] = up[row + c] = down[row - c + size] = 1;
      found += place(row + 1);
      column[c] = up[row + c] = down[row - c + size] = 0;
    }
  }
  return found;
}

int main(int argc, char **argv) {
  size = arg_int(argc, argv, 1, 13);
  printf("%ld\n", place(0));
}
