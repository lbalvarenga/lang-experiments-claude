// Stage-0 compiler: just enough LGE to build src/. One pass over the
// tokens, no AST, no optimization, no floats. Values live in x0 (slices in
// x0:x1) and temporaries on the machine stack.
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t i64;

enum { TEXT_BASE = 0x400000, DATA_BASE = 0x10000000, BSS_BASE = 0x20000000 };

// ---- Tokens ----

typedef enum { T_EOF, T_IDENT, T_INT, T_STR, T_PUNCT } TokKind;

typedef struct {
  TokKind kind;
  const char *s;
  int n;
  i64 val;
  const char *file;
  int line;
} Tok;

static Tok *toks;
static int ntoks, captoks, pos;

static void die(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  if (toks && pos < ntoks) fprintf(stderr, "%s:%d: ", toks[pos].file, toks[pos].line);
  vfprintf(stderr, fmt, ap);
  fprintf(stderr, "\n");
  exit(1);
}

static void *grow(void *p, int n, int *cap, size_t size) {
  if (n < *cap) return p;
  *cap = *cap ? *cap * 2 : 1024;
  return realloc(p, *cap * size);
}

static Tok *add_tok(TokKind kind, const char *s, int n, const char *file, int line) {
  toks = grow(toks, ntoks, &captoks, sizeof(Tok));
  toks[ntoks] = (Tok){kind, s, n, 0, file, line};
  return &toks[ntoks++];
}

static int is_word(int c) {
  return c == '_' || (c >= '0' && c <= '9') || ((c | 32) >= 'a' && (c | 32) <= 'z');
}

static int tok_is(const Tok *t, const char *s) {
  return (int)strlen(s) == t->n && !memcmp(t->s, s, t->n);
}

static int ends_statement(const Tok *t) {
  static const char *kw[] = {"if", "for", "else", "switch", "case", "default", "fn", "struct",
                             "enum", "const", "var", "as"};
  if (t->kind == T_INT || t->kind == T_STR) return 1;
  if (t->kind == T_PUNCT) return tok_is(t, ")") || tok_is(t, "]") || tok_is(t, "}") ||
                                 tok_is(t, "++") || tok_is(t, "--");
  for (size_t i = 0; i < sizeof kw / sizeof *kw; i++)
    if (tok_is(t, kw[i])) return 0;
  return 1;
}

static int escape(const char **p) {
  int c = *(*p)++;
  if (c != '\\') return (u8)c;
  c = *(*p)++;
  switch (c) {
  case 'n': return '\n';
  case 't': return '\t';
  case 'r': return '\r';
  case '0': return 0;
  case 'x': {
    char hex[3] = {(*p)[0], (*p)[1], 0};
    *p += 2;
    return strtol(hex, 0, 16);
  }
  }
  return c;
}

static void lex(const char *file) {
  FILE *f = fopen(file, "rb");
  if (!f) die("cannot open %s", file);
  fseek(f, 0, SEEK_END);
  long size = ftell(f);
  rewind(f);
  char *src = malloc(size + 2);
  if (fread(src, 1, size, f) != (size_t)size) die("cannot read %s", file);
  fclose(f);
  src[size] = '\n';
  src[size + 1] = 0;

  static const char *puncts[] = {"<<=", ">>=", ":=", "==", "!=", "<=", ">=", "&&", "||", "<<", ">>",
                                 "+=",  "-=",  "*=", "/=", "%=", "&=", "|=", "^=", "++", "--"};
  int line = 1, first = ntoks;
  for (const char *p = src; *p;) {
    if (*p == '\n') {
      if (ntoks > first && toks[ntoks - 1].line == line && ends_statement(&toks[ntoks - 1]))
        add_tok(T_PUNCT, ";", 1, file, line);
      line++, p++;
    } else if (*p == ' ' || *p == '\t' || *p == '\r') {
      p++;
    } else if (p[0] == '/' && p[1] == '/') {
      while (*p != '\n') p++;
    } else if (*p >= '0' && *p <= '9') {
      int base = 10;
      u64 v = 0;
      const char *s = p;
      if (p[0] == '0' && (p[1] == 'x' || p[1] == 'b')) base = p[1] == 'x' ? 16 : 2, p += 2;
      for (; is_word(*p); p++)
        if (*p != '_') v = v * base + (*p <= '9' ? *p - '0' : (*p | 32) - 'a' + 10);
      add_tok(T_INT, s, p - s, file, line)->val = v;
    } else if (is_word(*p)) {
      const char *s = p;
      while (is_word(*p)) p++;
      add_tok(T_IDENT, s, p - s, file, line);
    } else if (*p == '\'') {
      const char *s = p++;
      int c = escape(&p);
      p++;
      add_tok(T_INT, s, p - s, file, line)->val = c;
    } else if (*p == '"') {
      char *out = malloc(strlen(p) < 4096 ? strlen(p) + 1 : 4096);
      int n = 0;
      for (p++; *p != '"';) out[n++] = escape(&p);
      p++;
      add_tok(T_STR, out, n, file, line);
    } else {
      int n = 1;
      for (size_t i = 0; i < sizeof puncts / sizeof *puncts; i++)
        if (!strncmp(p, puncts[i], strlen(puncts[i]))) {
          n = strlen(puncts[i]);
          break;
        }
      add_tok(T_PUNCT, p, n, file, line);
      p += n;
    }
  }
}

static int at(const char *s) {
  return toks[pos].kind != T_STR && toks[pos].kind != T_INT && tok_is(&toks[pos], s);
}
static int accept(const char *s) { return at(s) ? pos++, 1 : 0; }
static void expect(const char *s) {
  if (!accept(s)) die("expected '%s' before '%.*s'", s, toks[pos].n, toks[pos].s);
}
static Tok *ident(void) {
  if (toks[pos].kind != T_IDENT) die("expected a name before '%.*s'", toks[pos].n, toks[pos].s);
  return &toks[pos++];
}
static void end_statement(void) {
  if (!at("}")) expect(";");
}

// ---- Types and symbols ----

typedef enum { K_VOID, K_INT, K_BOOL, K_UNTYPED, K_NIL, K_PTR, K_SLICE, K_ARRAY, K_STRUCT } Kind;

typedef struct Type Type;
typedef struct Field Field;
struct Field {
  Tok *name;
  Type *type;
  int off;
  Field *next;
};
struct Type {
  Kind kind;
  int size, align, is_signed;
  Type *elem;
  i64 len;
  Field *fields;
  int body; // token index of an unresolved struct's fields
};

static Type t_void = {K_VOID}, t_bool = {K_BOOL, 1, 1}, t_untyped = {K_UNTYPED, 8, 8, 1},
            t_nil = {K_NIL, 8, 8}, t_u8 = {K_INT, 1, 1}, t_u64 = {K_INT, 8, 8}, t_i64 = {K_INT, 8, 8, 1};

typedef enum { S_CONST, S_TYPE, S_GLOBAL, S_LOCAL, S_FUNC } SymKind;
typedef struct Sym Sym;
struct Sym {
  SymKind kind;
  const char *s;
  int n;
  Type *type; // return type for functions
  i64 val;    // constant, address, or frame offset
  int body, nparams, resolved;
  Type *params[16];
  Tok *param_names[16];
  int *calls, ncalls, capcalls;
  Sym *next;
};

static Sym *globals[4096], *locals;

static unsigned hash(const char *s, int n) {
  unsigned h = 5381;
  while (n--) h = h * 33 + (u8)*s++;
  return h % 4096;
}

static Sym *new_sym(SymKind kind, const char *s, int n, Type *type, i64 val) {
  Sym *y = calloc(1, sizeof *y);
  y->kind = kind, y->s = s, y->n = n, y->type = type, y->val = val;
  return y;
}

static Sym *add_global(SymKind kind, const char *s, int n, Type *type, i64 val) {
  Sym *y = new_sym(kind, s, n, type, val), **h = &globals[hash(s, n)];
  for (Sym *o = *h; o; o = o->next)
    if (o->n == n && !memcmp(o->s, s, n)) die("'%.*s' is declared twice", n, s);
  y->next = *h;
  return *h = y;
}

static Sym *find(const Tok *t) {
  for (Sym *y = locals; y; y = y->next)
    if (y->n == t->n && !memcmp(y->s, t->s, t->n)) return y;
  for (Sym *y = globals[hash(t->s, t->n)]; y; y = y->next)
    if (y->n == t->n && !memcmp(y->s, t->s, t->n)) return y;
  return 0;
}

static Type *derived(Kind kind, Type *elem, i64 len) {
  Type *t = calloc(1, sizeof *t);
  *t = (Type){kind, 8, 8, 0, elem, len};
  if (kind == K_SLICE) t->size = 16;
  return t;
}

static i64 const_expr(int prec);
static void layout(Type *t);

static Type *parse_type(void) {
  if (accept("*")) return derived(K_PTR, parse_type(), 0);
  if (accept("[")) {
    if (accept("]")) return derived(K_SLICE, parse_type(), 0);
    i64 n = const_expr(0);
    expect("]");
    return derived(K_ARRAY, parse_type(), n);
  }
  Tok *t = ident();
  Sym *y = find(t);
  if (!y || y->kind != S_TYPE) die("unknown type '%.*s'", t->n, t->s);
  return y->type;
}

// Sizes are computed on demand so that declarations can come in any order.
static void layout(Type *t) {
  if (t->kind == K_ARRAY && !t->size) return;
  if (t->kind == K_ARRAY) {
    layout(t->elem);
    t->size = t->elem->size * t->len;
    t->align = t->elem->align;
  }
  if (t->kind != K_STRUCT || !t->body) return;
  int save = pos, off = 0;
  pos = t->body;
  t->body = 0;
  t->align = 1;
  Field **tail = &t->fields;
  while (!accept("}")) {
    Field *f = calloc(1, sizeof *f);
    f->name = ident();
    f->type = parse_type();
    end_statement();
    layout(f->type);
    off = (off + f->type->align - 1) & -f->type->align;
    f->off = off;
    off += f->type->size;
    if (f->type->align > t->align) t->align = f->type->align;
    *tail = f;
    tail = &f->next;
  }
  t->size = (off + t->align - 1) & -t->align;
  pos = save;
}

static int precedence(void) {
  if (toks[pos].kind != T_PUNCT) return 0;
  static const struct { const char *s; int p; } ops[] = {
    {"||", 1}, {"&&", 2}, {"==", 3}, {"!=", 3}, {"<", 3}, {"<=", 3}, {">", 3}, {">=", 3}, {"+", 4},
    {"-", 4},  {"|", 4},  {"^", 4},  {"*", 5},  {"/", 5}, {"%", 5},  {"<<", 5}, {">>", 5}, {"&", 5}};
  for (size_t i = 0; i < sizeof ops / sizeof *ops; i++)
    if (tok_is(&toks[pos], ops[i].s)) return ops[i].p;
  return 0;
}

static void resolve_const(Sym *y) {
  if (y->resolved) return;
  int save = pos;
  pos = y->body;
  y->val = const_expr(0);
  y->resolved = 1;
  pos = save;
}

static i64 const_primary(void) {
  Tok *t = &toks[pos++];
  if (t->kind == T_INT) return t->val;
  if (tok_is(t, "-")) return -const_primary();
  if (tok_is(t, "~")) return ~const_primary();
  if (tok_is(t, "(")) {
    i64 v = const_expr(0);
    expect(")");
    return v;
  }
  if (tok_is(t, "sizeof")) {
    expect("(");
    Type *ty = parse_type();
    expect(")");
    layout(ty);
    return ty->size;
  }
  Sym *y = t->kind == T_IDENT ? find(t) : 0;
  if (!y || y->kind != S_CONST) pos--, die("not a constant: '%.*s'", t->n, t->s);
  resolve_const(y);
  return y->val;
}

static i64 const_expr(int prec) {
  i64 a = const_primary();
  for (int p; (p = precedence()) > prec;) {
    Tok *op = &toks[pos++];
    i64 b = const_expr(p);
    if (tok_is(op, "+")) a += b;
    else if (tok_is(op, "-")) a -= b;
    else if (tok_is(op, "*")) a *= b;
    else if (tok_is(op, "/")) a /= b;
    else if (tok_is(op, "|")) a |= b;
    else if (tok_is(op, "&")) a &= b;
    else if (tok_is(op, "^")) a ^= b;
    else if (tok_is(op, "<<")) a = (i64)((u64)a << b);
    else if (tok_is(op, ">>")) a >>= b;
    else die("operator not supported in a constant");
  }
  return a;
}

// ---- Machine code ----

static u32 *code;
static int ncode, capcode;
static u8 *data;
static int ndata, capdata;
static i64 bss = BSS_BASE;

static int emit(u32 w) {
  code = grow(code, ncode, &capcode, 4);
  code[ncode] = w;
  return ncode++;
}

static void mov_imm(int rd, u64 v) {
  int inv = (i64)v < 0;
  emit((inv ? 0x92800000 : 0xD2800000) | ((inv ? ~v : v) & 0xFFFF) << 5 | rd);
  for (int s = 1; s < 4; s++)
    if ((v >> 16 * s & 0xFFFF) != (inv ? 0xFFFF : 0))
      emit(0xF2800000 | s << 21 | (v >> 16 * s & 0xFFFF) << 5 | rd);
}

static void push(int r) { emit(0xF81F0FE0 | r); }
static void pop(int r) { emit(0xF84107E0 | r); }
static void alu(u32 op, int rd, int rn, int rm) { emit(op | rm << 16 | rn << 5 | rd); }
enum {
  ADD = 0x8B000000, SUB = 0xCB000000, AND = 0x8A000000, ORR = 0xAA000000, EOR = 0xCA000000,
  MUL = 0x9B007C00, SDIV = 0x9AC00C00, UDIV = 0x9AC00800, LSL = 0x9AC02000, LSR = 0x9AC02400,
  ASR = 0x9AC02800, UMULH = 0x9BC07C00, CMP = 0xEB00001F
};
enum { EQ, NE, HS, LO, HI = 8, LS, GE, LT, GT, LE };

static void patch(int at_, int target) {
  u32 d = target - at_;
  code[at_] |= (code[at_] >> 26 & 31) == 5 ? d & 0x3FFFFFF : (d & 0x7FFFF) << 5;
}
static int jump(void) { return emit(0x14000000); }
static void jump_to(int target) { patch(jump(), target); }
static int jump_zero(void) { return emit(0xB4000000); }
static int jump_nonzero(void) { return emit(0xB5000000); }

static void load(Type *t, int rd, int rn, int off) {
  int s = t->size == 8 ? 3 : t->size == 4 ? 2 : t->size == 2 ? 1 : 0;
  u32 op = t->is_signed && s < 3 ? 0x39800000 : 0x39400000;
  emit(op | (u32)s << 30 | (off >> s) << 10 | rn << 5 | rd);
}
static void store(int size, int rt, int rn, int off) {
  int s = size == 8 ? 3 : size == 4 ? 2 : size == 2 ? 1 : 0;
  emit(0x39000000 | (u32)s << 30 | (off >> s) << 10 | rn << 5 | rt);
}

static void normalize(Type *t) {
  if (t->kind == K_BOOL || (t->kind == K_INT && t->size < 8))
    emit((t->is_signed ? 0x93400000 : 0xD3400000) | (t->size * 8 - 1) << 10);
}

// ---- Expressions ----

typedef struct {
  Type *type;
  int lvalue; // x0 holds the address
} Val;

static int frame, max_frame;
static Type *ret_type;

static Val expr(int prec);

static int is_const(Type *t) { return t->kind == K_UNTYPED || t->kind == K_NIL; }

static Type *rvalue(Val v) {
  if (!v.lvalue) return v.type;
  if (v.type->kind == K_SLICE) {
    emit(0xA9400400); // ldp x0, x1, [x0]
  } else if (v.type->kind == K_ARRAY || v.type->kind == K_STRUCT) {
    die("aggregate used as a value");
  } else {
    load(v.type, 0, 0, 0);
  }
  return v.type;
}

static Type *value(void) { return rvalue(expr(0)); }

static i64 alloc_local(Type *t) {
  layout(t);
  frame = (frame + t->size + 15) & ~15;
  if (frame > max_frame) max_frame = frame;
  return frame;
}
static void local_addr(int rd, i64 off) {
  mov_imm(17, off);
  alu(SUB, rd, 29, 17);
}

static void scale(int size) {
  if (size == 1) return;
  mov_imm(17, size);
  alu(MUL, 0, 0, 17);
}

static void call(Sym *f) {
  if (f->ncalls == f->capcalls) f->calls = grow(f->calls, f->ncalls, &f->capcalls, sizeof(int));
  f->calls[f->ncalls++] = emit(0x94000000);
}

static Sym *func_named(const char *s) {
  Tok t = {T_IDENT, s, strlen(s)};
  Sym *y = find(&t);
  if (!y || y->kind != S_FUNC) die("missing function '%s'", s);
  return y;
}

static Val rv(Type *t) { return (Val){t, 0}; }

static Val builtin_or_call(Tok *name) {
  expect("(");
  if (tok_is(name, "sizeof")) {
    Type *t = parse_type();
    layout(t);
    mov_imm(0, t->size);
    expect(")");
    return rv(&t_untyped);
  }
  if (tok_is(name, "len")) {
    Val v = expr(0);
    expect(")");
    if (v.type->kind == K_ARRAY) mov_imm(0, v.type->len);
    else rvalue(v), emit(0xAA0103E0);
    return rv(&t_i64);
  }
  if (tok_is(name, "new") || tok_is(name, "make")) {
    int many = tok_is(name, "make");
    value();
    push(0);
    expect(",");
    Type *t = parse_type();
    layout(t);
    if (many) {
      expect(",");
      value();
      emit(0xAA0003E1);
      pop(0);
      push(1);
      push(0);
      emit(0xAA0103E0);
      scale(t->size);
    } else {
      mov_imm(0, t->size);
    }
    emit(0xAA0003E1);
    pop(0);
    call(func_named("arena_alloc"));
    if (many) pop(1);
    expect(")");
    return rv(derived(many ? K_SLICE : K_PTR, t, 0));
  }

  int words = 0;
  Sym *f = find(name);
  for (int i = 0; !accept(")"); i++) {
    if (i) expect(",");
    Type *t = value();
    push(0);
    words++;
    if (t->kind == K_SLICE) push(1), words++;
  }
  if (tok_is(name, "syscall")) {
    for (int r = 5; r >= 0; r--) pop(r);
    pop(8);
    emit(0xD4000001);
    return rv(&t_i64);
  }
  if (tok_is(name, "trap")) {
    emit(0xD4200000);
    return rv(&t_void);
  }
  if (tok_is(name, "dc_zva")) {
    pop(0);
    emit(0xD50B7420);
    return rv(&t_void);
  }
  if (tok_is(name, "dczid")) {
    emit(0xD53B00E0);
    return rv(&t_u64);
  }
  if (tok_is(name, "clz") || tok_is(name, "ctz")) {
    pop(0);
    if (tok_is(name, "ctz")) emit(0xDAC00000);
    emit(0xDAC01000);
    return rv(&t_i64);
  }
  if (tok_is(name, "mulhi")) {
    pop(1), pop(0);
    alu(UMULH, 0, 0, 1);
    return rv(&t_u64);
  }
  if (!f || f->kind != S_FUNC) die("unknown function '%.*s'", name->n, name->s);
  while (words--) pop(words);
  call(f);
  return rv(f->type);
}

static i64 add_string(Tok *t) {
  i64 addr = DATA_BASE + ndata;
  for (int i = 0; i <= t->n; i++) {
    data = grow(data, ndata, &capdata, 1);
    data[ndata++] = i < t->n ? t->s[i] : 0;
  }
  return addr;
}

static Val primary(void) {
  Tok *t = &toks[pos++];
  if (t->kind == T_INT) {
    mov_imm(0, t->val);
    return rv(&t_untyped);
  }
  if (t->kind == T_STR) {
    mov_imm(0, add_string(t));
    mov_imm(1, t->n);
    return rv(derived(K_SLICE, &t_u8, 0));
  }
  if (tok_is(t, "(")) {
    Val v = expr(0);
    expect(")");
    return v;
  }
  if (t->kind != T_IDENT) pos--, die("unexpected '%.*s'", t->n, t->s);
  if (tok_is(t, "true") || tok_is(t, "false")) {
    mov_imm(0, t->n == 4);
    return rv(&t_bool);
  }
  if (tok_is(t, "nil")) {
    mov_imm(0, 0);
    return rv(&t_nil);
  }
  if (at("(")) return builtin_or_call(t);
  Sym *y = find(t);
  if (!y) pos--, die("unknown name '%.*s'", t->n, t->s);
  switch (y->kind) {
  case S_CONST:
    resolve_const(y);
    mov_imm(0, y->val);
    return rv(&t_untyped);
  case S_GLOBAL: mov_imm(0, y->val); return (Val){y->type, 1};
  case S_LOCAL: local_addr(0, y->val); return (Val){y->type, 1};
  default: die("'%.*s' is not a value", t->n, t->s);
  }
  return rv(&t_void);
}

// Leaves the base pointer in x0 (and a slice's length in x1).
static Type *index_base(Val v, int *is_slice) {
  *is_slice = v.type->kind == K_SLICE;
  if (v.type->kind == K_ARRAY) return v.type->elem;
  rvalue(v);
  if (v.type->kind == K_PTR && v.type->elem->kind == K_ARRAY) return v.type->elem->elem;
  if (v.type->kind != K_PTR && v.type->kind != K_SLICE) die("cannot index this");
  return v.type->elem;
}

static Val subscript(Val v) {
  int is_slice;
  i64 len = v.type->kind == K_ARRAY ? v.type->len : -1;
  Type *elem = index_base(v, &is_slice);
  layout(elem);
  push(1);
  push(0);
  if (at(":")) mov_imm(0, 0);
  else value();
  if (accept("]")) {
    scale(elem->size);
    pop(1);
    emit(0x910043FF); // add sp, sp, 16
    alu(ADD, 0, 0, 1);
    return (Val){elem, 1};
  }
  expect(":");
  push(0);
  if (at("]")) {
    if (is_slice) emit(0xF94013E0); // ldr x0, [sp, 32]
    else if (len >= 0) mov_imm(0, len);
    else die("slicing a pointer needs an upper bound");
  } else {
    value();
  }
  expect("]");
  pop(2);               // low
  alu(SUB, 1, 0, 2);    // length
  emit(0xAA0203E0);     // mov x0, x2
  scale(elem->size);
  pop(2);
  emit(0x910043FF);
  alu(ADD, 0, 0, 2);
  return rv(derived(K_SLICE, elem, 0));
}

static Val member(Val v) {
  Tok *name = ident();
  if (v.type->kind == K_SLICE) {
    int is_len = tok_is(name, "len");
    if (!v.lvalue) {
      if (is_len) emit(0xAA0103E0);
      return rv(is_len ? &t_i64 : derived(K_PTR, v.type->elem, 0));
    }
    if (is_len) emit(0x91002000);
    return (Val){is_len ? &t_i64 : derived(K_PTR, v.type->elem, 0), 1};
  }
  Type *t = v.type;
  if (t->kind == K_PTR) {
    rvalue(v);
    t = t->elem;
  }
  if (t->kind != K_STRUCT) die("no field '%.*s'", name->n, name->s);
  layout(t);
  for (Field *f = t->fields; f; f = f->next)
    if (f->name->n == name->n && !memcmp(f->name->s, name->s, name->n)) {
      mov_imm(17, f->off);
      alu(ADD, 0, 0, 17);
      return (Val){f->type, 1};
    }
  die("no field '%.*s'", name->n, name->s);
  return v;
}

static Val unary(void) {
  if (accept("-")) {
    Type *t = rvalue(unary());
    alu(SUB, 0, 31, 0);
    normalize(t);
    return rv(t);
  }
  if (accept("~")) {
    Type *t = rvalue(unary());
    emit(0xAA2003E0);
    normalize(t);
    return rv(t);
  }
  if (accept("!")) {
    Type *t = rvalue(unary());
    emit(0xD2400000); // eor x0, x0, 1
    return rv(t);
  }
  if (accept("*")) {
    Type *t = rvalue(unary());
    if (t->kind != K_PTR) die("cannot dereference this");
    return (Val){t->elem, 1};
  }
  if (accept("&")) {
    Val v = unary();
    if (!v.lvalue) die("cannot take this address");
    return rv(derived(K_PTR, v.type, 0));
  }
  Val v = primary();
  for (;;) {
    if (accept("[")) v = subscript(v);
    else if (accept(".")) v = member(v);
    else return v;
  }
}

static Val cast(void) {
  Val v = unary();
  while (accept("as")) {
    rvalue(v);
    v = rv(parse_type());
    normalize(v.type);
  }
  return v;
}

static int is_unsigned(Type *t) { return !is_const(t) && !t->is_signed; }

// Combines x1 (left) and x0 (right) into x0.
static Type *binary(Tok *op, Type *l, Type *r) {
  char c = op->s[0];
  Type *t = is_const(l) ? r : l;
  int shift = op->n >= 2 && op->s[0] == op->s[1] && (c == '<' || c == '>');
  if (shift) t = l;
  if (!shift && (c == '=' || c == '!' || c == '<' || c == '>')) {
    int u = is_unsigned(t), eq = op->n == 2, cond;
    if (c == '=') cond = EQ;
    else if (c == '!') cond = NE;
    else if (c == '<') cond = eq ? (u ? LS : LE) : (u ? LO : LT);
    else cond = eq ? (u ? HS : GE) : (u ? HI : GT);
    emit(CMP | 0 << 16 | 1 << 5);
    emit(0x9A9F07E0 | (cond ^ 1) << 12); // cset x0, cond
    return &t_bool;
  }
  if (shift) {
    if (t->size < 8) emit(0x92401000); // and x0, x0, 31
    alu(c == '<' ? LSL : is_unsigned(t) ? LSR : ASR, 0, 1, 0);
  } else if (c == '%') {
    alu(is_unsigned(t) ? UDIV : SDIV, 2, 1, 0);
    emit(0x9B008440); // msub x0, x2, x0, x1
  } else {
    alu(c == '+' ? ADD : c == '-' ? SUB : c == '*' ? MUL : c == '&' ? AND : c == '|' ? ORR
        : c == '^' ? EOR : is_unsigned(t) ? UDIV : SDIV, 0, 1, 0);
  }
  normalize(t);
  return t;
}

static Val expr(int prec) {
  Val v = cast();
  for (int p; (p = precedence()) > prec;) {
    Tok *op = &toks[pos++];
    Type *l = rvalue(v);
    if (p <= 2) {
      int skip = p == 2 ? jump_zero() : jump_nonzero();
      rvalue(expr(p));
      patch(skip, ncode);
      v = rv(&t_bool);
      continue;
    }
    push(0);
    Type *r = rvalue(expr(p));
    pop(1);
    v = rv(binary(op, l, r));
  }
  return v;
}

// ---- Statements ----

static int breaks[256], nbreaks, continues[256], ncontinues;

static void block(void);

// Copies or stores the value described by v to the address on the stack.
static void assign(Type *t, Val v) {
  layout(t);
  if (t->kind == K_STRUCT || t->kind == K_ARRAY) {
    if (!v.lvalue) die("bad aggregate assignment");
    pop(1);
    mov_imm(2, t->size);
    emit(0x38401403); // ldrb w3, [x0], 1
    emit(0x38001423); // strb w3, [x1], 1
    emit(0xF1000442); // subs x2, x2, 1
    emit(0x54000001 | (-3 & 0x7FFFF) << 5);
    return;
  }
  rvalue(v);
  pop(2);
  if (t->kind == K_SLICE) emit(0xA9000440); // stp x0, x1, [x2]
  else store(t->size, 0, 2, 0);
}

static Sym *add_local(Tok *name, Type *t) {
  Sym *y = new_sym(S_LOCAL, name->s, name->n, t, alloc_local(t));
  y->next = locals;
  return locals = y;
}

static void zero_local(Sym *y) {
  local_addr(0, y->val);
  mov_imm(1, (y->type->size + 15) & ~15);
  emit(0xA8817C1F); // stp xzr, xzr, [x0], 16
  emit(0xF1004021); // subs x1, x1, 16
  emit(0x54000001 | (-2 & 0x7FFFF) << 5);
}

static void simple(void) {
  if (toks[pos].kind == T_IDENT && tok_is(&toks[pos + 1], ":=")) {
    Tok *name = ident();
    pos++;
    Type *t = value();
    if (t->kind == K_UNTYPED) t = &t_i64;
    Sym *y = add_local(name, t);
    local_addr(2, y->val);
    if (t->kind == K_SLICE) emit(0xA9000440);
    else store(t->size, 0, 2, 0);
    return;
  }
  Val v = expr(0);
  Tok *op = &toks[pos];
  if (op->kind != T_PUNCT || tok_is(op, ";") || tok_is(op, "{") || tok_is(op, "}")) return;
  pos++;
  if (!v.lvalue) die("cannot assign to this");
  push(0);
  if (tok_is(op, "=")) {
    assign(v.type, expr(0));
    return;
  }
  load(v.type, 0, 0, 0);
  push(0);
  Type *r = &t_untyped;
  if (tok_is(op, "++") || tok_is(op, "--")) mov_imm(0, 1);
  else r = value();
  pop(1);
  binary(op, v.type, r);
  pop(2);
  store(v.type->size, 0, 2, 0);
}

static void if_stmt(void) {
  value();
  int skip = jump_zero();
  block();
  if (accept("else")) {
    int end = jump();
    patch(skip, ncode);
    if (accept("if")) if_stmt();
    else block();
    patch(end, ncode);
  } else {
    patch(skip, ncode);
  }
}

static void for_stmt(void) {
  int b0 = nbreaks, c0 = ncontinues, exit_ = -1, body = -1, next;
  Sym *scope = locals;
  if (at("{")) {
    next = ncode;
  } else {
    int classic = 0;
    for (int i = pos; !tok_is(&toks[i], "{") || toks[i].kind == T_STR; i++)
      if (toks[i].kind == T_PUNCT && tok_is(&toks[i], ";")) classic = 1;
    if (classic) {
      if (!at(";")) simple();
      expect(";");
    }
    int cond = next = ncode;
    if (!at(";")) value(), exit_ = jump_zero();
    if (classic) {
      expect(";");
      if (!at("{")) {
        body = jump();
        next = ncode;
        simple();
        jump_to(cond);
        patch(body, ncode);
      }
    }
  }
  block();
  jump_to(next);
  while (ncontinues > c0) patch(continues[--ncontinues], next);
  while (nbreaks > b0) patch(breaks[--nbreaks], ncode);
  if (exit_ >= 0) patch(exit_, ncode);
  locals = scope;
}

static void statement(void);

static void switch_stmt(void) {
  int ends[1024], nends = 0, next = -1;
  Type *t = value();
  if (t->kind == K_UNTYPED) t = &t_i64;
  i64 slot = alloc_local(&t_i64);
  local_addr(2, slot);
  store(8, 0, 2, 0);
  expect("{");
  while (!accept("}")) {
    if (next >= 0) patch(next, ncode);
    next = -1;
    if (accept("case")) {
      int hits[256], nhits = 0;
      local_addr(2, slot);
      load(&t_i64, 1, 2, 0);
      do {
        mov_imm(0, const_expr(0));
        emit(CMP | 0 << 16 | 1 << 5);
        hits[nhits++] = emit(0x54000000);
      } while (accept(","));
      next = jump();
      while (nhits) patch(hits[--nhits], ncode);
    } else {
      expect("default");
    }
    expect(":");
    Sym *scope = locals;
    while (accept(";")) {}
    while (!at("case") && !at("default") && !at("}")) statement();
    locals = scope;
    ends[nends++] = jump();
  }
  if (next >= 0) patch(next, ncode);
  while (nends) patch(ends[--nends], ncode);
}

static void epilogue(void) {
  emit(0x910003BF); // mov sp, x29
  emit(0xA8C17BFD); // ldp x29, x30, [sp], 16
  emit(0xD65F03C0);
}

static void statement(void) {
  if (accept(";")) return;
  if (accept("var")) {
    Tok *name = ident();
    Type *t = parse_type();
    if (accept("=")) {
      rvalue(expr(0));
      Sym *y = add_local(name, t);
      local_addr(2, y->val);
      if (t->kind == K_SLICE) emit(0xA9000440);
      else store(t->size, 0, 2, 0);
    } else {
      zero_local(add_local(name, t));
    }
  } else if (accept("if")) {
    if_stmt();
  } else if (accept("for")) {
    for_stmt();
  } else if (accept("switch")) {
    switch_stmt();
  } else if (accept("return")) {
    if (!at(";") && !at("}")) value();
    epilogue();
  } else if (accept("break")) {
    breaks[nbreaks++] = jump();
  } else if (accept("continue")) {
    continues[ncontinues++] = jump();
  } else if (at("{")) {
    block();
  } else {
    simple();
  }
  end_statement();
}

static void block(void) {
  Sym *scope = locals;
  int f = frame;
  expect("{");
  while (!accept("}")) statement();
  locals = scope;
  frame = f;
}

static void function(Sym *f) {
  pos = f->body;
  f->val = ncode;
  locals = 0;
  frame = max_frame = 0;
  ret_type = f->type;
  emit(0xA9BF7BFD); // stp x29, x30, [sp, -16]!
  emit(0x910003FD); // mov x29, sp
  int size = emit(0);
  emit(0);
  emit(0xCB3163FF); // sub sp, sp, x17
  for (int i = 0, r = 0; i < f->nparams; i++) {
    Sym *y = add_local(f->param_names[i], f->params[i]);
    local_addr(16, y->val);
    store(y->type->kind == K_SLICE ? 8 : y->type->size, r++, 16, 0);
    if (y->type->kind == K_SLICE) store(8, r++, 16, 8);
  }
  block();
  epilogue();
  code[size] = 0xD2800011 | (max_frame & 0xFFFF) << 5;
  code[size + 1] = 0xF2A00011 | (max_frame >> 16) << 5;
}

// ---- Top level ----

static Sym *funcs[4096];
static int nfuncs;

static void skip_block(void) {
  int depth = 0;
  do {
    if (toks[pos].kind == T_EOF) die("unexpected end of file");
    depth += at("{") - at("}");
    pos++;
  } while (depth);
}

// Types first, then everything that mentions them.
static void declare(int types) {
  for (pos = 0; toks[pos].kind != T_EOF;) {
    if (accept(";")) continue;
    if (accept("struct")) {
      Tok *t = ident();
      if (types) {
        Type *ty = calloc(1, sizeof *ty);
        ty->kind = K_STRUCT;
        ty->body = pos + 1;
        add_global(S_TYPE, t->s, t->n, ty, 0);
      }
      skip_block();
    } else if (accept("enum")) {
      i64 next = 0;
      expect("{");
      while (!accept("}")) {
        if (accept(",") || accept(";")) continue;
        Tok *t = ident();
        if (accept("=")) next = const_expr(0);
        if (types) add_global(S_CONST, t->s, t->n, 0, next)->resolved = 1;
        next++;
      }
    } else if (accept("const")) {
      Tok *t = ident();
      expect("=");
      if (types) add_global(S_CONST, t->s, t->n, 0, 0)->body = pos;
      while (!at(";")) pos++;
    } else if (accept("var")) {
      Tok *t = ident();
      if (types) {
        while (!at(";")) pos++;
        continue;
      }
      Type *ty = parse_type();
      layout(ty);
      if (accept("=")) die("the seed does not initialize globals");
      bss = (bss + 15) & ~15;
      add_global(S_GLOBAL, t->s, t->n, ty, bss);
      bss += ty->size;
    } else if (accept("fn")) {
      Tok *t = ident();
      if (!types) {
        Sym *f = funcs[nfuncs++] = add_global(S_FUNC, t->s, t->n, &t_void, 0);
        expect("(");
        while (!accept(")")) {
          f->param_names[f->nparams] = ident();
          f->params[f->nparams++] = parse_type();
          if (!at(")")) expect(",");
        }
        if (!at("{")) f->type = parse_type();
        f->body = pos;
      }
      while (!at("{")) pos++;
      skip_block();
    } else {
      die("expected a declaration before '%.*s'", toks[pos].n, toks[pos].s);
    }
  }
}

static void put(u8 *p, u64 v, int n) {
  while (n--) *p++ = v, v >>= 8;
}

static void segment(u8 *p, int flags, u64 off, u64 addr, u64 filesz, u64 memsz) {
  put(p, 1, 4), put(p + 4, flags, 4), put(p + 8, off, 8), put(p + 16, addr, 8), put(p + 24, addr, 8);
  put(p + 32, filesz, 8), put(p + 40, memsz, 8), put(p + 48, 4096, 8);
}

static void write_elf(const char *path) {
  u8 h[4096] = {0x7F, 'E', 'L', 'F', 2, 1, 1};
  u64 text = ncode * 4ul, data_off = (4096 + text + 4095) & ~4095ul;
  put(h + 16, 2, 2), put(h + 18, 183, 2), put(h + 20, 1, 4), put(h + 24, TEXT_BASE + 4096, 8);
  put(h + 32, 64, 8), put(h + 52, 64, 2), put(h + 54, 56, 2), put(h + 56, 3, 2);
  segment(h + 64, 5, 4096, TEXT_BASE + 4096, text, text);
  segment(h + 120, 4, data_off, DATA_BASE, ndata, ndata);
  segment(h + 176, 6, 0, BSS_BASE, 0, bss - BSS_BASE);
  FILE *f = fopen(path, "wb");
  if (!f) die("cannot write %s", path);
  fwrite(h, 1, sizeof h, f);
  fwrite(code, 4, ncode, f);
  fseek(f, data_off, SEEK_SET);
  fwrite(data, 1, ndata, f);
  fclose(f);
  chmod(path, 0755);
}

static void add_type(const char *name, Type t) {
  Type *p = malloc(sizeof t);
  *p = t;
  add_global(S_TYPE, name, strlen(name), p, 0);
}

int main(int argc, char **argv) {
  if (argc < 4 || strcmp(argv[1], "-o")) {
    fprintf(stderr, "usage: seed -o out file.lge...\n");
    return 2;
  }
  for (int i = 3; i < argc; i++) lex(argv[i]);
  add_tok(T_EOF, "", 0, argv[argc - 1], 0);

  for (int s = 1; s <= 8; s *= 2) {
    char *name = calloc(2, 16);
    sprintf(name, "i%d", s * 8), sprintf(name + 16, "u%d", s * 8);
    add_type(name, (Type){K_INT, s, s, 1});
    add_type(name + 16, (Type){K_INT, s, s, 0});
  }
  add_type("int", t_i64);
  add_type("uint", t_u64);
  add_type("bool", t_bool);
  add_type("str", *derived(K_SLICE, &t_u8, 0));

  declare(1);
  declare(0);
  emit(0x910003E0); // mov x0, sp
  call(func_named("rt_start"));
  for (int i = 0; i < nfuncs; i++) function(funcs[i]);
  for (int i = 0; i < nfuncs; i++)
    for (int j = 0; j < funcs[i]->ncalls; j++) patch(funcs[i]->calls[j], funcs[i]->val);
  write_elf(argv[2]);
}
