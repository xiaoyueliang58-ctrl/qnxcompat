# Port your first C program to QNX 8.0

A 15-minute walkthrough: take a Linux binary, see why it cannot run
on QNX, generate QNX build files, rebuild with `qcc`, and prove the
result is QNX-compatible — all with `qnxcompat` checking each step.

## Prerequisites

- Python 3.9+ and this repository (`python3 -m qnxcompat --help`)
- QNX SDP 8.0 installed (steps 4–6 only)
- A QNX target or the QNX QEMU image (step 6 only)

## Step 1 — Check your existing Linux binary

```sh
cc -o hello hello.c          # your normal Linux build
python3 -m qnxcompat check ./hello
```

Expected output (abridged):

```text
qnxcompat report
file: ./hello
verdict: INCOMPATIBLE
score: 0/100
machine: x86-64
interpreter: /lib64/ld-linux-x86-64.so.2
findings:
[ERROR] GLIBC_LIBC: libc.so.6 is glibc; QNX uses libc.so.4
[ERROR] GLIBC_SYMBOLS: 1 glibc-only symbol(s): __libc_start_main
[ERROR] LINUX_INTERPRETER: interpreter /lib64/ld-linux-x86-64.so.2 is a Linux dynamic linker
```

## Step 2 — Read the findings

Each finding names the exact blocker:

- `LINUX_INTERPRETER` — the binary asks the kernel for the Linux
  loader `ld-linux`. QNX provides `ldqnx.so.2` instead, so the
  program would not even start.
- `GLIBC_LIBC` — it links `libc.so.6` (glibc). QNX ships
  `libc.so.4` with a different ABI.
- `GLIBC_SYMBOLS` — it references symbols that exist only in glibc
  (here `__libc_start_main`, injected by the Linux startup code).
  These disappear automatically when you rebuild with `qcc`.

Conclusion: copying the binary to a QNX target cannot work. You
must rebuild from source with the QNX toolchain. That is step 3.

## Step 3 — Generate QNX build files

```sh
python3 -m qnxcompat gen-mk --name hello --src main.c \
    --cpu aarch64le --libs m --out ./hello-qnx
```

This writes:

```text
hello-qnx/Makefile              # LIST=CPU, qconfig.mk, standard.mk
hello-qnx/aarch64le/common.mk   # NAME, SRCS, LIBS, qtargets.mk
hello-qnx/main.c                # sample using ChannelCreate
```

Lint your own hand-written makefile the same way:

```sh
python3 -m qnxcompat validate-mk examples/bad.mk
```

```text
[ERROR] MK_NO_QNX_HOST: QNX_HOST is never referenced; source qnxsdp-env.sh
[WARN] MK_GCC_NOT_QCC: invokes gcc directly; QNX builds should use qcc -V<variant>
[WARN] MK_HARDCODED_PATH: hardcoded host path found; use $(QNX_HOST)/$(QNX_TARGET)
```

Prefer CMake? Generate a toolchain file instead:

```sh
python3 -m qnxcompat gen-cmake --cpu aarch64le --out qnx-toolchain.cmake
```

## Step 4 — Build with qcc

```sh
source ~/qnx800/qnxsdp-env.sh   # sets QNX_HOST and QNX_TARGET
cd hello-qnx
make                            # recursive make drives qcc for you
```

Under the hood the build runs the equivalent of:

```sh
$QNX_HOST/usr/bin/qcc -Vgcc_ntoaarch64le -o hello main.c -lm
```

The `-V` variant selects the target CPU and sysroot under
`$QNX_TARGET/aarch64le`. The result lands in
`aarch64le/o.le/hello`.

## Step 5 — Re-check the QNX binary

```sh
python3 -m qnxcompat check aarch64le/o.le/hello --fail-on-incompatible
echo "exit: $?"   # 0
```

Expected output:

```text
qnxcompat report
file: aarch64le/o.le/hello
verdict: COMPATIBLE
score: 100/100
machine: AArch64
interpreter: /usr/lib/ldqnx.so.2
findings:
[INFO] ARCH_OK: AArch64 maps to QNX CPUVARDIR aarch64le
[INFO] LIB_OK: QNX-provided libraries: libc.so.4
[INFO] QNX_API_USAGE: QNX Neutrino API used: ChannelCreate
[INFO] QNX_INTERPRETER: interpreter /usr/lib/ldqnx.so.2 is the QNX linker
```

Add `--fail-on-incompatible` to your CI so a Linux-built artifact
can never slip into a QNX release again.

## Step 6 — Run it on a QNX target (or QEMU)

Copy the binary to your QNX 8.0 target and run it:

```sh
scp aarch64le/o.le/hello root@<target>:/tmp/
ssh root@<target> /tmp/hello
```

Expected output:

```text
hello from qnxcompat sample
ChannelCreate -> 3
```

No hardware handy? Boot the QNX 8.0 QEMU image from the SDP,
transfer the binary the same way, and run it there. `qnxcompat`
verifies static compatibility; the target run verifies behavior —
do both before shipping.

## Troubleshooting

- `MK_NO_QNX_HOST` → you forgot `source qnxsdp-env.sh`.
- `UNKNOWN_LIB` warning → the library is not in the QNX 8.0
  knowledge base; check `$QNX_TARGET/<cpu>/usr/lib` and port or
  vendor it if it is truly absent.
- `LIKELY_COMPATIBLE` instead of `COMPATIBLE` → no positive QNX
  evidence was found (e.g. a shared library with no interpreter).
  Link against QNX system libraries or run the target smoke test.
- Still `INCOMPATIBLE` after a `qcc` build → check for a stray
  Linux-built `.so` on your link line (`DT_NEEDED` will name it).
