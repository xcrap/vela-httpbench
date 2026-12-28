// The native clients use the same libcurl request and UTF-8 validation.
// Only the counter varies between the C, Rust and Blood executables.
#include "vela.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

vx_result vx_http_get(const char *url);

#if defined(BLOOD_CLIENT)
#include "httpbench.h"
#elif defined(RUST_CLIENT)
uint64_t count_scalars(const uint8_t *, size_t);
#else
static uint64_t count_scalars(const uint8_t *bytes, size_t length) {
    uint64_t count = 0;
    for (size_t i = 0; i < length; ++i) count += (bytes[i] & 192) != 128;
    return count;
}
#endif

int main(int argc, char **argv) {
    if (argc != 2 || !*argv[1]) {
        fprintf(stderr, "usage: httpbench URL\n");
        return 1;
    }
    vx_result body = vx_http_get(argv[1]);
    int status = 1;
    if (*body.error) {
        fprintf(stderr, "%s\n", body.error);
    } else {
        size_t length = vx_len(body.value);
        uint64_t n = count_scalars((const uint8_t *)body.value, length);
#if defined(BLOOD_CLIENT)
        if (blood_last_trap_code() != 0) {
            fprintf(stderr, "Blood counter trapped\n");
            goto release;
        }
#endif
        printf("bytes %zu\ncodepoints %" PRIu64 "\n", length, n);
        status = 0;
    }
#if defined(BLOOD_CLIENT)
release:
#endif
    vx_release(body.value);
    vx_release(body.error);
    return status;
}
