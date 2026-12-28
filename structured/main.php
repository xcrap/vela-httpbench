<?php
declare(strict_types=1);

if ($argc !== 2 || !preg_match('~^https?://~i', $argv[1]) ||
    parse_url($argv[1], PHP_URL_USER) !== null) {
    fwrite(STDERR, "usage: httpbench URL\n");
    exit(1);
}
$handle = curl_init($argv[1]);
$batch = null;
$body = '{"island":"São Miguel"}';
json_decode($body, true, 128, JSON_THROW_ON_ERROR);
curl_setopt_array($handle, [
    CURLOPT_CUSTOMREQUEST => 'PATCH',
    CURLOPT_POSTFIELDS => $body,
    CURLOPT_HTTPHEADER => ['X-Report: lines', 'Content-Type: application/json'],
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_ENCODING => '',
    CURLOPT_CONNECTTIMEOUT_MS => 3000,
    CURLOPT_TIMEOUT_MS => 10000,
    CURLOPT_NOPROXY => '127.0.0.1,localhost,::1',
    CURLOPT_MAXFILESIZE => 16 * 1024 * 1024,
    CURLOPT_HEADERFUNCTION => static function ($handle, string $line) use (&$batch): int {
        if (str_starts_with($line, 'HTTP/')) {
            $batch = null;
        } elseif ($batch === null && strncasecmp($line, 'X-Batch:', 8) === 0) {
            $batch = trim(substr($line, 8), " \t\r\n");
        }
        return strlen($line);
    },
]);
$data = curl_exec($handle);
$status = curl_getinfo($handle, CURLINFO_RESPONSE_CODE);
if ($data === false || $batch === null || strlen($data) > 16 * 1024 * 1024 ||
    str_contains($data, "\0") || !mb_check_encoding($data, 'UTF-8')) {
    fwrite(STDERR, "expected UTF-8 and X-Batch\n");
    exit(1);
}
$lines = substr_count($data, "\n") + ($data !== '' && !str_ends_with($data, "\n"));
echo 'status ', $status, "\nbatch ", $batch, "\nbytes ", strlen($data), "\nlines ", $lines, "\n";
