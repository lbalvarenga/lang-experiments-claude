// Quicksort, from the Stanford small integer benchmarks.
#include "common.h"

static void quicksort(i32 *a, i64 l, i64 r) {
  i64 i = l, j = r;
  i32 x = a[(l + r) / 2];
  do {
    while (a[i] < x) i++;
    while (x < a[j]) j--;
    if (i <= j) {
      i32 w = a[i];
      a[i] = a[j];
      a[j] = w;
      i++;
      j--;
    }
  } while (i <= j);
  if (l < j) quicksort(a, l, j);
  if (i < r) quicksort(a, i, r);
}

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 5000000);
  Arena arena = {0};
  i32 *a = MAKE(&arena, i32, n);
  u32 seed = 74755;
  for (i64 i = 0; i < n; i++) {
    seed = seed * 1309 + 13849;
    a[i] = (i32)(seed >> 4);
  }
  quicksort(a, 0, n - 1);
  u32 h = 0;
  for (i64 i = 0; i < n; i++) {
    if (i > 0 && a[i - 1] > a[i]) printf("not sorted\n");
    h = h * 31 + (u32)a[i];
  }
  printf("%u\n", h);
}
