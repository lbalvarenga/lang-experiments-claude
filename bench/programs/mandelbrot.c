// mandelbrot, Computer Language Benchmarks Game. Prints a checksum of the
// bitmap instead of the bitmap.
#include "common.h"

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 4000);
  u32 sum = 0;
  for (i64 y = 0; y < n; y++) {
    u32 bits = 0;
    double ci = 2.0 * y / n - 1.0;
    for (i64 x = 0; x < n; x++) {
      double cr = 2.0 * x / n - 1.5;
      double zr = 0, zi = 0, tr = 0, ti = 0;
      i64 i = 0;
      for (; i < 50 && tr + ti <= 4.0; i++) {
        zi = 2.0 * zr * zi + ci;
        zr = tr - ti + cr;
        tr = zr * zr;
        ti = zi * zi;
      }
      bits = bits << 1 | (tr + ti <= 4.0);
      if ((x & 7) == 7) {
        sum = sum * 31 + (bits & 255);
        bits = 0;
      }
    }
  }
  printf("%u\n", sum);
}
