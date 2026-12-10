// CRC-32 with a byte-wise table, as in the appendix of RFC 1952.
#include "common.h"

static u32 table[256];
static u8 buf[1 << 16];

static u32 update(u32 crc, const u8 *p, i64 n) {
  u32 c = ~crc;
  for (i64 i = 0; i < n; i++) c = table[(c ^ p[i]) & 255] ^ c >> 8;
  return ~c;
}

int main(int argc, char **argv) {
  i64 rounds = arg_int(argc, argv, 1, 5000);
  for (u32 n = 0; n < 256; n++) {
    u32 c = n;
    for (i64 k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ c >> 1 : c >> 1;
    table[n] = c;
  }
  for (i64 i = 0; i < (i64)sizeof buf; i++) buf[i] = i * 7 + (i >> 8);
  u32 crc = 0;
  for (i64 r = 0; r < rounds; r++) crc = update(crc, buf, sizeof buf);
  printf("%08x\n", crc);
}
