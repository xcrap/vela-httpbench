// The shared transport validates UTF-8 before invoking the counter.
#[no_mangle]
pub unsafe extern "C" fn count_scalars(bytes: *const u8, len: usize) -> u64 {
    // SAFETY: the C caller keeps this non-null slice alive for the call.
    let bytes = unsafe { std::slice::from_raw_parts(bytes, len) };
    bytes.iter().filter(|&&b| b & 192 != 128).count() as u64
}
