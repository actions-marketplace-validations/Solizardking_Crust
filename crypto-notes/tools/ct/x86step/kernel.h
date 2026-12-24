/* kernel.h: the system calls of x86-64, for ../armstep/base.h.  They leave the vector registers as they are. */
static i64 kernel(i64 n, u64 a, u64 b, u64 c, u64 d, u64 e, u64 f) {
    register u64 r10 __asm__("r10") = d, r8 __asm__("r8") = e, r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "+a"(n) : "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return n;
}
#define own kernel
enum { READ = 0, WRITE = 1, CLOSE = 3, LSEEK = 8, MMAP = 9, MPROTECT = 10, SIGACTION = 13, SIGMASK = 14, SIGRETURN = 15, PREAD = 17, GETPID = 39, CLONE = 56, FORK = 57, VFORK = 58,
       EXECVE = 59, EXIT = 60, WAIT4 = 61, KILL = 62, FCNTL = 72, PTRACE = 101, SIGALTSTACK = 131, PRCTL = 157, EXIT_GROUP = 231, OPENAT = 257, GETRANDOM = 318, CLONE3 = 435 };
