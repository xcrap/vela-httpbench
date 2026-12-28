// The shared transport validates UTF-8 before invoking the counter.
#[no_mangle]
pub unsafe extern "C" fn count_lines(bytes: *const u8, len: usize) -> u64 {
    // SAFETY: the C caller keeps this non-null slice alive for the call.
    let bytes = unsafe { std::slice::from_raw_parts(bytes, len) };
    let completed = bytes.iter().filter(|&&b| b == b'\n').count() as u64;
    completed + u64::from(!bytes.is_empty() && bytes[len - 1] != b'\n')
}
