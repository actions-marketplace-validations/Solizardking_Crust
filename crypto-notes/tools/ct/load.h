/* load.h: what the tools share: finding an operation, reading a table of inputs, marking the secrets. */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ct.h"

static void die(const char *what) { fprintf(stderr, "%s\n", what); exit(2); }

#ifdef CT_STATIC /* the adapter is linked in, and spec is its argument */
static const struct ct_lib *load(char *spec) {
    const struct ct_lib *lib = ct_open(spec);
#else
#include <dlfcn.h>
static const struct ct_lib *load(char *spec) {
    char *arg = strchr(spec, ':');
    if (arg) *arg++ = 0;
    void *h = dlopen(spec, RTLD_NOW | RTLD_LOCAL);
    if (!h) die(dlerror());
    const struct ct_lib *(*open)(const char *) = dlsym(h, "ct_open");
    const struct ct_lib *lib = open ? open(arg ? arg : "") : NULL;
#endif
    if (!lib || lib->abi != CT_ABI) die("adapter refused");
    for (size_t i = 0; i < lib->n_ops; i++)
        for (size_t j = 0; j < i; j++)
            if (!strcmp(lib->ops[i].set, lib->ops[j].set) && !strcmp(lib->ops[i].name, lib->ops[j].name)) die("two operations have one name");
    return lib;
}

static inline const struct ct_op *find(const struct ct_lib *lib, const char *set, const char *name) {
    for (size_t i = 0; i < lib->n_ops; i++)
        if (!strcmp(lib->ops[i].set, set) && !strcmp(lib->ops[i].name, name)) return &lib->ops[i];
    die("no such operation");
    return NULL;
}

/* The length of the inputs; if secret is given, it gets 1 for each byte of a secret input and 0 for the others. */
static inline size_t inputs_len(const struct ct_op *op, uint8_t *secret) {
    size_t at = 0;
    for (const char *p = op->inputs; *p;) {
        const char *size = p + strcspn(p, ":=");
        if (!*size++) die("bad list of inputs");
        size_t n = isdigit((unsigned char)*size) ? strtoul(size, 0, 10) : 1;
        if (secret) memset(secret + at, isupper((unsigned char)*p) != 0, n);
        at += n;
        p = size + strcspn(size, ",");
        p += *p == ',';
    }
    return at;
}
static inline size_t work_len(const struct ct_op *op) { return op->prepare ? op->work_len : inputs_len(op, NULL); }

/* What run reads, and which of its bytes are secret. */
static inline void prepare(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *inputs) {
    if (!op->prepare) {
        memcpy(work, inputs, inputs_len(op, secret));
        return;
    }
    memset(work, 0, op->work_len), memset(secret, 0, op->work_len);
    op->prepare(op, work, secret, inputs);
}

/* A table: u32 records, u32 length, then per record one delay byte (sample.c) and the inputs.  Returns the records. */
static inline uint8_t *read_table(const char *path, const struct ct_op *op, uint32_t *records) {
    uint32_t head[2];
    FILE *f = fopen(path, "rb");
    if (!f || fread(head, 4, 2, f) != 2 || head[1] != inputs_len(op, NULL)) die("bad table");
    uint8_t *t = malloc((size_t)head[0] * (1 + head[1]));
    if (fread(t, 1 + head[1], head[0], f) != head[0]) die("short table");
    fclose(f);
    *records = head[0];
    return t;
}
