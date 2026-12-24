/* base.h: system calls, memory and output without a C library and without vector registers, which belong to the program that is stepped. */
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
typedef uint64_t u64;
typedef int64_t i64;
typedef uint32_t u32;
typedef uint8_t u8;
#define EACH_16 "0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15"
#define EACH_32 EACH_16 ",16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31"

void *memcpy(void *d, const void *s, size_t n) {
    for (size_t i = 0; i < n; i++) ((u8 *)d)[i] = ((const u8 *)s)[i];
    return d;
}
void *memset(void *d, int c, size_t n) {
    for (size_t i = 0; i < n; i++) ((u8 *)d)[i] = c;
    return d;
}
static inline int same(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return *a == *b;
}
static inline void stop(const char *why, u64 v);
static inline u64 number(const char *s) { /* decimal, or hexadecimal after 0x */
    u64 v = 0, base = s[0] == '0' && s[1] == 'x' ? 16 : 10;
    s += base / 16 * 2;
    do {
        u64 digit = *s >= '0' && *s <= '9' ? *s - '0' : (*s | 32) >= 'a' ? (*s | 32) - 'a' + 10 : 16;
        if (digit >= base || __builtin_mul_overflow(v, base, &v) || __builtin_add_overflow(v, digit, &v)) stop("not a number of 64 bits, at the character", *s);
    } while (*++s);
    return v;
}

#ifdef __x86_64__
#include "../x86step/kernel.h"
#else
static i64 kernel(i64 n, u64 a, u64 b, u64 c, u64 d, u64 e, u64 f) {
    register u64 x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d, x4 __asm__("x4") = e, x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory");
    return x0;
}
/* A system call may clear the SVE state, so calls of the tool's own save it. */
static int vl; /* bytes of an SVE vector, or 0 */
void keep_sve(u8 *), back_sve(const u8 *);
__asm__(".arch_extension sve\n.text\n"
        ".macro SVE op\n .irp i," EACH_32 "\n \\op z\\i, [x0, #\\i, mul vl]\n .endr\n addvl x0, x0, #16\n addvl x0, x0, #16\n"
        " .irp i," EACH_16 "\n \\op p\\i, [x0, #\\i, mul vl]\n .endr\n.endm\n"
        "keep_sve: SVE str\n rdffr p0.b\n str p0, [x0, #16, mul vl]\n ldr p0, [x0]\n ret\n"
        "back_sve: addvl x1, x0, #16\n addvl x1, x1, #16\n ldr p0, [x1, #16, mul vl]\n wrffr p0.b\n SVE ldr\n ret\n");
static i64 own(i64 n, u64 a, u64 b, u64 c, u64 d, u64 e, u64 f) {
    static u8 state[35 * 256] __attribute__((aligned(16)));
    if (vl) keep_sve(state);
    i64 r = kernel(n, a, b, c, d, e, f);
    if (vl) back_sve(state);
    return r;
}
enum { FCNTL = 25, OPENAT = 56, CLOSE = 57, LSEEK = 62, READ = 63, WRITE = 64, PREAD = 67, EXIT = 93, EXIT_GROUP = 94, PTRACE = 117, KILL = 129, SIGALTSTACK = 132, SIGACTION = 134, SIGMASK = 135, SIGRETURN = 139,
       PRCTL = 167, GETPID = 172, SHMAT = 196, BRK = 214, MUNMAP = 215, MADVISE = 233, CLONE = 220, EXECVE = 221, MMAP = 222, MPROTECT = 226, WAIT4 = 260, POKE = 271, GETRANDOM = 278, CLONE3 = 435 };
static void sync_code(u64 at, u64 n) { /* lines of 16 bytes are the smallest that the architecture allows */
    for (u64 a = at & ~15ull; a < at + n; a += 16) __asm__ volatile("dc cvau, %0" ::"r"(a) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (u64 a = at & ~15ull; a < at + n; a += 16) __asm__ volatile("ic ivau, %0" ::"r"(a) : "memory");
    __asm__ volatile("dsb ish\n isb" ::: "memory");
}
#endif
#define PAD(n, a, b, c, d, e, f, ...) n, (u64)(a), (u64)(b), (u64)(c), (u64)(d), (u64)(e), (u64)(f)
#define SYS(...) own(PAD(__VA_ARGS__, 0, 0, 0, 0, 0, 0))

typedef struct { int fd, n; char at[1 << 16]; } Out;
static inline void flush(Out *o) {
    for (i64 done = 0, k; done < o->n; done += k)
        if ((k = SYS(WRITE, o->fd, o->at + done, o->n - done)) <= 0) SYS(EXIT_GROUP, 98);
    o->n = 0;
}
static inline void emit(Out *o, const void *p, u64 n) {
    for (u64 i = 0; i < n; i++) {
        if (o->n == sizeof o->at) flush(o);
        o->at[o->n++] = ((const char *)p)[i];
    }
}
static inline void print(Out *o, const char *f, ...) { /* %s, and %u and %x of 64 bits */
    va_list l;
    va_start(l, f);
    for (; *f; f++) {
        if (*f != '%') { emit(o, f, 1); continue; }
        if (*++f == 's') { for (const char *s = va_arg(l, const char *); *s; s++) emit(o, s, 1); continue; }
        char digits[20], *p = digits + 20;
        u64 v = va_arg(l, u64), base = *f == 'x' ? 16 : 10;
        do *--p = "0123456789abcdef"[v % base]; while (v /= base);
        emit(o, p, digits + 20 - p);
    }
    va_end(l);
}
static inline void stop(const char *why, u64 v) {
    static Out e = {.fd = 2};
    print(&e, "%s %x\n", why, v), flush(&e), SYS(EXIT_GROUP, 99);
}
static void *map(u64 at, u64 n, int prot) { /* private, of no file, at this address, where nothing is yet */
    if ((u64)SYS(MMAP, at, n, prot, 0x104022, -1, 0) != at) stop("cannot map", at);
    return (void *)at;
}
static void *take(u64 n) { /* zeros, at addresses that the program does not get */
    static u64 next = 0x2000000000;
    n = (n + 0xffff) & ~0xffffull, next += n;
    return map(next - n, n, 3);
}
static inline int open_file(const char *name, int flags) { /* far from the descriptors that the program counts on; negative if it fails */
    i64 fd = SYS(OPENAT, -100, name, flags, 0644), high = fd < 0 ? fd : SYS(FCNTL, fd, 1030 /* F_DUPFD_CLOEXEC */, 900);
    if (fd >= 0) SYS(CLOSE, fd);
    return high;
}
static inline u8 *read_file(const char *name, u64 *size) {
    int fd = open_file(name, 0);
    if (fd < 0) return NULL;
    u64 n = SYS(LSEEK, fd, 0, 2), done = 0;
    u8 *p = take(n + 1);
    for (i64 k; done < n && (k = SYS(PREAD, fd, p + done, n - done, done)) > 0;) done += k;
    SYS(CLOSE, fd);
    return *size = done, p;
}
