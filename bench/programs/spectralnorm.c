// spectral-norm, Computer Language Benchmarks Game.
#include "common.h"

static double eval_a(i64 i, i64 j) { return 1.0 / (double)((i + j) * (i + j + 1) / 2 + i + 1); }

static void mul_av(double *v, double *out, i64 n) {
  for (i64 i = 0; i < n; i++) {
    double sum = 0;
    for (i64 j = 0; j < n; j++) sum += eval_a(i, j) * v[j];
    out[i] = sum;
  }
}

static void mul_atv(double *v, double *out, i64 n) {
  for (i64 i = 0; i < n; i++) {
    double sum = 0;
    for (i64 j = 0; j < n; j++) sum += eval_a(j, i) * v[j];
    out[i] = sum;
  }
}

static void mul_at_av(double *v, double *out, double *tmp, i64 n) {
  mul_av(v, tmp, n);
  mul_atv(tmp, out, n);
}

int main(int argc, char **argv) {
  i64 n = arg_int(argc, argv, 1, 3500);
  Arena a = {0};
  double *u = MAKE(&a, double, n), *v = MAKE(&a, double, n), *tmp = MAKE(&a, double, n);
  for (i64 i = 0; i < n; i++) u[i] = 1;
  for (i64 i = 0; i < 10; i++) {
    mul_at_av(u, v, tmp, n);
    mul_at_av(v, u, tmp, n);
  }
  double vbv = 0, vv = 0;
  for (i64 i = 0; i < n; i++) {
    vbv += u[i] * v[i];
    vv += v[i] * v[i];
  }
  printf("%.9f\n", sqrt(vbv / vv));
}
