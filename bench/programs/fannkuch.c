// fannkuch-redux, Computer Language Benchmarks Game.
#include "common.h"

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 11);
  i32 perm[16], perm1[16], count[16];
  i64 max_flips = 0, checksum = 0, r = n, perm_count = 0;
  for (i64 i = 0; i < n; i++) perm1[i] = i;
  for (;;) {
    for (; r != 1; r--) count[r - 1] = r;
    for (i64 i = 0; i < n; i++) perm[i] = perm1[i];
    i64 flips = 0;
    for (i32 k = perm[0]; k != 0; k = perm[0]) {
      for (i64 i = 0, j = k; i < j; i++, j--) {
        i32 t = perm[i];
        perm[i] = perm[j];
        perm[j] = t;
      }
      flips++;
    }
    if (flips > max_flips) max_flips = flips;
    if (perm_count & 1) checksum -= flips;
    else checksum += flips;
    for (;;) {
      if (r == n) {
        printf("%ld\nPfannkuchen(%ld) = %ld\n", checksum, n, max_flips);
        return 0;
      }
      i32 first = perm1[0];
      for (i64 i = 0; i < r; i++) perm1[i] = perm1[i + 1];
      perm1[r] = first;
      count[r]--;
      if (count[r] > 0) break;
      r++;
    }
    perm_count++;
  }
}
