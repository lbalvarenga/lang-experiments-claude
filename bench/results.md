Ratios are LGE / GCC, so below 1.00 LGE is better.

| program | LGE s | time vs -O2 | 95% interval | time vs -O3 native | instr vs -O2 | D1 vs -O2 | BM vs -O2 | text |
|---|--:|--:|:-:|--:|--:|--:|--:|--:|
| binarytrees | 0.477 | 1.12 | 1.10-1.12 | 1.75 | 1.18 | 1.00 | 0.35 | 3084 / 1404 |
| crc32 | 0.633 | 0.99 | 0.99-1.00 | 1.00 | 1.15 | rare | rare | 1740 / 432 |
| fannkuch | 1.703 | 1.01 | 1.01-1.02 | 0.94 | 0.79 | rare | 0.95 | 2964 / 528 |
| fasta | 0.629 | 0.87 | 0.86-0.88 | 0.97 | 1.00 | rare | 0.96 | 2688 / 376 |
| gemm | 0.262 | 0.83 | 0.80-0.83 | 1.15 | 0.83 | 1.00 | rare | 4068 / 572 |
| intmm | 0.127 | 0.41 | 0.41-0.42 | 0.41 | 0.67 | 1.00 | rare | 2948 / 428 |
| knucleotide | 0.282 | 1.01 | 1.00-1.03 | 0.99 | 1.28 | 1.00 | 0.99 | 2588 / 448 |
| mandelbrot | 0.517 | 1.03 | 1.01-1.04 | 1.03 | 1.06 | rare | 1.34 | 2500 / 304 |
| nbody | 0.332 | 1.00 | 0.99-1.01 | 1.06 | 1.54 | rare | 0.99 | 4744 / 832 |
| queens | 0.171 | 1.01 | 0.99-1.01 | 1.00 | 0.88 | 0.02 | 1.00 | 2476 / 380 |
| quicksort | 0.309 | 1.01 | 1.00-1.01 | 0.99 | 0.85 | 0.99 | 0.96 | 2720 / 624 |
| richards | 0.243 | 1.23 | 1.23-1.24 | 1.42 | 1.04 | rare | 1.72 | 4560 / 2536 |
| sha256 | 0.386 | 1.04 | 1.03-1.04 | 1.01 | 1.22 | rare | 1.48 | 2632 / 1056 |
| sieve | 0.365 | 1.06 | 1.05-1.07 | 1.06 | 0.92 | 1.00 | 0.98 | 2552 / 292 |
| spectralnorm | 0.425 | 1.05 | 1.04-1.05 | 1.05 | 1.08 | rare | rare | 3956 / 900 |
| towers | 0.216 | 0.85 | 0.83-0.85 | 1.03 | 1.18 | rare | 1.97 | 2844 / 568 |
| **geometric mean** | | **0.947** | | **1.018** | **1.022** | | | |

15 interleaved rounds on CPU 7. Load average at start 0.91, 5.7 involuntary context switches per run. A fixed calibration loop took between 0.97 and 1.14 times its median (5th and 95th percentile).
