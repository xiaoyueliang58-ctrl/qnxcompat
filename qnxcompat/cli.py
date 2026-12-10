"""Command-line interface for qnxcompat."""
import argparse
import json
import os
import sys

from .checker import check_elf, render_json, render_text
from .elf import ElfError, parse_elf
from .mkgen import (generate_cmake_toolchain, generate_project,
                    validate_makefile)


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _cmd_check(args):
    try:
        with open(args.file, "rb") as fh:
            data = fh.read()
    except OSError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    try:
        info = parse_elf(data)
    except ElfError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    report = check_elf(info)
    if args.json:
        sys.stdout.write(render_json(report, args.file))
    else:
        sys.stdout.write(render_text(report, args.file))
    if args.fail_on_incompatible and report.verdict == "INCOMPATIBLE":
        return 1
    return 0


def _cmd_gen_mk(args):
    files = generate_project(args.name, _split(args.src), args.cpu,
                             _split(args.libs))
    for rel, content in sorted(files.items()):
        path = os.path.join(args.out, rel)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        print(path)
    return 0


def _cmd_gen_cmake(args):
    text = generate_cmake_toolchain(args.cpu)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(args.out)
    else:
        sys.stdout.write(text)
    return 0


def _cmd_validate_mk(args):
    try:
        with open(args.file, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    findings = validate_makefile(text)
    if args.json:
        obj = {"file": args.file, "findings": [
            {"severity": x.severity, "code": x.code,
             "message": x.message} for x in findings]}
        print(json.dumps(obj, sort_keys=True, indent=2))
    else:
        if not findings:
            print("no findings: %s looks QNX-ready" % args.file)
        for x in findings:
            print("[%s] %s: %s" % (x.severity, x.code, x.message))
    return 1 if any(x.severity == "ERROR" for x in findings) else 0


def build_parser():
    p = argparse.ArgumentParser(prog="qnxcompat",
        description="QNX 8.0 host-side developer tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check an ELF binary")
    c.add_argument("file")
    c.add_argument("--json", action="store_true")
    c.add_argument("--fail-on-incompatible", action="store_true")
    c.set_defaults(func=_cmd_check)
    g = sub.add_parser("gen-mk", help="generate QNX makefiles")
    g.add_argument("--name", required=True)
    g.add_argument("--src", default="main.c")
    g.add_argument("--cpu", default="aarch64le")
    g.add_argument("--libs", default="")
    g.add_argument("--out", required=True)
    g.set_defaults(func=_cmd_gen_mk)
    gc = sub.add_parser("gen-cmake", help="generate CMake toolchain")
    gc.add_argument("--cpu", default="aarch64le")
    gc.add_argument("--out", default=None)
    gc.set_defaults(func=_cmd_gen_cmake)
    v = sub.add_parser("validate-mk", help="validate a QNX makefile")
    v.add_argument("file")
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=_cmd_validate_mk)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)
