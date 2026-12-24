/* sample.c: times one operation, call by call, on a table of inputs.
 *
 *   sample ADAPTER[:ARG]                                  lists the operations that run here (-u: with flags, and the others with - for inputs)
 *   sample ADAPTER[:ARG] SET OP TABLE OUT [options]       writes the raw times
 *     -s seconds (10)   -n most calls (4000000)   -l least calls, whatever the time (0)   -r seed (1)   -c cpu
 *     -b  disable speculative store bypass        -m MXCSR at the call (1f80)
 *     -w  nops of the probe (180; 400 for reorder buffers of 512 entries)
 *     -x  so many more calls on the same input, not timed, before the second timed one (0)
 *     -t  use the constant-rate counter, and do not ask for the cycle counter
 *     -a  count all cycles of the core by RDPRU (AMD; of use only where no hypervisor answers it)
 *     -d  sets PSTATE.DIT for the calls (AArch64 cores that have it)
 *     -p  leave the probe out (run.py does, unless given --probe)
 *     -q  first,count[,stride]: train the data-dependent prefetcher before each call (train.h; x86-64)
 *     -z  the seed modulo this number (up to 128) is the count of zero words stored between the copy of the input and the call (x86-64)
 *     -k  W or N and the nops that a wide core runs in a cycle: count calls on wide or on narrow cores only (macOS; -k W0 prints it)
 *   If the operation calls ct_mark, its time is taken from that call on.
 *   An @ in ADAPTER becomes the seed modulo 8, which picks one of the links of link.sh.
 *
 * The sampler knows nothing about classes of inputs: it treats all records of
 * the table alike, and judge.py alone knows which record belongs to which class.
 *
 *   - Records are drawn in random order, each equally often, and copied to one
 *     fixed buffer by the same code.  Their places in memory are dealt anew
 *     every few sweeps, so that no input keeps a cache set or a page.
 *   - Calls are recorded under random labels, turned back into record numbers at the end.
 *   - Each record is called twice in a row.  The first call comes after another
 *     input, the second after the same one.
 *   - A probe before each call tells whether the other hardware thread of the
 *     core is running.  The next call's probe is this call's probe afterwards.
 *   - The timed interval ends with a fixed number of dependent instructions whose
 *     latency depends on their operands.  The first byte of a record chooses the
 *     operands, and so inserts a known delay without a branch.
 *
 * TABLE: see load.h.
 * OUT: one line of JSON; i32 status and u64 hash of the output per record; then
 * u32 ticks, u16 probe ticks and u16 record per call, as three arrays.
 */
#define _GNU_SOURCE
#include <math.h>
#include <sched.h>
#include <signal.h>
#include <sys/mman.h>
#ifdef __APPLE__
#include <pthread.h>
#include <sys/qos.h>
#else
#include <linux/perf_event.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#endif
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "load.h"

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;

#if defined(__x86_64__)
#include <x86intrin.h>
#include "train.h"
#define MULTIPLY "imul %0,%0"
#define FP "x"
#define fence() __asm__ volatile("lfence" ::: "memory")
/* The core's cycles in user mode if user code may read them, else the TSC.  The kernel may move the
 * event to another counter when it switches tasks, so the number is read each time. */
static volatile struct perf_event_mmap_page *counter;
static int aperf;
static inline u64 rdpru(void) {
    u32 low, high;
    __asm__ volatile(".byte 0x0f, 0x01, 0xfd" : "=a"(low), "=d"(high) : "c"(1) : "cc");
    return (u64)high << 32 | low;
}
static inline u64 ticks(void) {
    fence();
    u64 t = counter ? __rdpmc((int)counter->index - 1) : aperf ? rdpru() : __rdtsc();
    fence();
    return t;
}
static void open_counter(void) {
    struct perf_event_attr a = {.type = PERF_TYPE_HARDWARE, .size = sizeof a, .config = PERF_COUNT_HW_CPU_CYCLES,
                                .pinned = 1, .exclude_kernel = 1, .exclude_hv = 1};
    int fd = (int)syscall(SYS_perf_event_open, &a, 0, -1, -1, 0);
    struct perf_event_mmap_page *p = fd < 0 ? MAP_FAILED : mmap(0, 4096, PROT_READ, MAP_SHARED, fd, 0);
    if (p != MAP_FAILED && p->cap_user_rdpmc && p->index) counter = p;
}
#elif defined(__aarch64__) /* the generic timer is coarse: limits are wider */
#define MULTIPLY "mul %0,%0,%0"
#define FP "w"
#define fence() __asm__ volatile("dsb ish\n\tisb" ::: "memory")
#define _mm_setcsr(x) (void)(x)
#define train() (void)0
#ifdef __APPLE__
static const int counter = 0;
#else
static volatile struct perf_event_mmap_page *counter; /* the core's cycles, where kernel.perf_user_access is 1 */
#endif
static int aperf;
static inline u64 ticks(void) {
    u64 t;
#ifndef __APPLE__
    if (counter) {
        u64 i = counter->index;
        if (i == 32) __asm__ volatile("isb\n\tmrs %0,pmccntr_el0\n\tisb" : "=r"(t)::"memory");
        else __asm__ volatile("msr pmselr_el0,%1\n\tisb\n\tmrs %0,pmxevcntr_el0\n\tisb" : "=r"(t) : "r"(i - 1) : "memory");
        return t;
    }
#endif
    __asm__ volatile("isb\n\tmrs %0,cntvct_el0\n\tisb" : "=r"(t)::"memory");
    return t;
}
static void open_counter(void) {
#ifndef __APPLE__
    struct perf_event_attr a = {.type = PERF_TYPE_HARDWARE, .size = sizeof a, .config = PERF_COUNT_HW_CPU_CYCLES, .config1 = 3,
                                .pinned = 1, .exclude_kernel = 1, .exclude_hv = 1};
    int fd = (int)syscall(SYS_perf_event_open, &a, 0, -1, -1, 0);
    struct perf_event_mmap_page *p = fd < 0 ? MAP_FAILED : mmap(0, 4096, PROT_READ, MAP_SHARED, fd, 0);
    if (p != MAP_FAILED && p->cap_user_rdpmc && p->index) counter = p;
#endif
}
/* PSTATE.DIT, by its system register name, for assemblers that do not know it */
static int set_dit(int on) {
    u64 v = (u64)on << 24, back;
    __asm__ volatile("msr s3_3_c4_c2_5, %1\n\tmrs %0, s3_3_c4_c2_5" : "=&r"(back) : "r"(v));
    return back == v;
}
#else
#error "no timer for this architecture"
#endif

static u64 state[2];
static inline u64 rnd(void) { /* Vigna's xorshift128+ */
    u64 a = state[0], b = state[1];
    state[0] = b;
    a ^= a << 23;
    state[1] = a ^ b ^ (a >> 17) ^ (b >> 26);
    return state[1] + b;
}
static void shuffle(u32 *v, u32 n) {
    for (u32 i = n - 1; i > 0; i--) {
        u32 k = (u32)(((rnd() >> 32) * (i + 1)) >> 32), t = v[i];
        v[i] = v[k];
        v[k] = t;
    }
}

#define REPEAT(n) _Pragma("GCC unroll 400") for (int r_ = 0; r_ < (n); r_++)

/* 3000 dependent additions: converts ticks to core cycles. */
#define CHAIN_CYCLES 3000.0
static __attribute__((noinline)) void chain(void) {
    u64 x = 1, y = 1;
    for (int i = 0; i < 30; i++) REPEAT(100) { x += y; __asm__ volatile("" : "+r"(x), "+r"(y)); }
}

/* Eight independent chains of 24 multiplications, each followed by nops.  A core
 * that runs one thread overlaps the chains; with two threads the reorder buffer
 * and the front end are halved and the probe takes about twice as long. */
#define PROBE(name, nops)                                                                              \
    static __attribute__((noinline, aligned(64))) void name(void) {                                    \
        for (int i = 0; i < 8; i++) {                                                                  \
            u64 x = 7;                                                                                 \
            __asm__ volatile(".rept 24\n\t" MULTIPLY "\n\t.endr\n\t.rept " #nops "\n\tnop\n\t.endr" : "+r"(x)); \
        }                                                                                              \
    }
PROBE(probe180, 180)
PROBE(probe400, 400)
static __attribute__((noinline)) void no_probe(void) { __asm__ volatile(""); }

/* The inserted delay: unit times 1, 4, 16 and 64 dependent steps, each group fast
 * or slow.  A step is a division (1/1 or 9/3: one cycle apart on recent Intel
 * cores) or, where these take the same time, a load of a pointer to itself
 * (within a cache line or across two), or an integer division (9/3 or a longer quotient). */
static struct { double d[4]; void *p[4]; u64 c[4], room[4]; u8 lines[128]; } steps __attribute__((aligned(128)));
static __attribute__((noinline)) void divisions(u64 unit) {
    double x = 1, zero = 0;
    fence();
    __asm__("" : "+" FP(zero));
#define GROUP(i, n) { double d = steps.d[i], c = d * d; x = x * zero + d; REPEAT(n) { x = c / x; __asm__ volatile("" : "+" FP(x)); } }
    do { GROUP(0, 1) GROUP(1, 4) GROUP(2, 16) GROUP(3, 64) } while (--unit);
#undef GROUP
}
static __attribute__((noinline)) void loads(u64 unit) {
    uintptr_t x = *(volatile u8 *)steps.lines + *(volatile u8 *)(steps.lines + 64), zero = 0;
    fence();
    __asm__("" : "+r"(zero));
#define GROUP(i, n) { x = (x & zero) + (uintptr_t)steps.p[i]; REPEAT(n) { memcpy(&x, (void *)x, sizeof x); __asm__ volatile("" : "+r"(x)); } }
    do { GROUP(0, 1) GROUP(1, 4) GROUP(2, 16) GROUP(3, 64) } while (--unit);
#undef GROUP
}
static u64 longer = 0xffff;
static __attribute__((noinline)) void integers(u64 unit) {
    u64 x = 0, zero = 0, three = 3;
    fence();
    __asm__("" : "+r"(zero), "+r"(three));
#define GROUP(i, n) { u64 c = steps.c[i]; REPEAT(n) { x = ((x & zero) | c) / three; __asm__ volatile("" : "+r"(x)); } }
    do { GROUP(0, 1) GROUP(1, 4) GROUP(2, 16) GROUP(3, 64) } while (--unit);
#undef GROUP
}
static inline void set_groups(u64 slow) {
    for (int i = 0; i < 4; i++) {
        steps.d[i] = 1 + 2 * (double)(slow >> i & 1);
        steps.c[i] = 9 + longer * (slow >> i & 1);
        steps.p[i] = steps.lines + 60 * (slow >> i & 1);
    }
}
/* Delay byte: bit 0 adds 1 step, bit 1 adds 4, bit 2 takes 16 away (that group
 * is slow by default), bit 3 adds 64 in one call of sixteen, bit 4 in all.  Times unit. */
static inline void set_delay(u64 byte, u64 random) {
    u64 rare = ((random & 15) - 1) >> 63;
    set_groups(((byte & 7) ^ 4) | (byte & rare << 3) | (byte >> 4 << 3));
}

/* macOS does not pin threads, and its counter ticks at 24 MHz.  The kind of core is told by the nops that it runs in a
 * cycle, and calls start at a random alignment to the tick. */
#ifdef __APPLE__
enum { coarse = 1 };
static int kind;
static double top;
static double width(void) {
    u64 n = 300, t0 = ticks();
    chain(), chain(), chain();
    u64 t1 = ticks();
    __asm__ volatile(".p2align 6\n1: .rept 160\n nop\n .endr\n subs %0,%0,1\n b.ne 1b" : "+r"(n)::"cc");
    return 48000.0 / (ticks() - t1) * (t1 - t0) / 9000;
}
static int right(void) {
    if (!kind) return 1;
    double w = width();
    return kind == 'W' ? w > 0.9 * top && w < 1.5 * top : w < 0.8 * top && w > 0.35 * top;
}
#define phase() for (volatile int s_ = rnd() >> 57; s_ > 0; s_--) {}
#else
enum { coarse = 0, kind = 0 };
#define right() 1
#define phase() (void)0
#endif

static int by_value(const void *a, const void *b) { return (*(u32 *)a > *(u32 *)b) - (*(u32 *)a < *(u32 *)b); }
/* Some counters advance in coarse steps (10 ns on AMD cores): an interval then reads as one of two
 * values, and the mean of the readings within a step of the quantile stands for it. */
static double grain = 1;
static double centre(u32 *y, u32 n, double q) {
    qsort(y, n, sizeof *y, by_value);
    double middle = y[(u32)((n - 1) * q)], sum = 0, kept = 0;
    for (u32 i = 0; (grain > 4 || coarse) && i < n; i++)
        if (fabs(y[i] - middle) < 1.5 * grain) sum += y[i], kept++;
    return kept ? sum / kept : middle;
}
static double seconds(void), deadline = 1e30;
/* The q-quantile of 501 timings of a statement. */
#define QUANTILE(q, statement) ({                                         \
    static u32 y[501];                                                   \
    do {                                                                 \
        while (!right()) if (seconds() > deadline) die("no such core");   \
        for (int i_ = 0; i_ < 501; i_++) { phase(); u64 t_ = ticks(); statement; y[i_] = (u32)(ticks() - t_); } \
    } while (!right());                                                  \
    centre(y, 501, q); })
/* Intervals of many lengths: the widest gap between their readings. */
static double grain_of_counter(void) {
    enum { N = 20000 };
    static u32 y[N];
    u32 widest = 1;
    for (int i = 0; i < N; i++) {
        u64 t = ticks();
        for (volatile int n = i % 397; n > 0; n--) {}
        y[i] = (u32)(ticks() - t);
    }
    qsort(y, N, sizeof *y, by_value);
    for (int i = N / 10; i < N / 2; i++) widest = y[i + 1] - y[i] > widest ? y[i + 1] - y[i] : widest;
    return widest;
}

static double seconds(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + 1e-9 * t.tv_nsec;
}

/* Whether the processor executes the operation (CPUID may be masked): tries it in a child. */
static int runs(const struct ct_op *op) {
    int status, pid;
    fflush(stdout);
    if ((pid = fork()) < 0) die("fork");
    if (!pid) {
        size_t n = (inputs_len(op, NULL) + work_len(op) + op->out_len + 63) & ~(size_t)63;
        u8 *in = memset(aligned_alloc(64, 4 * n), 0, 4 * n);
        prepare(op, in + n, in + 2 * n, in);
        op->run(op, in + 3 * n, in + n);
        _exit(0);
    }
    wait(&status);
    if (status) fprintf(stderr, "%s %s does not run here\n", op->set, op->name);
    if (status && !(WIFSIGNALED(status) && WTERMSIG(status) == SIGILL)) die("the adapter fails on inputs of zeros");
    return !status;
}

/* Cycles by which a slow step is slower: the quietest of twenty turns. */
static double step_of(void (*delay)(u64), double stamp) {
    double fast = 1e30, slow = 1e30, base = 1e30;
    if (coarse) { /* the clock and the core may change between turns: the median turn */
        u32 y[21];
        for (int i = 0; i < 21; i++) {
            set_groups(0), fast = QUANTILE(0.5, delay(8));
            set_groups(15), slow = QUANTILE(0.5, delay(8));
            y[i] = (u32)fmax(0, 1e6 + 1e3 * (slow - fast) / (8 * 85) * CHAIN_CYCLES / (QUANTILE(0.5, chain()) - stamp));
        }
        qsort(y, 21, sizeof *y, by_value);
        return (y[10] - 1e6) / 1e3;
    }
    for (int i = 0; i < 20; i++) {
        set_groups(0);
        fast = fmin(fast, QUANTILE(0.25, delay(8)));
        set_groups(15);
        slow = fmin(slow, QUANTILE(0.25, delay(8)));
        base = fmin(base, QUANTILE(0.25, chain()) - stamp);
    }
    return (slow - fast) / (8 * 85) * CHAIN_CYCLES / base;
}

static volatile u64 zeros[128];
static u64 marked;
__attribute__((visibility("default"), used)) void ct_mark(void) { marked = ticks(); }
__attribute__((visibility("default"), used)) void ct_public(void *p, size_t n) { (void)p, (void)n; }

int main(int argc, char **argv) {
    double secs = 10;
    u64 most = 4000000, least = 0, seed = 1;
    int cpu = -1, ssbd = 0, nops = 180, constant = 0, dit = 0, again = 0, probing = 1, stores = 1, all = 0, c;
    unsigned mxcsr = 0x1f80;
    while ((c = getopt(argc, argv, "s:n:l:r:c:bm:w:x:tdapuq:k:z:")) != -1) switch (c) {
        case 's': secs = atof(optarg); break;
        case 'n': most = strtoull(optarg, 0, 0); break;
        case 'l': least = strtoull(optarg, 0, 0); break;
        case 'r': seed = strtoull(optarg, 0, 0); break;
        case 'c': cpu = atoi(optarg); break;
        case 'b': ssbd = 1; break;
        case 'm': mxcsr = strtoul(optarg, 0, 16); break;
        case 'w': nops = atoi(optarg); break;
        case 'x': again = atoi(optarg); break;
        case 't': constant = 1; break;
        case 'a': constant = aperf = 1; break;
        case 'd': dit = 1; break;
        case 'p': probing = 0; break;
        case 'u': all = 1; break;
#ifdef __x86_64__
        case 'z': if ((stores = atoi(optarg)) < 1 || stores > 128) die("-z is 1 to 128"); break;
        case 'q': train_at(optarg); break;
#endif
#ifdef __APPLE__
        case 'k': kind = *optarg, top = atof(optarg + 1); break;
#endif
        default: die("unknown option");
    }
    argv += optind, argc -= optind;
#ifdef __APPLE__
    if (kind && top == 0) { /* the upper quartile of many readings */
        static u32 w[20000];
        pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
        for (int i = 0; i < 20000; i++) w[i] = (u32)(100 * width());
        qsort(w, 20000, sizeof *w, by_value);
        return printf("%.2f\n", w[15000] / 100.0) < 0;
    }
#endif
    if (argc != 1 && argc != 5) die("usage: see the head of sample.c");
    for (char *p = argv[0]; (p = strchr(p, '@'));) *p = (char)('0' + seed % 8);
    const struct ct_lib *lib = load(argv[0]);
    for (const struct ct_op *o = lib->ops; argc == 1 && o < lib->ops + lib->n_ops; o++)
        if (runs(o)) printf(all ? "%s %s %s %s %u\n" : "%s %s %s %s\n", lib->name, o->set, o->name, o->inputs, o->flags);
        else if (all) printf("%s %s %s - 0\n", lib->name, o->set, o->name);
    if (argc == 1) return 0;
    const struct ct_op *op = find(lib, argv[1], argv[2]);
    if (nops != 180 && nops != 400) die("-w is 180 or 400");
    void (*probe)(void) = !probing ? no_probe : nops == 400 ? probe400 : probe180;
#ifdef __APPLE__
    int bypass_off = 0;
    (void)cpu, (void)ssbd;
    pthread_set_qos_class_self_np(kind == 'N' ? QOS_CLASS_UTILITY : QOS_CLASS_USER_INTERACTIVE, 0);
#else
    if (cpu >= 0) {
        cpu_set_t set;
        CPU_ZERO(&set);
        CPU_SET(cpu, &set);
        if (sched_setaffinity(0, sizeof set, &set)) die("cannot pin");
    }
    if (ssbd && prctl(PR_SET_SPECULATION_CTRL, PR_SPEC_STORE_BYPASS, PR_SPEC_DISABLE, 0, 0)) die("cannot set SSBD");
    int ssb = prctl(PR_GET_SPECULATION_CTRL, PR_SPEC_STORE_BYPASS, 0, 0, 0);
    int bypass_off = ssb >= 0 && (ssb & (PR_SPEC_DISABLE | PR_SPEC_FORCE_DISABLE)) != 0;
#endif
#if defined(__aarch64__)
    if (dit && !set_dit(1)) die("cannot set DIT"); /* (a core without DIT faults here) */
#else
    if (dit) die("DIT is AArch64's");
#endif
    state[0] = seed * 0x9e3779b97f4a7c15 + 1, state[1] = 77;
    for (int i = 0; i < 32; i++) rnd();

    /* Records: 8 bytes of head (u32 label, u32 delay byte), then what run reads. */
    u32 n;
    u8 *table = read_table(argv[3], op, &n);
    if (n < 2 || n > 65535) die("bad table");
    size_t raw = 1 + inputs_len(op, NULL), len = work_len(op), size = (8 + len + 63) & ~(size_t)63;
    u8 *records = calloc(n, size), *dealt = aligned_alloc(4096, (n * size + 8191) & ~(size_t)4095);
    u8 *secret = malloc(len + 64), *page = aligned_alloc(4096, (len + op->out_len + 16383) & ~(size_t)4095);
    /* The places of the buffers within their pages differ from process to process. */
    u8 *work = page + (rnd() % 4096 & (op->prepare ? ~63u : ~7u));
    u8 *out = (u8 *)(((uintptr_t)work + len + 127 + rnd() % 4096) & ~(uintptr_t)63);
    /* Records carry random labels: their numbers, which tell the class, are not touched between calls. */
    u32 *label = malloc(4 * n), *number = malloc(4 * n);
    for (u32 i = 0; i < n; i++) label[i] = i;
    shuffle(label, n);
    for (u32 i = 0; i < n; i++) number[label[i]] = i;
    int32_t *status = malloc(4 * n);
    u64 *hash = malloc(8 * n);
    for (u32 i = 0; i < n; i++) {
        memset(work + len, 0xa5, 64);
        prepare(op, work, secret, table + i * raw + 1);
        for (int j = 0; j < 64; j++) if (work[len + j] != 0xa5) die("prepare writes more than work_len bytes");
        u32 h[2] = {label[i], table[i * raw]};
        memcpy(records + i * size, h, 8);
        memcpy(records + i * size + 8, work, len);
    }
    for (u32 i = n; i--;) { /* from the copies, as in the timed calls; the calibration uses the first record, a random one */
        memcpy(work, records + i * size + 8, len);
        memset(out, 0, op->out_len);
        status[i] = op->run(op, out, work);
        hash[i] = 0xcbf29ce484222325;
        for (size_t j = 0; j < op->out_len; j++) hash[i] = (hash[i] ^ out[j]) * 0x100000001b3;
    }
    free(table), free(secret);
    u32 distinct = 0; /* among the first 128 records */
    for (u32 i = 0, j; i < 128 && i < n; i++) {
        for (j = 0; j < i && memcmp(records + i * size + 8, records + j * size + 8, len);) j++;
        distinct += j == i;
    }

    /* Calibration: cost of the time stamps, cycles per tick, cycles per step. */
    if (!constant) open_counter();
    for (double t = seconds(); seconds() - t < 0.2;) op->run(op, out, work);
    if (!counter && !aperf) grain = grain_of_counter();
    deadline = seconds() + 3 * secs + 20;
    double stamp = 1e30;
    for (int i = 0; i < 20; i++) stamp = fmin(stamp, QUANTILE(0.25, (void)0));
    double ratio = CHAIN_CYCLES / (QUANTILE(0.1, chain()) - stamp);
    double call = (QUANTILE(0.05, op->run(op, out, work)) - stamp) * ratio;
    if (marked) {
        u64 t0 = ticks();
        op->run(op, out, work);
        u64 t1 = ticks();
        call *= (double)(t1 - marked) / (double)(t1 - t0);
    }
    for (u8 *p = steps.lines; p <= steps.lines + 60; p += 60) memcpy(p, &p, 8);
    void (*delay)(u64) = divisions;
    double step = step_of(delay, stamp);
    if (step < 0.5) step = step_of(delay = loads, stamp);
    if (step < 0.5) step = step_of(delay = integers, stamp);
    if (step < 0.5) longer = 1ul << 40, step = step_of(delay, stamp);
    u64 unit = (u64)fmax(1, call / 20000 / fmax(step, 1) + 0.5); /* a step is about 1/20000 of a long call */
    set_delay(0, 0);
    double extra = (QUANTILE(0.1, delay(unit)) - stamp) * ratio; /* what the steps add to every call */

    u32 *time = malloc(4 * most), *place = malloc(4 * n), *order = malloc(4 * n), chains[4096] = {0}, n_chains = 0;
    u16 *probed = malloc(2 * most), *record = malloc(2 * most);
    if (!time || !probed || !record) die("no memory");
    memset(time, 1, 4 * most), memset(probed, 1, 2 * most), memset(record, 1, 2 * most);
    for (u32 i = 0; i < n; i++) place[i] = order[i] = i;

    u64 calls = 0, start = ticks();
    double begin = seconds(), end = begin + secs;
    u8 *base = dealt;
    for (u64 sweep = 0; calls + 2 * n <= most && (seconds() < end || (calls < least && !kind)); sweep++) {
        if (sweep % 4 == 0) {
            shuffle(place, n);
            base = dealt + rnd() % 64 * 64;
            /* place by place: record by record, the last classes of the table would be the freshest in the cache */
            for (u32 i = 0; i < n; i++) memcpy(base + i * size, records + place[i] * size, size);
        }
        while (!right() && seconds() < end) {}
        u64 t0 = ticks(), mark = calls;
        chain();
        chains[n_chains++ % 4096] = (u32)(ticks() - t0);
        shuffle(order, n);
        for (u32 i = 0; i < 2 * n; i++) {
            if (kind && i % 16 == 0) { /* calls since the last look are dropped if the thread has moved */
                if (!right()) for (calls = mark; !right() && seconds() < end;) {}
                mark = calls;
            }
            const u8 *r = base + order[i / 2] * size;
            u32 h[2];
            memcpy(h, r, 8);
            memcpy(work, r + 8, len);
            set_delay(h[1], rnd() >> 32);
            record[calls] = (u16)h[0];
            _mm_setcsr(mxcsr);
            for (int j = i & 1 ? again : 0; j > 0; j--) op->run(op, out, work);
            phase();
            train();
            u64 a = ticks();
            probe();
            for (u64 j = seed % stores; j > 0; j--) zeros[j] = 0;
            u64 b = ticks();
            op->run(op, out, work);
            delay(unit);
            u64 e = ticks();
            probed[calls] = b - a > 65535 ? 65535 : (u16)(b - a);
            if (marked > b) b = marked;
            time[calls++] = e - b > 0xffffffff ? 0xffffffff : (u32)(e - b);
        }
    }
    double hz = (ticks() - start) / (seconds() - begin);
    _mm_setcsr(0x1f80);
    if (n_chains > 4096) n_chains = 4096;
    ratio = CHAIN_CYCLES / (centre(chains, n_chains ? n_chains : 1, coarse ? 0.5 : 0.25) - stamp);

    FILE *f = fopen(argv[4], "wb");
    if (!f) die("cannot write");
    fprintf(f, "{\"lib\":\"%s\",\"set\":\"%s\",\"op\":\"%s\",\"out\":%zu,\"varies\":%d,\"distinct\":%u,\"records\":%u,\"calls\":%llu,"
               "\"seed\":%llu,\"cpu\":%d,\"ssbd\":%d,\"dit\":%d,\"mxcsr\":%u,\"nops\":%d,\"ticks_per_second\":%.0f,\"stamp\":%.1f,\"grain\":%.0f,"
               "\"cycles_per_tick\":%.5f,\"call\":%.0f,\"extra\":%.0f,\"step\":%.3f,\"unit\":%llu,\"delay\":\"%s\",\"counter\":\"%s\"}\n",
            lib->name, op->set, op->name, op->out_len, op->flags & CT_VARIES, distinct, n, (unsigned long long)calls, (unsigned long long)seed, cpu,
            bypass_off, dit, mxcsr, nops, hz, stamp, grain, ratio, call, extra, step,
            (unsigned long long)unit, delay == loads ? "loads" : delay == divisions ? "divisions" : "integers", counter ? "core cycles" : aperf ? "all cycles" : "constant rate");
    for (u64 i = 0; i < calls; i++) record[i] = (u16)number[record[i]];
    fwrite(status, 4, n, f), fwrite(hash, 8, n, f);
    fwrite(time, 4, calls, f), fwrite(probed, 2, calls, f), fwrite(record, 2, calls, f);
    return fclose(f) != 0;
}
