// Integer matrix multiplication, from the Stanford small integer benchmarks.
#include "common.h"
#define N 300

static i32 a[N][N], b[N][N], c[N][N];

static i32 inner(i64 row, i64 column) {
  i32 sum = 0;
  for (i64 i = 0; i < N; i++) sum += a[row][i] * b[i][column];
  return sum;
}

int main(int argc, char **argv) {
  i64 rounds = arg_int(argc, argv, 1, 80);
  u32 seed = 74755, h = 0;
  for (i64 i = 0; i < N; i++)
    for (i64 j = 0; j < N; j++) {
      seed = seed * 1309 + 13849;
      a[i][j] = (i32)(seed >> 8 & 127) - 60;
      seed = seed * 1309 + 13849;
      b[i][j] = (i32)(seed >> 8 & 127) - 60;
    }
  for (i64 r = 0; r < rounds; r++) {
    for (i64 i = 0; i < N; i++)
      for (i64 j = 0; j < N; j++) c[i][j] = inner(i, j);
    a[r][r] += c[r][N - 1 - r] & 15;
  }
  for (i64 i = 0; i < N; i++)
    for (i64 j = 0; j < N; j++) h = h * 31 + (u32)c[i][j];
  printf("%u\n", h);
}
