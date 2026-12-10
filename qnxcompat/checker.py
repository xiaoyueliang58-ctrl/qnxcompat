"""Compatibility rules engine for QNX 8.0."""
import json
import os
from dataclasses import dataclass, field

from . import qnxdata as q


@dataclass
class Finding:
    severity: str
    code: str
    message: str


@dataclass
class Report:
    verdict: str
    score: int
    findings: list = field(default_factory=list)
    elf: dict = field(default_factory=dict)


_SEV = {"ERROR": 0, "WARN": 1, "INFO": 2}


def _base(lib):
    return lib.split(".so")[0]


def check_elf(info):
    f = []
    positive = False
    # R1 architecture
    cpu = q.QNX_SUPPORTED_MACHINES.get(info.e_machine)
    if cpu is None:
        f.append(Finding("ERROR", "UNSUPPORTED_ARCH",
            "machine %s (%d) is not a QNX 8.0 target"
            % (info.e_machine_name, info.e_machine)))
    else:
        f.append(Finding("INFO", "ARCH_OK",
            "%s maps to QNX CPUVARDIR %s"
            % (info.e_machine_name, cpu)))
    # R2 interpreter
    interp = info.interpreter
    if interp and any(m in interp for m in q.LINUX_INTERPRETERS):
        f.append(Finding("ERROR", "LINUX_INTERPRETER",
            "interpreter %s is a Linux dynamic linker" % interp))
    elif interp and os.path.basename(interp) in q.QNX_INTERPRETERS:
        f.append(Finding("INFO", "QNX_INTERPRETER",
            "interpreter %s is the QNX linker" % interp))
        positive = True
    elif interp is None:
        if info.e_type == 3:
            f.append(Finding("INFO", "SHARED_LIBRARY",
                "no interpreter: shared library or static PIE"))
        else:
            f.append(Finding("WARN", "NO_INTERPRETER",
                "no PT_INTERP: static binary, verify target"))
    else:
        f.append(Finding("WARN", "UNKNOWN_INTERPRETER",
            "interpreter %s is not a known QNX linker" % interp))
    # R3 needed libraries
    ok_libs, unknown = [], []
    for lib in sorted(info.needed_libs):
        if lib in q.LIBC_SONAMES_GLIBC:
            f.append(Finding("ERROR", "GLIBC_LIBC",
                "%s is glibc; QNX uses libc.so.4" % lib))
        elif lib in q.LIBC_SONAMES_MUSL:
            f.append(Finding("ERROR", "MUSL_LIBC",
                "%s is musl; not present on QNX" % lib))
        elif _base(lib) in q.QNX_SYSTEM_LIBS:
            ok_libs.append(lib)
        else:
            unknown.append(lib)
    if ok_libs:
        f.append(Finding("INFO", "LIB_OK",
            "QNX-provided libraries: " + ", ".join(ok_libs)))
        if not unknown:
            positive = True
    for lib in unknown:
        f.append(Finding("WARN", "UNKNOWN_LIB",
            "%s is not a known QNX 8.0 system library" % lib))
    # R4 symbols
    undef = set(info.undefined_symbols)
    hits = sorted(undef & q.GLIBC_ONLY_SYMBOLS)
    if hits:
        shown = ", ".join(hits[:10])
        f.append(Finding("ERROR", "GLIBC_SYMBOLS",
            "%d glibc-only symbol(s): %s" % (len(hits), shown)))
    ver = sorted(s for s in undef if "GLIBC_" in s)
    if ver:
        f.append(Finding("ERROR", "GLIBC_VERSIONED",
            "glibc version symbols: " + ", ".join(ver[:10])))
    qhits = sorted(undef & q.QNX_SPECIFIC_SYMBOLS)
    if qhits:
        f.append(Finding("INFO", "QNX_API_USAGE",
            "QNX Neutrino API used: " + ", ".join(qhits[:10])))
        positive = True
    # R7 static glibc via .symtab
    static_hits = sorted(set(getattr(info, "symtab_symbols", []))
                         & q.GLIBC_ONLY_SYMBOLS)
    if static_hits and info.interpreter is None \
            and not info.needed_libs:
        f.append(Finding("ERROR", "GLIBC_STATIC",
            "static binary contains glibc-only symbols "
            "(Linux syscalls will not run on QNX): "
            + ", ".join(static_hits[:8])))
    # R5 GNU notes, R6 PIE
    if "GNU_ABI_TAG" in info.gnu_notes:
        f.append(Finding("WARN", "GNU_ABI_TAG",
            "GNU ABI tag note suggests a Linux toolchain"))
    if "GNU_BUILD_ID" in info.gnu_notes:
        f.append(Finding("INFO", "GNU_BUILD_ID",
            "build-id note present"))
    if info.is_pie:
        f.append(Finding("INFO", "PIE",
            "position-independent executable"))
    # Scoring and verdict
    score = 100
    for x in f:
        if x.severity == "ERROR":
            score -= 34
        elif x.severity == "WARN":
            score -= 8
    score = max(0, score)
    has_err = any(x.severity == "ERROR" for x in f)
    if has_err:
        verdict = "INCOMPATIBLE"
    elif positive and score >= 85:
        verdict = "COMPATIBLE"
    else:
        verdict = "LIKELY_COMPATIBLE"
    f.sort(key=lambda x: (_SEV[x.severity], x.code, x.message))
    elf = {
        "elf_class": info.elf_class, "endianness": info.endianness,
        "e_type": info.e_type, "e_machine": info.e_machine,
        "e_machine_name": info.e_machine_name,
        "interpreter": info.interpreter,
        "needed_libs": sorted(info.needed_libs),
        "soname": info.soname, "rpaths": sorted(info.rpaths),
        "undefined_symbols": sorted(info.undefined_symbols),
        "defined_symbols_count": info.defined_symbols_count,
        "gnu_notes": sorted(info.gnu_notes),
        "has_gnu_property": info.has_gnu_property,
        "is_pie": info.is_pie, "entry_point": info.entry_point,
    }
    return Report(verdict=verdict, score=score, findings=f, elf=elf)


def render_text(report, filename):
    lines = [
        "qnxcompat report",
        "file: %s" % filename,
        "verdict: %s" % report.verdict,
        "score: %d/100" % report.score,
        "machine: %s" % report.elf.get("e_machine_name", "?"),
        "interpreter: %s" % (report.elf.get("interpreter") or "(none)"),
        "findings:",
    ]
    for x in report.findings:
        lines.append("[%s] %s: %s" % (x.severity, x.code, x.message))
    return "\n".join(lines) + "\n"


def render_json(report, filename):
    obj = {
        "file": filename, "verdict": report.verdict,
        "score": report.score, "elf": report.elf,
        "findings": [
            {"severity": x.severity, "code": x.code,
             "message": x.message} for x in report.findings
        ],
    }
    return json.dumps(obj, sort_keys=True, indent=2) + "\n"
