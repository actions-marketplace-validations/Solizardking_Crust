/* Crust Net P0 local transport adapter (C, OpenSSL libssl).
 *
 * Connects ONLY to https://127.0.0.1:<port><fixture-path> over TLS 1.3 and
 * HTTP/1.1, with certificate chain AND IP-address verification enabled
 * against a caller-supplied local test CA. It never disables verification,
 * never follows redirects, never uses proxies, never sends custom headers,
 * cookies or credentials, and never contacts a non-loopback address.
 *
 * Output: one JSON object on stdout with response metadata and byte counts,
 * which the Python driver feeds into the Crust accounting functions.
 *
 * usage: crust_net_adapter --port P --path /health --cafile CA.pem
 *          --max-body N --timeout-ms T [--cancel-after-ms C] [--max-requests M]
 */
#define _POSIX_C_SOURCE 200809L
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <openssl/err.h>
#include <openssl/sha.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <fcntl.h>
#include <stdio.h>
#include <strings.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define MAX_BODY_CAP (64u * 1024u * 1024u)
#define HARD_READ_CAP (MAX_BODY_CAP + 1u)
#define HEADER_CAP 16384u

static const char *ALLOWED_PATHS[] = {"/health", "/empty", "/small.json",
                                      "/max.bin", "/over.bin", "/slow", NULL};

/* transport outcome codes (adapter level, distinct from Crust result codes) */
enum {
    T_OK = 0,
    T_USAGE = 2,
    T_CONNECT = 3,
    T_TLS_VERIFY_FAILED = 4,
    T_TLS_OTHER = 5,
    T_TIMEOUT = 6,
    T_CANCELED = 7,
    T_PROTOCOL = 8,
    T_OVER_LIMIT = 9
};

static long long now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000000LL + ts.tv_nsec / 1000;
}

static void json_str(const char *s) {
    putchar('"');
    for (; s && *s; s++) {
        unsigned char ch = (unsigned char)*s;
        if (ch == '"' || ch == '\\') { putchar('\\'); putchar(ch); }
        else if (ch < 0x20) printf("\\u%04x", ch);
        else putchar(ch);
    }
    putchar('"');
}

struct result {
    int transport;
    const char *detail;
    long verify_result;
    const char *tls_version;
    const char *tls_cipher;
    char alpn[16];
    char http_version[16];
    int status;
    int has_content_length;
    unsigned long long content_length;
    unsigned long long body_bytes;
    int body_overflowed;
    int over_limit;
    char body_sha[65];
    long long elapsed_us;
};

static void emit(const struct result *r, const char *path, unsigned port) {
    printf("{\"adapter\":\"crust-net-p0-openssl-c\",\"host\":\"127.0.0.1\",\"port\":%u,\"path\":", port);
    json_str(path);
    printf(",\"transport_code\":%d,\"detail\":", r->transport);
    json_str(r->detail ? r->detail : "");
    printf(",\"verify_result\":%ld,\"verify_result_text\":", r->verify_result);
    json_str(X509_verify_cert_error_string(r->verify_result));
    printf(",\"tls_version\":");
    json_str(r->tls_version ? r->tls_version : "");
    printf(",\"tls_cipher\":");
    json_str(r->tls_cipher ? r->tls_cipher : "");
    printf(",\"alpn\":");
    json_str(r->alpn);
    printf(",\"http_version\":");
    json_str(r->http_version);
    printf(",\"status\":%d,\"has_content_length\":%s,\"content_length\":%llu",
           r->status, r->has_content_length ? "true" : "false", r->content_length);
    printf(",\"body_bytes\":%llu,\"body_sha256\":\"%s\",\"body_overflowed\":%s,\"over_limit\":%s,\"elapsed_us\":%lld}\n",
           r->body_bytes, r->body_sha, r->body_overflowed ? "true" : "false",
           r->over_limit ? "true" : "false", r->elapsed_us);
}

static int parse_ulong(const char *s, unsigned long long max, unsigned long long *out) {
    if (!s || !*s) return 0;
    for (const char *p = s; *p; p++) if (*p < '0' || *p > '9') return 0;
    errno = 0;
    unsigned long long v = strtoull(s, NULL, 10);
    if (errno || v > max) return 0;
    *out = v;
    return 1;
}

static int path_allowed(const char *p) {
    for (int i = 0; ALLOWED_PATHS[i]; i++)
        if (strcmp(p, ALLOWED_PATHS[i]) == 0) return 1;
    return 0;
}

/* Wait for socket readability/writability bounded by the deadline.
 * Returns 1 ready, 0 timeout, -1 error. */
static int wait_fd(int fd, int want_write, long long deadline_us) {
    for (;;) {
        long long left = deadline_us - now_us();
        if (left <= 0) return 0;
        fd_set rs, ws;
        FD_ZERO(&rs); FD_ZERO(&ws);
        if (want_write) FD_SET(fd, &ws); else FD_SET(fd, &rs);
        struct timeval tv = { .tv_sec = left / 1000000, .tv_usec = left % 1000000 };
        int rc = select(fd + 1, &rs, &ws, NULL, &tv);
        if (rc > 0) return 1;
        if (rc == 0) return 0;
        if (errno != EINTR) return -1;
    }
}

int main(int argc, char **argv) {
    unsigned long long port = 0, max_body = 0, timeout_ms = 0, cancel_after_ms = 0;
    const char *path = NULL, *cafile = NULL;
    int have_cancel = 0;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (i + 1 >= argc) { fprintf(stderr, "missing value for %s\n", a); return T_USAGE; }
        const char *v = argv[++i];
        if (!strcmp(a, "--port")) { if (!parse_ulong(v, 65535, &port) || port == 0) { fprintf(stderr, "bad port\n"); return T_USAGE; } }
        else if (!strcmp(a, "--path")) path = v;
        else if (!strcmp(a, "--cafile")) cafile = v;
        else if (!strcmp(a, "--max-body")) { if (!parse_ulong(v, MAX_BODY_CAP, &max_body)) { fprintf(stderr, "bad max-body\n"); return T_USAGE; } }
        else if (!strcmp(a, "--timeout-ms")) { if (!parse_ulong(v, 600000, &timeout_ms) || timeout_ms == 0) { fprintf(stderr, "bad timeout\n"); return T_USAGE; } }
        else if (!strcmp(a, "--cancel-after-ms")) { if (!parse_ulong(v, 600000, &cancel_after_ms)) { fprintf(stderr, "bad cancel\n"); return T_USAGE; } have_cancel = 1; }
        else { fprintf(stderr, "unknown option %s (hosts, proxies, headers and credentials are not accepted)\n", a); return T_USAGE; }
    }
    if (!port || !path || !cafile || !timeout_ms) { fprintf(stderr, "usage: --port P --path /health --cafile CA --max-body N --timeout-ms T [--cancel-after-ms C]\n"); return T_USAGE; }
    if (!path_allowed(path)) { fprintf(stderr, "path not in fixed fixture list\n"); return T_USAGE; }

    struct result r;
    memset(&r, 0, sizeof r);
    r.verify_result = -1;
    long long start = now_us();
    long long deadline = start + (long long)timeout_ms * 1000;
    long long cancel_at = have_cancel ? start + (long long)cancel_after_ms * 1000 : 0;
    if (have_cancel && cancel_at < deadline) deadline = cancel_at;
#define TIMED_OUT_CODE() ((have_cancel && cancel_at <= start + (long long)timeout_ms * 1000) ? T_CANCELED : T_TIMEOUT)

    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) { fprintf(stderr, "SSL_CTX_new failed\n"); return T_TLS_OTHER; }
    /* Pin TLS 1.3 exactly: no downgrade to TLS 1.2 or earlier. */
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION) ||
        !SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION)) {
        fprintf(stderr, "cannot pin TLS 1.3\n"); return T_TLS_OTHER;
    }
    /* Certificate verification is ALWAYS on. */
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    if (SSL_CTX_load_verify_locations(ctx, cafile, NULL) != 1) {
        fprintf(stderr, "cannot load CA file\n"); return T_USAGE;
    }
    static const unsigned char alpn[] = {8, 'h', 't', 't', 'p', '/', '1', '.', '1'};
    SSL_CTX_set_alpn_protos(ctx, alpn, sizeof alpn);

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in sa;
    memset(&sa, 0, sizeof sa);
    sa.sin_family = AF_INET;
    sa.sin_port = htons((unsigned short)port);
    inet_pton(AF_INET, "127.0.0.1", &sa.sin_addr); /* fixed loopback literal */
    if (fd >= 0) fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    int crc = fd < 0 ? -1 : connect(fd, (struct sockaddr *)&sa, sizeof sa);
    if (crc != 0 && errno == EINPROGRESS) {
        int w = wait_fd(fd, 1, deadline);
        int soerr = 0; socklen_t sl = sizeof soerr;
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &soerr, &sl);
        crc = (w == 1 && soerr == 0) ? 0 : -1;
    }
    if (crc != 0) {
        r.transport = T_CONNECT; r.detail = "connect failed";
        r.elapsed_us = now_us() - start; emit(&r, path, (unsigned)port); return r.transport;
    }

    SSL *ssl = SSL_new(ctx);
    SSL_set_fd(ssl, fd);
    /* Bind verification to the IP identity 127.0.0.1 (SAN iPAddress). */
    X509_VERIFY_PARAM *vp = SSL_get0_param(ssl);
    X509_VERIFY_PARAM_set_hostflags(vp, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
    if (X509_VERIFY_PARAM_set1_ip_asc(vp, "127.0.0.1") != 1) { fprintf(stderr, "ip check setup failed\n"); return T_TLS_OTHER; }
    SSL_set_tlsext_host_name(ssl, "localhost");

    int rc;
    for (;;) {
        rc = SSL_connect(ssl);
        if (rc == 1) break;
        int herr = SSL_get_error(ssl, rc);
        if (herr == SSL_ERROR_WANT_READ || herr == SSL_ERROR_WANT_WRITE) {
            int w = wait_fd(fd, herr == SSL_ERROR_WANT_WRITE, deadline);
            if (w == 1) continue;
        }
        break;
    }
    r.verify_result = SSL_get_verify_result(ssl);
    if (rc != 1) {
        int err = SSL_get_error(ssl, rc);
        if (r.verify_result != X509_V_OK) { r.transport = T_TLS_VERIFY_FAILED; r.detail = "certificate verification failed"; }
        else if (err == SSL_ERROR_WANT_READ || err == SSL_ERROR_WANT_WRITE) { r.transport = TIMED_OUT_CODE(); r.detail = "handshake incomplete"; }
        else { r.transport = T_TLS_OTHER; r.detail = "TLS handshake failed"; }
        r.tls_version = SSL_get_version(ssl);
        r.elapsed_us = now_us() - start; emit(&r, path, (unsigned)port);
        SSL_free(ssl); close(fd); SSL_CTX_free(ctx); return r.transport;
    }
    r.tls_version = SSL_get_version(ssl);
    r.tls_cipher = SSL_get_cipher_name(ssl);
    const unsigned char *alpn_out = NULL; unsigned int alpn_len = 0;
    SSL_get0_alpn_selected(ssl, &alpn_out, &alpn_len);
    if (alpn_out && alpn_len < sizeof r.alpn) memcpy(r.alpn, alpn_out, alpn_len);
    if (strcmp(r.tls_version, "TLSv1.3") != 0) {
        r.transport = T_PROTOCOL; r.detail = "negotiated TLS version is not TLSv1.3";
        r.elapsed_us = now_us() - start; emit(&r, path, (unsigned)port); return r.transport;
    }

    char req[256];
    int req_len = snprintf(req, sizeof req,
        "GET %s HTTP/1.1\r\nHost: 127.0.0.1:%u\r\nConnection: close\r\n\r\n", path, (unsigned)port);
    int sent = 0;
    while (sent < req_len) {
        int n = SSL_write(ssl, req + sent, req_len - sent);
        if (n <= 0) {
            int werr = SSL_get_error(ssl, n);
            if (werr == SSL_ERROR_WANT_READ || werr == SSL_ERROR_WANT_WRITE) {
                if (wait_fd(fd, werr == SSL_ERROR_WANT_WRITE, deadline) == 1) continue;
                r.transport = TIMED_OUT_CODE(); r.detail = "deadline reached during write";
                r.elapsed_us = now_us() - start; emit(&r, path, (unsigned)port); return r.transport;
            }
        }
        if (n <= 0) { r.transport = T_TLS_OTHER; r.detail = "write failed"; r.elapsed_us = now_us() - start; emit(&r, path, (unsigned)port); return r.transport; }
        sent += n;
    }

    unsigned char *buf = malloc(HEADER_CAP + HARD_READ_CAP + 1);
    size_t total = 0, header_end = 0;
    int eof = 0;
    size_t body_limit_read = (size_t)max_body + 1; /* read at most max+1 body bytes */
    for (;;) {
        if (have_cancel && now_us() >= cancel_at) { r.transport = T_CANCELED; r.detail = "canceled by caller"; goto done; }
        size_t want_total;
        if (!header_end) want_total = HEADER_CAP;
        else want_total = header_end + body_limit_read;
        if (total >= want_total) break;
        int n = SSL_read(ssl, buf + total, (int)(want_total - total));
        if (n > 0) {
            total += (size_t)n;
            if (!header_end) {
                for (size_t i = 3; i < total; i++)
                    if (buf[i-3] == '\r' && buf[i-2] == '\n' && buf[i-1] == '\r' && buf[i] == '\n') { header_end = i + 1; break; }
                if (!header_end && total >= HEADER_CAP) { r.transport = T_PROTOCOL; r.detail = "header too large"; goto done; }
            }
            continue;
        }
        int err = SSL_get_error(ssl, n);
        if (err == SSL_ERROR_ZERO_RETURN || (err == SSL_ERROR_SYSCALL && n == 0)) { eof = 1; break; }
        /* TLS 1.3 peers may close TCP without close_notify. Treat that as EOF
         * only when the declared Content-Length has been fully received. */
        if (ERR_GET_REASON(ERR_peek_last_error()) == SSL_R_UNEXPECTED_EOF_WHILE_READING && header_end) {
            const unsigned char *b = buf;
            size_t hl = header_end;
            /* find Content-Length quickly: trust parsed value only after header parse,
               so re-scan the header bytes here. */
            unsigned long long cl = 0; int has = 0;
            for (size_t i = 0; i + 16 < hl; i++) {
                if ((b[i] == '\n') && !strncasecmp((const char *)b + i + 1, "Content-Length:", 15)) {
                    size_t j = i + 16;
                    while (j < hl && b[j] == ' ') j++;
                    while (j < hl && b[j] >= '0' && b[j] <= '9') { cl = cl * 10 + (unsigned)(b[j] - '0'); j++; has = 1; }
                    break;
                }
            }
            if (has && total - header_end >= cl) { eof = 1; break; }
            if (has && cl > max_body && total - header_end > max_body) { eof = 1; break; }
        }
        if (err == SSL_ERROR_WANT_READ || err == SSL_ERROR_WANT_WRITE) {
            int w = wait_fd(fd, err == SSL_ERROR_WANT_WRITE, deadline);
            if (w == 1) continue;
            r.transport = TIMED_OUT_CODE(); r.detail = w == 0 ? "deadline reached" : "select error";
            goto done;
        }
        r.transport = T_TLS_OTHER; r.detail = "read error"; goto done;
    }
    (void)eof;
    if (!header_end) { r.transport = T_PROTOCOL; r.detail = "no complete header"; goto done; }
    /* Do not NUL-terminate in place: that would overwrite the first body byte. */
    {
        char *hdr = (char *)buf;
        if (strncmp(hdr, "HTTP/1.1 ", 9) != 0) { r.transport = T_PROTOCOL; r.detail = "status line is not HTTP/1.1"; goto done; }
        memcpy(r.http_version, "HTTP/1.1", 8);
        if (hdr[9] < '0' || hdr[9] > '9' || hdr[10] < '0' || hdr[10] > '9' || hdr[11] < '0' || hdr[11] > '9') { r.transport = T_PROTOCOL; r.detail = "bad status code"; goto done; }
        r.status = (hdr[9]-'0')*100 + (hdr[10]-'0')*10 + (hdr[11]-'0');
        /* Scan headers for Content-Length; reject Transfer-Encoding (not in P0 fixtures). */
        char *hend = hdr + header_end;
        char *line = hdr;
        while (line && line + 2 < hend) {
            line = memchr(line, '\n', (size_t)(hend - line));
            if (!line) break;
            line += 1;
            if (line + 1 >= hend) break;
            if (!strncasecmp(line, "Content-Length:", 15)) {
                char *v = line + 15;
                while (*v == ' ') v++;
                char tmp[32]; size_t k = 0;
                while (v[k] >= '0' && v[k] <= '9' && k < sizeof tmp - 1) { tmp[k] = v[k]; k++; }
                tmp[k] = 0;
                unsigned long long cl;
                if (k == 0 || !parse_ulong(tmp, ~0ULL, &cl)) { r.transport = T_PROTOCOL; r.detail = "bad Content-Length"; goto done; }
                r.has_content_length = 1; r.content_length = cl;
            } else if (!strncasecmp(line, "Transfer-Encoding:", 18)) {
                r.transport = T_PROTOCOL; r.detail = "Transfer-Encoding unsupported in P0"; goto done;
            }
        }
    }
    {
        unsigned long long body = (unsigned long long)(total - header_end);
        r.body_bytes = body;
        if (r.has_content_length && r.content_length > max_body) r.over_limit = 1;
        if (body > max_body) r.over_limit = 1;
        if (!r.over_limit) {
            unsigned char md[SHA256_DIGEST_LENGTH];
            SHA256(buf + header_end, (size_t)body, md);
            for (int i = 0; i < SHA256_DIGEST_LENGTH; i++) sprintf(r.body_sha + 2 * i, "%02x", md[i]);
        }
        r.transport = r.over_limit ? T_OVER_LIMIT : T_OK;
        r.detail = r.over_limit ? "response exceeds max body bytes" : "ok";
    }
done:
    r.elapsed_us = now_us() - start;
    emit(&r, path, (unsigned)port);
    SSL_shutdown(ssl);
    SSL_free(ssl); close(fd); SSL_CTX_free(ctx); free(buf);
    return r.transport;
}
