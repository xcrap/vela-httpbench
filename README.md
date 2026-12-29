# HTTP text inspector

## Workspace checkout

This repository is pinned at `apps/vela-httpbench` in the [Vela workspace](https://github.com/xcrap/vela). Build and test from the workspace root so the compiler and shared fixtures match.

```sh
git clone --recurse-submodules https://github.com/xcrap/vela.git
cd vela
git -C apps/vela-httpbench switch -c my-change
```

For an existing workspace, run `git submodule update --init --recursive` before starting work. Commit changes inside this repository first, then update the workspace pin when the integration tests pass.

Fetch a UTF-8 document and count its bytes and Unicode scalar values. The
counter treats each non-continuation byte as the start of one scalar value.
A single visible grapheme can contain multiple scalar values.

```sh
./vela run apps/vela-httpbench/main.vel -- http://127.0.0.1:8080/
python3 apps/vela-httpbench/bench.py --check
python3 apps/vela-httpbench/bench.py --json .build/http-candidate.json --strict
```

The first command expects a local page, such as the [preview example](https://github.com/xcrap/vela-http/blob/main/README.md).
The benchmark starts and stops its own IPv4 loopback server and contacts no
external hosts. Run from the repository root with the usual Vela, Rust,
Blood and Apple Clang toolchains. PHP CLI needs cURL and mbstring.
`--check --vela-only` exercises the Vela client without the other toolchains.

## GET comparison

The [client](main.vel) uses `http.get` and passes the validated response to
the [Vela scalar counter](counter.vel). For the three other compiled counters,
the runner copies the same client into a temporary project and substitutes a
single external function for the counter module. It runs `./vela asm` once
and links the resulting client object to each counter. The [C adapter](main.c)
borrows the string as a byte slice for C, [Blood](blood/main.blood) or
[Rust](main.rs). The Blood and Rust counters are optimized static libraries.
The [PHP client](main.php) uses PHP's cURL extension, `mb_check_encoding` and
`mb_strlen`. Each measurement includes the complete process and a loopback
transfer. The compiled clients share Vela's HTTP implementation, so these
results cannot rank independent HTTP stacks.

Before timing, each client must accept empty, ASCII, multibyte and full-size
text responses and reject missing arguments, missing pages, malformed UTF-8
and embedded NUL. The server sends the same fixture in every timed round.
Python verifies the exact byte and scalar counts on every run. Failed or
incorrect responses invalidate the run.

## Structured PATCH comparison

Select the second workload explicitly. Run each comparison on its own and
give each report a fresh filename.

```sh
python3 apps/vela-httpbench/bench.py --structured --check
python3 apps/vela-httpbench/bench.py --structured --json .build/http-patch-candidate.json --strict
```

The [Vela client](structured/main.vel) builds an `http.request` with a
JSON body and an `X-Report` header, uses `http.send` and reads the status,
an `X-Batch` header and the body from `http.response`. The loopback server
checks the method, exact body bytes, content type, length and custom header.
Each client reports the status, batch ID, byte count and line count.
An unterminated final line counts once. The empty body has zero lines.

The runner uses the same module substitution for PATCH. Only the
[Vela line counter](structured/counter.vel) changes. The [C adapter](structured/main.c)
invokes the C, [Blood](structured/blood/main.blood) or [Rust](structured/main.rs)
line counter. The [PHP client](structured/main.php) uses cURL and mbstring.
Preflight includes HTTP 422 with a readable error body, malformed data,
an absent response header and mixed-case field names. Python calculates
the expected output from the fixture and checks every invocation. Each
timed round uses HTTP 202 and the same large text body as the GET comparison.
The `http-patch` report records separate request and response fingerprints.

## Concurrent server checks

```sh
python3 apps/vela-httpbench/handlers/bench.py --check
```

This correctness check sends ten PATCH fixtures over each of HTTP/1.1,
HTTP/2 and HTTP/3 to the same [Vela server](handlers/main.vel) built with
four line counters. The [Vela counter](handlers/counter.vel) uses the same
definition of a line as the structured workload. The other three builds
reuse its [C adapter](structured/main.c) and counter sources. Python
independently checks all 120 responses, including invalid text, status,
negotiated protocol and exact output. In addition to the compiler toolchains,
this needs OpenSSL and a curl build with HTTP/2 and HTTP/3. It uses temporary
local certificates and records no timings.

## Measurement

The [app runner](https://github.com/xcrap/vela/blob/main/apps/bench.py) balances the five invocation positions and the
immediately preceding language over 30 rounds. Every measurement includes
process startup and one HTTP request. The report records median child CPU, elapsed
time, peak RSS, native executable size and a separate build duration.
Server cost is excluded from child CPU. The Vela build includes the client
and its counter. For C, Blood and Rust, the shared client object is built
once before the per-app build clock starts. Those durations cover the
counter, adapter and final link. PHP uses its installed interpreter, so
PHP has a source size and no executable build timing.

The Vela compiler can handle a read-only byte loop with a single conditional
increment in NEON blocks of 16 bytes. This applies to equality or inequality
against a constant byte, including an optional constant byte mask. A scalar
loop handles the tail. The optimization still examines every response byte.

The strict gate needs at least 3% lower median CPU time against each of
Blood and Rust, with a paired two-sided sign test at 0.05 divided by the four
comparisons. C and PHP also receive verdicts. Inconclusive or losing results
against Blood or Rust exit with status 2 in strict mode. The report includes
raw measurements, toolchains and source fingerprints.

## License

Vela HTTP Bench is available under the [MIT License](LICENSE).
