Ratios are LGE / GCC, so below 1.00 LGE is better.

| program | LGE s | time vs -O2 | 95% interval | time vs -O3 native | instr vs -O2 | D1 vs -O2 | BM vs -O2 | text |
|---|--:|--:|:-:|--:|--:|--:|--:|--:|
| binarytrees | 0.492 | 1.11 | 1.11-1.13 | 1.71 | 1.18 | 1.00 | 0.35 | 3084 / 1404 |
| crc32 | 0.650 | 1.00 | 1.00-1.01 | 1.00 | 1.15 | rare | rare | 1740 / 432 |
| fannkuch | 1.706 | 1.01 | 1.01-1.02 | 0.94 | 0.79 | rare | 0.95 | 2964 / 528 |
| fasta | 0.635 | 0.89 | 0.87-0.92 | 0.98 | 1.00 | rare | 0.96 | 2688 / 376 |
| gemm | 0.257 | 0.83 | 0.82-0.83 | 1.15 | 0.83 | 1.00 | rare | 4068 / 572 |
| intmm | 0.125 | 0.41 | 0.41-0.41 | 0.41 | 0.67 | 1.00 | rare | 2948 / 428 |
| knucleotide | 0.254 | 0.97 | 0.94-1.07 | 0.93 | 1.28 | 1.00 | 0.99 | 2588 / 448 |
| mandelbrot | 0.508 | 1.02 | 1.02-1.02 | 1.02 | 1.06 | rare | 1.34 | 2500 / 304 |
| nbody | 0.328 | 0.99 | 0.99-0.99 | 1.06 | 1.54 | rare | 0.99 | 4744 / 832 |
| queens | 0.166 | 0.98 | 0.97-0.98 | 0.98 | 0.90 | 0.02 | 1.00 | 2492 / 380 |
| quicksort | 0.309 | 1.01 | 1.00-1.02 | 0.99 | 0.85 | 0.99 | 0.96 | 2720 / 624 |
| richards | 0.252 | 1.25 | 1.25-1.26 | 1.44 | 1.04 | rare | 1.72 | 4544 / 2536 |
| sha256 | 0.390 | 1.02 | 1.02-1.03 | 1.00 | 1.22 | rare | 1.48 | 2632 / 1056 |
| sieve | 0.353 | 1.06 | 1.05-1.06 | 1.06 | 0.92 | 1.00 | 0.98 | 2552 / 292 |
| spectralnorm | 0.426 | 1.05 | 1.04-1.05 | 1.05 | 1.08 | rare | rare | 3956 / 900 |
| towers | 0.215 | 0.85 | 0.84-0.85 | 1.03 | 1.18 | rare | 1.97 | 2848 / 568 |
| **geometric mean** | | **0.944** | | **1.012** | **1.023** | | | |

15 interleaved rounds on CPU 7. Load average at start 11.35, 6.1 involuntary context switches per run. A fixed calibration loop took between 0.96 and 1.25 times its median (5th and 95th percentile).
