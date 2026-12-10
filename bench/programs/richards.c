// Richards, Martin Richards' operating system kernel simulation. Task bodies
// are selected by a switch instead of function pointers, which LGE lacks.
#include "common.h"

enum { IDLE, WORK, HANDLER_A, HANDLER_B, DEVICE_A, DEVICE_B, NTASKS };
enum { K_DEV, K_WORK };
enum { PACKET = 1, WAITING = 2, HELD = 4 };
#define BUFSIZE 4

typedef struct Packet {
  struct Packet *link;
  i64 id, kind, a1;
  i64 a2[BUFSIZE];
} Packet;

typedef struct Task {
  struct Task *link;
  i64 id, pri;
  Packet *queue;
  i64 state;
  i64 v1, v2;          // idle: lfsr, count. worker: handler, n
  Packet *work, *dev;  // handlers: queues. devices: pending in work
} Task;

static Task *task_table[NTASKS], *task_list, *current;
static i64 queue_count, hold_count;

static Packet *append(Packet *p, Packet *list) {
  p->link = 0;
  if (!list) return p;
  Packet *q = list;
  while (q->link) q = q->link;
  q->link = p;
  return list;
}

static Task *wait_task(void) {
  current->state |= WAITING;
  return current;
}

static Task *hold_self(void) {
  hold_count++;
  current->state |= HELD;
  return current->link;
}

static Task *release(i64 id) {
  Task *t = task_table[id];
  t->state &= ~HELD;
  return t->pri > current->pri ? t : current;
}

static Task *queue_packet(Packet *p) {
  Task *t = task_table[p->id];
  queue_count++;
  p->link = 0;
  p->id = current->id;
  if (!t->queue) {
    t->queue = p;
    t->state |= PACKET;
    if (t->pri > current->pri) return t;
  } else {
    t->queue = append(p, t->queue);
  }
  return current;
}

static Task *run_idle(Task *t) {
  t->v2--;
  if (t->v2 == 0) return hold_self();
  if (!(t->v1 & 1)) {
    t->v1 = t->v1 >> 1 & 32767;
    return release(DEVICE_A);
  }
  t->v1 = (t->v1 >> 1 & 32767) ^ 0xd008;
  return release(DEVICE_B);
}

static Task *run_worker(Task *t, Packet *p) {
  if (!p) return wait_task();
  t->v1 = HANDLER_A + HANDLER_B - t->v1;
  p->id = t->v1;
  p->a1 = 0;
  for (i64 i = 0; i < BUFSIZE; i++) {
    t->v2++;
    if (t->v2 > 26) t->v2 = 1;
    p->a2[i] = 'A' + t->v2 - 1;
  }
  return queue_packet(p);
}

static Task *run_handler(Task *t, Packet *p) {
  if (p) {
    if (p->kind == K_WORK) t->work = append(p, t->work);
    else t->dev = append(p, t->dev);
  }
  Packet *w = t->work;
  if (w) {
    i64 count = w->a1;
    if (count >= BUFSIZE) {
      t->work = w->link;
      return queue_packet(w);
    }
    Packet *d = t->dev;
    if (d) {
      t->dev = d->link;
      d->a1 = w->a2[count];
      w->a1 = count + 1;
      return queue_packet(d);
    }
  }
  return wait_task();
}

static Task *run_device(Task *t, Packet *p) {
  if (!p) {
    p = t->work;
    if (!p) return wait_task();
    t->work = 0;
    return queue_packet(p);
  }
  t->work = p;
  return hold_self();
}

static Task *run_task(Task *t) {
  Packet *p = 0;
  if (t->state == (WAITING | PACKET)) {
    p = t->queue;
    t->queue = p->link;
    t->state = t->queue ? PACKET : 0;
  }
  switch (t->id) {
  case IDLE: return run_idle(t);
  case WORK: return run_worker(t, p);
  case HANDLER_A: case HANDLER_B: return run_handler(t, p);
  default: return run_device(t, p);
  }
}

static void schedule(void) {
  current = task_list;
  while (current) {
    i64 s = current->state;
    if (s & HELD || s == WAITING) current = current->link;
    else current = run_task(current);
  }
}

static void add_task(Arena *a, i64 id, i64 pri, Packet *queue, i64 state, i64 v1, i64 v2) {
  Task *t = NEW(a, Task);
  t->link = task_list;
  t->id = id, t->pri = pri, t->queue = queue, t->state = state, t->v1 = v1, t->v2 = v2;
  task_list = t;
  task_table[id] = t;
}

static Packet *add_packet(Arena *a, Packet *link, i64 id, i64 kind) {
  Packet *p = NEW(a, Packet);
  p->link = link, p->id = id, p->kind = kind;
  return p;
}

static Packet *three(Arena *a, i64 id) {
  return add_packet(a, add_packet(a, add_packet(a, 0, id, K_DEV), id, K_DEV), id, K_DEV);
}

int main(int argc, char **argv) {
  i64 rounds = arg_int(argc, argv, 1, 1200);
  Arena a = {0};
  i64 queued = 0, held = 0;
  for (i64 r = 0; r < rounds; r++) {
    task_list = 0;
    queue_count = hold_count = 0;
    add_task(&a, IDLE, 0, 0, 0, 1, 10000);
    add_task(&a, WORK, 1000, add_packet(&a, add_packet(&a, 0, 0, K_WORK), 0, K_WORK), WAITING | PACKET, HANDLER_A, 0);
    add_task(&a, HANDLER_A, 2000, three(&a, DEVICE_A), WAITING | PACKET, 0, 0);
    add_task(&a, HANDLER_B, 3000, three(&a, DEVICE_B), WAITING | PACKET, 0, 0);
    add_task(&a, DEVICE_A, 4000, 0, WAITING, 0, 0);
    add_task(&a, DEVICE_B, 5000, 0, WAITING, 0, 0);
    schedule();
    queued += queue_count;
    held += hold_count;
    arena_reset(&a);
  }
  printf("%ld %ld\n", queued / rounds, held / rounds);
}
