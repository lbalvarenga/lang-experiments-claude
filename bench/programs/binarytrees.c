// binary-trees, Computer Language Benchmarks Game, with arenas.
#include "common.h"

typedef struct Node { struct Node *left, *right; } Node;

static Node *build(Arena *a, i64 depth) {
  Node *n = NEW(a, Node);
  if (depth > 0) {
    n->left = build(a, depth - 1);
    n->right = build(a, depth - 1);
  }
  return n;
}

static i64 check(Node *n) {
  if (!n->left) return 1;
  return 1 + check(n->left) + check(n->right);
}

int main(int argc, char **argv) {
  i64 max = arg_int(argc, argv, 1, 20);
  Arena stretch = {0}, lasting = {0}, a = {0};
  printf("%ld\n", check(build(&stretch, max + 1)));
  Node *keep = build(&lasting, max);
  for (i64 d = 4; d <= max; d += 4) {
    i64 n = 1l << (max - d + 4), sum = 0;
    for (i64 i = 0; i < n; i++) {
      sum += check(build(&a, d));
      arena_reset(&a);
    }
    printf("%ld %ld %ld\n", n, d, sum);
  }
  printf("%ld\n", check(keep));
}
