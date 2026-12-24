/* ct.h: what a library provides to be tested for leaks.
 *
 * An adapter exports ct_open.  The tools load "adapter.so" or "adapter.so:arg" and pass arg (or "") on.
 */
#ifndef CT_H
#define CT_H
#include <stddef.h>
#include <stdint.h>

#define CT_ABI 2
#define CT_VARIES 1 /* flag: the time may follow the public inputs, so single inputs are not compared and public ones never held fixed */

/* The inputs of an operation are listed with commas, in the order in which their bytes are joined:
 *
 *   Key:32         32 bytes
 *   Case:a|b|c     one byte, the number of a case that prepare builds; case 0 is the ordinary one
 *   seed=32        32 random bytes, the same in all calls of a process; no special values, even in upper case
 *
 * A name in upper case is a secret, and the tests try special values of it (inputs.py).
 * A name in lower case is public and always random (a list of cases: always case 0). */
struct ct_op {
    const char *set;    /* parameter set; this and the names below have no commas, dots or blanks */
    const char *name;
    const char *inputs; /* e.g. "Key:32,msg:64" */
    size_t out_len;     /* bytes that run writes */
    unsigned flags;
    /* Optional and not tested: turns the inputs into the work_len bytes that run reads, and sets secret[i] to 1
     * for each byte of work that is secret (secret is zero before).  If NULL, run gets the inputs as they are. */
    size_t work_len;
    void (*prepare)(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *inputs);
    /* Tested.  work is aligned to 64 bytes if prepare is given, else to 8; out to 64.
     * Returns a status, which has to be 0 for random inputs. */
    int (*run)(const struct ct_op *op, uint8_t *out, const uint8_t *work);
    const void *arg;    /* the adapter's own */
    size_t len;         /* the adapter's own */
};

struct ct_lib {
    unsigned abi; /* CT_ABI */
    const char *name;
    size_t n_ops;
    const struct ct_op *ops;
};

/* NULL if arg is not supported. */
__attribute__((visibility("default"))) const struct ct_lib *ct_open(const char *arg);

/* Provided by the tools; run may call them, from one thread at a time and in an order that does not vary. */
void ct_mark(void);                 /* the timed interval begins here */
void ct_public(void *p, size_t n);  /* these bytes may be known from here on */

#endif
