// Adapt one borrowed Vela string to the structured workload's byte slice.
// The counter borrows the input only for the duration of this call.
#include "vela.h"
#include <stdlib.h>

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

uint64_t vx_ext_count(const char *data) {
    uint64_t count = count_lines((const uint8_t *)data, vx_len(data));
#ifdef BLOOD_CLIENT
    if (blood_last_trap_code() != 0) exit(1);
#endif
    return count;
}
