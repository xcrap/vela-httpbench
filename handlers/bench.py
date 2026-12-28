"""Check the same Vela callback with four line counters over three TLS protocols."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = HERE.parent / "structured"
TRANSPORT = ROOT / ".build/http-transport/release/libvela_http_transport.a"
sys.path.insert(0, str(ROOT / "apps"))
import bench as apps  # noqa: E402

# Reuse the temporary CA, isolated listener, protocol negotiation checks and
# curl client. No fixtures from the user's trust store or network are needed.
modern = runpy.run_path(str(ROOT / "packages/vela-http/tests/modern.py"))
VERSIONS = ("1.1", "2", "3")
CASES = (
    b"", b"\n", b"a\n\n", b"x" * 15, b"x" * 15 + b"\n", b"x" * 16 + b"\n",
    "São Miguel 🌊\r\nPico".encode(), b"invalid\xff", b"nul\x00",
    "Faial\nPico\nCorvo 🌊\n".encode() * 8193 + b"tail",
)


def run(*args, **kwargs):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, timeout=300, **kwargs)


def build(work):
    # The regular Vela build also refreshes the pinned native transport.
    run(ROOT / "vela", "build", HERE / "main.vel", "-o", work / "vela")
    shutil.copyfile(HERE / "main.vel", work / "main.vel")
    (work / "counter.vel").write_text("extern fn count(data: string) -> u64\n")
    asm = work / "handler.s"
    run(ROOT / "vela", "asm", work / "main.vel", "-o", asm)

    shutil.copytree(SOURCE / "blood", work / "package")
    blood = work / "blood.a"
    run("blood", "build", "httpbench", *apps.BLOOD_FLAGS, "--emit", "staticlib", "-o", blood,
        "--emit-header", work / "httpbench.h", cwd=work / "package",
        env={**os.environ, "BLOOD_CPU": "native"})
    # The transport already contains the Rust runtime. Only link the counter
    # object so there is a single copy of that runtime in the server.
    rust = work / "rust.o"
    run("rustc", *apps.RUST_FLAGS, "--crate-type=lib", "--emit=obj", SOURCE / "main.rs", "-o", rust)
    for lang, objects in (("blood", [blood]), ("rust", [rust]), ("c", [])):
        run("clang", *apps.C_FLAGS,
            "-I", apps.COMPILER, "-I", work, "-D" + lang.upper() + "_CLIENT",
            asm, HERE / "adapter.c", *objects, TRANSPORT, "-framework", "Security",
            "-framework", "CoreFoundation", "-Wl,-dead_strip", "-o", work / lang)


def expected(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return 422, b"invalid text"
    if "\x00" in text:
        return 422, b"invalid text"
    lines = text.count("\n") + int(bool(text) and not text.endswith("\n"))
    return 200, f"bytes {len(data)}\nlines {lines}\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True, help="correctness only")
    parser.parse_args()
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    probe = modern["Modern"]()
    probe.curl, probe.http3 = modern["find_curl"]()
    openssl = next(modern["tools"]("openssl"), None)
    if not openssl or not probe.http3:
        sys.exit("Handler checks require openssl and curl with TLS, HTTP/2 and HTTP/3")
    with tempfile.TemporaryDirectory(prefix="vela-handlers-") as directory:
        work = probe.work = Path(directory)
        modern["certificates"](openssl, work)
        probe.key, probe.cert, probe.ca = work / "server.key", work / "server.pem", work / "ca.pem"
        build(work)
        for language in ("vela", "blood", "rust", "c"):
            probe.binary = work / language
            with probe.server(len(VERSIONS) * len(CASES)):
                for version in VERSIONS:
                    for i, data in enumerate(CASES):
                        code, body = expected(data)
                        try:
                            actual = probe.request(version, "/lines?unit=LF", data, code)
                            probe.assertEqual(actual, body)
                        except AssertionError as error:
                            raise AssertionError(f"{language} HTTP/{version} case {i}: {error}") from error
            print(f"{language} passed {len(CASES)} handler cases each on HTTP/1.1, HTTP/2 and HTTP/3")


if __name__ == "__main__":
    main()
