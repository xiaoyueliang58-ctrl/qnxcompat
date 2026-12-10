# qnxcompat — QNX 8.0 ELF compatibility checker & build-file generator

`qnxcompat` is a host-side developer tool for QNX 8.0, built for the
QNX Global Hackathon 2026 (Developer Tooling & Host Tools). It answers
three questions every QNX porter asks:

1. **Will this ELF binary run on QNX 8.0?** (`check`)
2. **How do I build my C project for QNX?** (`gen-mk`, `gen-cmake`)
3. **What is wrong with my QNX makefile?** (`validate-mk`)

It is pure Python 3.9+ standard library — no dependencies, no network.

## Requirements

- Python 3.9 or newer (standard library only)
- Optional: QNX SDP 8.0 (`QNX_HOST` / `QNX_TARGET` set by
  `qnxsdp-env.sh`) to compile the generated sample project

## Install / run

```sh
git clone <this-repo> qnxcompat
cd qnxcompat
python3 -m qnxcompat --help
```

## Usage

### check — will this binary run on QNX 8.0?

```sh
python3 -m qnxcompat check ./myapp
python3 -m qnxcompat check ./myapp --json
python3 -m qnxcompat check ./myapp --fail-on-incompatible  # exit 1 in CI
```

Sample output for a Linux/glibc binary:

```text
qnxcompat report
file: ./myapp
verdict: INCOMPATIBLE
score: 0/100
machine: x86-64
interpreter: /lib64/ld-linux-x86-64.so.2
findings:
[ERROR] GLIBC_LIBC: libc.so.6 is glibc; QNX uses libc.so.4
[ERROR] GLIBC_SYMBOLS: 2 glibc-only symbol(s): __libc_start_main, gnu_get_libc_version
[ERROR] LINUX_INTERPRETER: interpreter /lib64/ld-linux-x86-64.so.2 is a Linux dynamic linker
[INFO] ARCH_OK: x86-64 maps to QNX CPUVARDIR x86_64
```

Sample output for a QNX binary:

```text
qnxcompat report
file: ./demo
verdict: COMPATIBLE
score: 100/100
machine: AArch64
interpreter: /usr/lib/ldqnx.so.2
findings:
[INFO] ARCH_OK: AArch64 maps to QNX CPUVARDIR aarch64le
[INFO] LIB_OK: QNX-provided libraries: libc.so.4
[INFO] PIE: position-independent executable
[INFO] QNX_API_USAGE: QNX Neutrino API used: ChannelCreate
[INFO] QNX_INTERPRETER: interpreter /usr/lib/ldqnx.so.2 is the QNX linker
```

### gen-mk — generate a QNX recursive-make project

```sh
python3 -m qnxcompat gen-mk --name demo --src main.c,util.c \
    --cpu aarch64le --libs m,socket --out ./demo
# writes demo/Makefile, demo/aarch64le/common.mk, demo/main.c
cd demo && make   # after sourcing qnxsdp-env.sh
```

### gen-cmake — generate a CMake toolchain file for qcc

```sh
python3 -m qnxcompat gen-cmake --cpu aarch64le --out qnx-toolchain.cmake
cmake -B build -DCMAKE_TOOLCHAIN_FILE=qnx-toolchain.cmake
```

### validate-mk — lint an existing QNX makefile

```sh
python3 -m qnxcompat validate-mk Makefile
python3 -m qnxcompat validate-mk examples/bad.mk --json
```

Exit codes: `0` ok, `1` incompatible / makefile ERROR (with the flags
above), `2` unreadable or non-ELF input.

## How the checker works

`qnxcompat/elf.py` parses the ELF header, program headers, dynamic
section and symbol table with `struct` (32/64-bit, both endians).
`qnxcompat/checker.py` then applies deterministic rules:

| Code | Severity | Meaning |
|---|---|---|
| `UNSUPPORTED_ARCH` | ERROR | `e_machine` is not a QNX 8.0 target |
| `ARCH_OK` | INFO | architecture maps to a QNX `CPUVARDIR` |
| `LINUX_INTERPRETER` | ERROR | PT_INTERP is a Linux loader (`ld-linux`, `ld-musl`) |
| `QNX_INTERPRETER` | INFO | PT_INTERP is `ldqnx.so.2` |
| `NO_INTERPRETER` / `SHARED_LIBRARY` | WARN/INFO | static binary or shared library |
| `GLIBC_LIBC` / `MUSL_LIBC` | ERROR | DT_NEEDED is glibc/musl libc, not QNX `libc.so.4` |
| `LIB_OK` | INFO | DT_NEEDED libraries are QNX-provided |
| `UNKNOWN_LIB` | WARN | library not in the QNX 8.0 knowledge base |
| `GLIBC_SYMBOLS` | ERROR | undefined symbols exist only in glibc |
| `GLIBC_VERSIONED` | ERROR | `GLIBC_*` version symbols present |
| `QNX_API_USAGE` | INFO | Neutrino API symbols (`ChannelCreate`, `MsgSend`, …) |
| `GNU_ABI_TAG` | WARN | GNU ABI note suggests a Linux toolchain |
| `PIE` | INFO | position-independent executable |

Scoring: start at 100, each ERROR −34, each WARN −8. Any ERROR ⇒
`INCOMPATIBLE`. Otherwise `COMPATIBLE` requires score ≥ 85 **and**
positive QNX evidence (QNX interpreter, Neutrino API use, or all
libraries QNX-known); anything else is `LIKELY_COMPATIBLE`. Output is
fully deterministic: findings are sorted and JSON uses `sort_keys`.

Makefile validation codes: `MK_NO_QNX_HOST` (ERROR),
`MK_NO_QNX_TARGET`, `MK_HARDCODED_PATH`, `MK_GCC_NOT_QCC`,
`MK_NO_STANDARD_INCLUDE`, `MK_NO_CPU_LIST`, `MK_NO_VARIANT`.

## QNX 8.0 toolchain notes

- Source `qnxsdp-env.sh` first: it sets `QNX_HOST` (host tools) and
  `QNX_TARGET` (target headers/libraries). Generated makefiles fail
  early with a clear `$(error …)` if these are missing.
- The QNX compiler driver is `qcc`; the target is selected with a
  `-V` variant: `gcc_ntoaarch64le`, `gcc_ntox86_64`, `gcc_ntoarmv7le`,
  `gcc_ntox86`. Invoking plain `gcc` is flagged by `validate-mk`.
- QNX recursive make uses a top-level `Makefile` (`LIST=CPU`,
  `qconfig.mk`, `standard.mk`) plus `<cpu>/common.mk` (`NAME`,
  `SRCS`, `LIBS`, `qtargets.mk`). `gen-mk` emits exactly that shape.
- QNX executables name `ldqnx.so.2` as PT_INTERP and link
  `libc.so.4`; a `libc.so.6` dependency means the binary was built
  for Linux/glibc and must be rebuilt with `qcc`.

## Project layout

```text
qnxcompat/
  __init__.py   version
  elf.py        ELF parser (struct)
  qnxdata.py    QNX 8.0 knowledge base
  checker.py    rules engine + text/JSON reports
  mkgen.py      Makefile/CMake generation + validation
  cli.py        argparse CLI (check/gen-mk/gen-cmake/validate-mk)
tests/test_qnxcompat.py   unittest suite (synthetic ELF builder)
examples/bad.mk           deliberately broken makefile demo
CODELAB.md                step-by-step porting tutorial
```

## Running the tests

```sh
python3 -m unittest discover -s tests -v
```

The tests build synthetic ELF binaries in-memory (QNX, glibc and
unsupported-arch cases), so no QNX SDP is needed to run them.

## Limitations

- The symbol/library knowledge base is static and curated; an
  `UNKNOWN_LIB` warning means "verify on target", not "broken".
- `qnxcompat` inspects static metadata only. It cannot prove a
  binary runs — always smoke-test on a QNX target or QEMU image.
- Symbol counting uses `DT_HASH` when present, otherwise walks
  the GNU hash buckets/chains for an exact count. Static
  binaries are assessed via `.symtab` symbols (`GLIBC_STATIC`
  flags glibc-only symbols in a static binary); stripped
  static binaries without a symbol table cannot be assessed
  this way.

## License

MIT — see `LICENSE`.
