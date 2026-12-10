// fasta's random sequence generator, Computer Language Benchmarks Game.
// Counts the bases instead of writing them out.
#include "common.h"

static const double freq[15] = {0.27, 0.12, 0.12, 0.27, 0.02, 0.02, 0.02, 0.02,
                                0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02};
static double cumulative[15];
static i64 counts[15];

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 50000000);
  double sum = 0;
  for (i64 i = 0; i < 15; i++) {
    sum += freq[i];
    cumulative[i] = sum;
  }
  i64 seed = 42;
  for (i64 k = 0; k < n; k++) {
    seed = (seed * 3877 + 29573) % 139968;
    double r = (double)seed / 139968.0;
    i64 i = 0;
    while (i < 14 && cumulative[i] < r) i++;
    counts[i]++;
  }
  for (i64 i = 0; i < 15; i++) printf("%ld\n", counts[i]);
}
