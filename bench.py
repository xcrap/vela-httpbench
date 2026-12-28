#!/usr/bin/env python3
"""Compare loopback HTTP text downloads or structured JSON PATCH requests."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import bench as apps  # noqa: E402

ALPHA = 0.05 / (len(apps.LANGS) - 1)
C_FLAGS = [*apps.C_FLAGS, "-Wl,-dead_strip"]
DATA = ("São Miguel, Faial, Pico e Corvo 🌊\n".encode() * 105_001 + "Açores".encode())
INPUTS = {
    "/empty": b"",
    "/ascii": b"Vela",
    "/utf8": "Açores 🌊 e\u0301".encode(),
    "/invalid": b"\xff",
    "/nul": b"foo\0bar",
    "/missing": b"",
    "/fixture": DATA,
}
PATCH = '{"island":"São Miguel"}'.encode()
STRUCTURED = {
    "/empty": (200, b""),
    "/ascii": (200, b"first\nsecond\n"),
    "/utf8": (201, "Pico\n\nSão Miguel 🌊".encode()),
    "/invalid": (200, b"\xff"),
    "/nul": (200, b"foo\0bar"),
    "/no-header": (200, b"missing field"),
    "/unprocessable": (422, b"no matching report\ntry another island"),
    "/fixture": (202, DATA),
}


class Fixture(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(4)
        method, path, _ = self.rfile.readline().split()
        while self.rfile.readline() not in (b"\r\n", b""):
            pass
        key = path.decode("ascii")
        if method != b"GET" or key not in INPUTS:
            raise ValueError(f"unexpected request {method} {path}")
        data = INPUTS[key]
        status = "404 Not Found" if key == "/missing" else "200 OK"
        self.wfile.write(f"HTTP/1.1 {status}\r\nContent-Length: {len(data)}\r\n"
                         "Content-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n".encode())
        self.wfile.write(data)


def answer(path):
    body = INPUTS[path]
    if path == "/missing" or b"\x00" in body:
        return None
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return f"bytes {len(body)}\ncodepoints {len(text)}\n".encode()


class StructuredFixture(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(4)
        method, path, _ = self.rfile.readline().split()
        key = path.decode("ascii")
        fields = {}
        while True:
            line = self.rfile.readline()
            if line == b"\r\n":
                break
            name, value = line.split(b":", 1)
            fields.setdefault(name.lower(), []).append(value.strip())
        if (method != b"PATCH" or key not in STRUCTURED or
                fields.get(b"content-type") != [b"application/json"] or
                fields.get(b"x-report") != [b"lines"] or
                fields.get(b"content-length") != [str(len(PATCH)).encode()] or
                self.rfile.read(len(PATCH)) != PATCH):
            raise ValueError(f"unexpected structured request {method} {path} {fields}")
        code, data = STRUCTURED[key]
        batch = "" if key == "/no-header" else f"x-BaTcH: {key[1:]}\r\n"
        self.wfile.write(f"HTTP/1.1 {code} Report\r\nContent-Length: {len(data)}\r\n{batch}"
                         "Content-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n".encode())
        self.wfile.write(data)


def structured_answer(path):
    code, body = STRUCTURED[path]
    if path == "/no-header" or b"\x00" in body:
        return None
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = body.count(b"\n") + int(bool(body) and not body.endswith(b"\n"))
    return f"status {code}\nbatch {path[1:]}\nbytes {len(body)}\nlines {lines}\n".encode()


class Loopback(socketserver.TCPServer):
    failure = None

    def handle_error(self, request, client_address):
        # A failed fixture must never look like an expected client rejection.
        self.failure = sys.exc_info()[1]


def run(*args, **kwargs):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, **kwargs)


def transport(work, source):
    # Build exactly the same Vela client for the three external counters.
    # Only the sibling counter module changes in the temporary project.
    shutil.copyfile(source / "main.vel", work / "main.vel")
    (work / "counter.vel").write_text("extern fn count(data: string) -> u64\n")
    asm = work / "client.s"
    run(ROOT / "vela", "asm", work / "main.vel", "-o", asm, cwd=ROOT)
    run("clang", "-c", asm, "-o", work / "client.o")


def build(language, work, source):
    if language == "vela" and source == HERE:
        return apps.build("httpbench", language, work)
    if language == "php":
        script = source / "main.php"
        return ("php", script), {"source_bytes": script.stat().st_size,
                                 "build_wall_ns": None, "executable_bytes": None}
    exe = work / language
    if language == "blood":
        shutil.copytree(source / "blood", work / "package")
    start = time.perf_counter_ns()
    if language == "vela":
        run(ROOT / "vela", "build", source / "main.vel", "-o", exe, cwd=ROOT)
        return exe, {"build_wall_ns": time.perf_counter_ns() - start, "executable_bytes": exe.stat().st_size}
    lib = []
    if language == "blood":
        lib = [work / "blood.a"]
        run("blood", "build", "httpbench", *apps.BLOOD_FLAGS, "--emit", "staticlib",
            "-o", lib[0], "--emit-header", work / "httpbench.h", cwd=work / "package",
            env={**os.environ, "BLOOD_CPU": "native"})
    if language == "rust":
        lib = [work / "rust.a"]
        run("rustc", *apps.RUST_FLAGS, "--crate-type=staticlib", source / "main.rs", "-o", lib[0])
    run("clang", *C_FLAGS, "-I", apps.COMPILER, "-I", work, "-D" + language.upper() + "_CLIENT",
        work / "client.o", source / "main.c", *lib, "-o", exe)
    return exe, {"build_wall_ns": time.perf_counter_ns() - start, "executable_bytes": exe.stat().st_size}


def benchmark(base, binaries, builds, check, structured):
    inputs, reference = (STRUCTURED, structured_answer) if structured else (INPUTS, answer)
    for name, exe in binaries.items():
        apps.validate(exe, [], None, name)
        for key in inputs:
            apps.validate(exe, [base + key], reference(key), f"{name} {key}")
    count = len(inputs) + 1
    label = "HTTP PATCH" if structured else "HTTP"
    print(f"{label} passed {count} cases per language", flush=True)
    if check:
        return
    expected = reference("/fixture")
    case = {"builds": builds, "preflight_cases": count, "input_bytes": len(DATA),
            "input_sha256": hashlib.sha256(DATA).hexdigest(),
            "output": expected.decode(), "samples": []}
    if structured:
        case.update(request_method="PATCH", request_bytes=len(PATCH),
                    request_sha256=hashlib.sha256(PATCH).hexdigest())
    for i in range(apps.ROUNDS):
        order = apps.ORDERS[i % len(apps.ORDERS)]
        sample = {lang: apps.measure(binaries[lang], base + "/fixture", expected) for lang in order}
        case["samples"].append({"round": i, "order": order, "results": sample})
    for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
        times = {lang: [s["results"][lang][metric] for s in case["samples"]]
                 for lang in apps.LANGS}
        case[metric] = {lang: apps.stats(values) for lang, values in times.items()}
        if metric == "cpu_ns":
            case["vs"] = {lang: apps.compare(times["vela"], times[lang], alpha=ALPHA)
                          for lang in apps.LANGS[1:]}
    return case


def environment(source):
    def version(*args):
        return subprocess.check_output(args, cwd=ROOT, text=True).splitlines()[0]

    sources = [ROOT / "vela", HERE.parent / "bench.py", ROOT / "bench/run.py", HERE / "bench.py"]
    for pattern in ("main.*", "counter.vel", "blood/*.blood"):
        sources.extend(source.glob(pattern))
    sources.extend(apps.package_sources())
    sources.extend((ROOT / "packages/vela-http/pure").glob("*.vel"))
    return {
        "os": platform.platform(), "architecture": platform.machine(),
        "cpu": version("sysctl", "-n", "machdep.cpu.brand_string"),
        "vela": version("./vela", "--version"),
        "blood": version("blood", "--version"), "rust": version("rustc", "--version"),
        "php": version("php", "-v"), "php_curl": version("php", "-r", 'echo curl_version()["version"];'),
        "system_curl": version("/usr/bin/curl", "--version"),
        "clang": version("clang", "--version"), "python": platform.python_version(),
        "rust_flags": [*apps.RUST_FLAGS, "--crate-type=staticlib"],
        "blood_flags": [*apps.BLOOD_FLAGS, "--emit", "staticlib"], "BLOOD_CPU": "native",
        "c_flags": C_FLAGS, "source_sha256": {str(src.relative_to(ROOT)): apps.sha(src)
                                            for src in sorted(sources)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structured", action="store_true", help="run the JSON PATCH workload instead of GET")
    parser.add_argument("--check", action="store_true", help="check outputs without benchmarking")
    parser.add_argument("--vela-only", action="store_true", help="only with --check")
    parser.add_argument("--strict", action="store_true", help="require wins against Rust and Blood")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if args.vela_only and not args.check:
        parser.error("--vela-only requires --check")
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    langs = ("vela",) if args.vela_only else apps.LANGS
    source = HERE / "structured" if args.structured else HERE
    env = None if args.check else environment(source)
    with tempfile.TemporaryDirectory(prefix="vela-http-") as directory:
        work = Path(directory)
        if not args.vela_only:
            transport(work, source)
        binaries, builds = {}, {}
        for lang in langs:
            binaries[lang], builds[lang] = build(lang, work, source)
        handler = StructuredFixture if args.structured else Fixture
        with Loopback(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                case = benchmark("http://%s:%d" % server.server_address, binaries, builds,
                                 args.check, args.structured)
            finally:
                server.shutdown()
                thread.join(5)
            if server.failure:
                raise ValueError(f"loopback fixture failed: {server.failure}") from server.failure
    if args.check:
        return 0
    passed = all(case["vs"][lang]["verdict"] == "win" for lang in apps.STRICT)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "environment": env, "rounds": apps.ROUNDS, "strict_languages": apps.STRICT,
              "primary_clock": "child_user_plus_system_cpu_ns", "minimum_fraction": apps.MARGIN,
              "per_comparison_alpha": ALPHA, "strict_pass": passed,
              "cases": {"http-patch" if args.structured else "http": case}}
    apps.display(report)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"HTTP benchmark failed: {error}")
