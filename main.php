<?php
declare(strict_types=1);

if ($argc !== 2 || !preg_match('~^https?://~i', $argv[1]) ||
    parse_url($argv[1], PHP_URL_USER) !== null) {
    fwrite(STDERR, "usage: httpbench URL\n");
    exit(1);
}
$handle = curl_init($argv[1]);
curl_setopt_array($handle, [
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_CONNECTTIMEOUT_MS => 3000,
    CURLOPT_TIMEOUT_MS => 10000,
    CURLOPT_NOPROXY => '127.0.0.1,localhost,::1',
    CURLOPT_MAXFILESIZE => 16 * 1024 * 1024,
]);
$data = curl_exec($handle);
$status = curl_getinfo($handle, CURLINFO_RESPONSE_CODE);
if ($data === false || $status < 200 || $status >= 300 || strlen($data) > 16 * 1024 * 1024 ||
    str_contains($data, "\0") || !mb_check_encoding($data, 'UTF-8')) {
    fwrite(STDERR, "expected a successful UTF-8 response\n");
    exit(1);
}
echo 'bytes ', strlen($data), "\ncodepoints ", mb_strlen($data, 'UTF-8'), "\n";
