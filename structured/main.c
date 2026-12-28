// The native clients use the same libcurl request and UTF-8 validation.
// Only the counter varies between the C, Rust and Blood executables.
#include "vela.h"
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

vx_result vx_http_queue(const char *, const char *, const char *, const char *,
                        const char *, const char *, const char *, const char *);
vx_result vx_http_wait(const char *);
uint64_t vx_http_status_code(const char *);
const char *vx_http_response_headers(const char *);
const char *vx_http_response_body(const char *);
vx_result vx_http_find_header(const char *, const char *);

#if defined(BLOOD_CLIENT)
#include "httpbench.h"
#elif defined(RUST_CLIENT)
uint64_t count_lines(const uint8_t *, size_t);
#else
static uint64_t count_lines(const uint8_t *bytes, size_t length) {
    uint64_t count = 0;
    for (size_t i = 0; i < length; ++i) count += bytes[i] == '\n';
    return count + (length && bytes[length - 1] != '\n');
}
#endif

static void release_result(vx_result result) {
    vx_release(result.value);
    vx_release(result.error);
}

// The runtime expects Vela strings with a length prefix, including for
// empty arguments. queue copies the inputs before returning a request id.
static vx_result send_request(const char *url) {
    const char *args[] = { "PATCH", url, "X-Report: lines", "{\"island\":\"São Miguel\"}", "json", "" };
    vx_result words[6];
    for (size_t i = 0; i < 6; i++) {
        words[i] = vx_ok(args[i], strlen(args[i]));
        if (*words[i].error) {
            for (size_t j = 0; j < i; ++j) release_result(words[j]);
            return words[i];
        }
    }
    const char *empty = words[5].value;
    vx_result id = vx_http_queue(words[0].value, words[1].value, words[2].value,
                                 words[3].value, words[4].value, empty, empty, empty);
    for (size_t i = 0; i < 6; ++i) release_result(words[i]);
    if (*id.error) return id;
    vx_result reply = vx_http_wait(id.value);
    release_result(id);
    return reply;
}

int main(int argc, char **argv) {
    if (argc != 2 || !*argv[1]) {
        fprintf(stderr, "usage: httpbench URL\n");
        return 1;
    }
    vx_result reply = send_request(argv[1]);
    if (*reply.error) {
        fprintf(stderr, "%s\n", reply.error);
        release_result(reply);
        return 1;
    }
    uint64_t code = vx_http_status_code(reply.value);
    const char *headers = vx_http_response_headers(reply.value);
    const char *data = vx_http_response_body(reply.value);
    vx_result name = vx_ok("X-Batch", 7);
    vx_result batch = vx_http_find_header(headers, name.value);
    int status = 1;
    if (*batch.error) {
        fprintf(stderr, "%s\n", batch.error);
    } else {
        size_t length = vx_len(data);
        uint64_t lines = count_lines((const uint8_t *)data, length);
#if defined(BLOOD_CLIENT)
        if (blood_last_trap_code() != 0) {
            fprintf(stderr, "Blood counter trapped\n");
            goto release;
        }
#endif
        printf("status %" PRIu64 "\nbatch %s\nbytes %zu\nlines %" PRIu64 "\n",
               code, batch.value, length, lines);
        status = 0;
    }
#if defined(BLOOD_CLIENT)
release:
#endif
    release_result(batch);
    release_result(name);
    vx_release(data);
    vx_release(headers);
    release_result(reply);
    return status;
}
