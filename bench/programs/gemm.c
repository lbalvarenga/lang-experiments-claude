// gemm, PolyBench/C 4.2 (linear-algebra/blas), with its loop order.
#include "common.h"
#define NI 320
#define NJ 320
#define NK 320

static double A[NI][NK], B[NK][NJ], C[NI][NJ];

static void gemm(double alpha, double beta) {
  for (i64 i = 0; i < NI; i++) {
    for (i64 j = 0; j < NJ; j++) C[i][j] *= beta;
    for (i64 k = 0; k < NK; k++)
      for (i64 j = 0; j < NJ; j++) C[i][j] += alpha * A[i][k] * B[k][j];
  }
}

int main(int argc, char **argv) {
  i64 rounds = arg_int(argc, argv, 1, 60);
  for (i64 i = 0; i < NI; i++)
    for (i64 j = 0; j < NJ; j++) C[i][j] = (double)((i * j + 1) % NI) / NI;
  for (i64 i = 0; i < NI; i++)
    for (i64 j = 0; j < NK; j++) A[i][j] = (double)(i * (j + 1) % NK) / NK;
  for (i64 i = 0; i < NK; i++)
    for (i64 j = 0; j < NJ; j++) B[i][j] = (double)(i * (j + 2) % NJ) / NJ;
  for (i64 r = 0; r < rounds; r++) gemm(1.5, 0.5);
  double sum = 0;
  for (i64 i = 0; i < NI; i++)
    for (i64 j = 0; j < NJ; j++) sum += C[i][j];
  printf("%.6f\n", sum / (NI * NJ));
}
