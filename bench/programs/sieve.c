// Sieve of Eratosthenes, after the BYTE benchmark (Gilbreath, 1981).
#include "common.h"
#define SIZE 1000000

static u8 flags[SIZE + 1];

int main(int argc, char **argv) {
  i64 rounds = arg_int(argc, argv, 1, 120), count = 0;
  for (i64 r = 0; r < rounds; r++) {
    count = 0;
    for (i64 i = 0; i <= SIZE; i++) flags[i] = 1;
    for (i64 i = 0; i <= SIZE; i++) {
      if (!flags[i]) continue;
      i64 prime = i + i + 3;
      for (i64 k = i + prime; k <= SIZE; k += prime) flags[k] = 0;
      count++;
    }
  }
  printf("%ld\n", count);
}
