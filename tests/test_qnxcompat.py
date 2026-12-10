import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from qnxcompat import cli
from qnxcompat.checker import check_elf, render_json, render_text
from qnxcompat.elf import ElfError, parse_elf
from qnxcompat.mkgen import (generate_cmake_toolchain,
                             generate_project, validate_makefile)


def build_elf(machine=183, interp="/usr/lib/ldqnx.so.2",
              needed=("libc.so.4",),
              undef_syms=("printf", "ChannelCreate"),
              gnu_abi=False, gnu_hash=False, symtab_syms=()):
    VADDR = 0x400000
    # String table: \0 + needed names + symbol names
    strtab = bytearray(b"\x00")
    offs = {}

    def add_str(s):
        if s not in offs:
            offs[s] = len(strtab)
            strtab.extend(s.encode() + b"\x00")
        return offs[s]

    needed_offs = [add_str(n) for n in needed]
    sym_offs = [add_str(s) for s in undef_syms]
    interp_b = (interp.encode() + b"\x00") if interp else b""
    nsyms = 1 + len(undef_syms)
    # Layout: ehdr(64) phdrs, interp, note, hash, symtab, strtab, dyn
    nph = 2 + (1 if interp else 0) + (1 if gnu_abi else 0)
    ehdr_sz, phdr_sz = 64, 56
    off = ehdr_sz + nph * phdr_sz
    interp_off = off
    off += len(interp_b)
    note_b = b""
    note_off = off
    if gnu_abi:
        desc = struct.pack("<IIII", 0, 3, 2, 0)
        note_b = struct.pack("<III", 4, 16, 1) + b"GNU\x00" + desc
        off += len(note_b)
    hash_off = off
    if gnu_hash:
        chain = [0] * max(nsyms - 1, 0)
        if chain:
            chain[-1] = 1
        hash_b = struct.pack("<IIIIQ", 1, 1, 1, 6, 0)
        hash_b += struct.pack("<I", 1)
        hash_b += b"".join(struct.pack("<I", c) for c in chain)
    else:
        hash_b = struct.pack("<II", 1, nsyms) \
            + struct.pack("<II", 0, 0)
    off += len(hash_b)
    symtab_off = off
    symtab = bytearray(b"\x00" * 24)
    for so in sym_offs:
        symtab += struct.pack("<IBBHQQ", so, 0x12, 0, 0, 0, 0)
    off += len(symtab)
    strtab_off = off
    off += len(strtab)
    dyn_off = off
    dyn_entries = []
    for no in needed_offs:
        dyn_entries.append((1, no))
    hash_tag = 0x6FFFFEF5 if gnu_hash else 4
    dyn_entries += [(5, VADDR + strtab_off), (6, VADDR + symtab_off),
                    (10, len(strtab)), (11, 24),
                    (hash_tag, VADDR + hash_off), (0, 0)]
    dyn_b = b"".join(struct.pack("<qQ", t, v) for t, v in dyn_entries)
    off += len(dyn_b)
    # Optional .symtab sections (static-binary case)
    extra_b, shoff_v = b"", 0
    shentsize_v = shnum_v = shstrndx_v = 0
    if symtab_syms:
        st2 = bytearray(b"\x00")
        soff2 = {}
        for s in symtab_syms:
            soff2[s] = len(st2)
            st2.extend(s.encode() + b"\x00")
        sym2 = bytearray(b"\x00" * 24)
        for s in symtab_syms:
            sym2 += struct.pack("<IBBHQQ", soff2[s], 0x12, 0, 1, 0, 0)
        shstr = bytearray(b"\x00")
        shn = {}
        for nm in (".symtab", ".strtab", ".shstrtab"):
            shn[nm] = len(shstr)
            shstr.extend(nm.encode() + b"\x00")
        sym2_off = off
        st2_off = sym2_off + len(sym2)
        shstr_off = st2_off + len(st2)
        shoff_v = shstr_off + len(shstr)
        pad = (-shoff_v) % 8
        shoff_v += pad

        def shdr(nm, typ, o, sz, link, info, al, ent):
            return struct.pack("<IIQQQQIIQQ", nm, typ, 0, 0,
                               o, sz, link, info, al, ent)
        shdrs = b"\x00" * 64
        shdrs += shdr(shn[".symtab"], 2, sym2_off, len(sym2),
                      2, 1, 8, 24)
        shdrs += shdr(shn[".strtab"], 3, st2_off, len(st2),
                      0, 0, 1, 0)
        shdrs += shdr(shn[".shstrtab"], 3, shstr_off,
                      len(shstr), 0, 0, 1, 0)
        extra_b = bytes(sym2) + bytes(st2) + bytes(shstr) \
            + b"\x00" * pad + shdrs
        shentsize_v, shnum_v, shstrndx_v = 64, 4, 3
    total = off + len(extra_b)
    def phdr(p_type, p_off, p_va, p_sz, flags=5):
        return struct.pack("<IIQQQQQQ", p_type, flags, p_off,
                           p_va, p_va, p_sz, p_sz, 0x1000)

    phdrs = phdr(1, 0, VADDR, total)
    if interp:
        phdrs += phdr(3, interp_off, VADDR + interp_off,
                      len(interp_b), 4)
    phdrs += phdr(2, dyn_off, VADDR + dyn_off, len(dyn_b), 6)
    if gnu_abi:
        phdrs += phdr(4, note_off, VADDR + note_off, len(note_b), 4)
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    ehdr = ident + struct.pack(
        "<HHIQQQIHHHHHH", 3, machine, 1, VADDR + 0x1000,
        ehdr_sz, shoff_v, 0, ehdr_sz, phdr_sz, nph,
        shentsize_v, shnum_v, shstrndx_v)
    return ehdr + phdrs + interp_b + note_b + hash_b + bytes(symtab) \
        + bytes(strtab) + dyn_b + extra_b


class TestChecker(unittest.TestCase):
    def test_qnx_elf_compatible(self):
        r = check_elf(parse_elf(build_elf()))
        self.assertEqual(r.verdict, "COMPATIBLE")
        self.assertGreaterEqual(r.score, 85)
        self.assertFalse([x for x in r.findings
                          if x.severity == "ERROR"])

    def test_glibc_elf_incompatible(self):
        data = build_elf(
            machine=62, interp="/lib64/ld-linux-x86-64.so.2",
            needed=("libc.so.6",),
            undef_syms=("__libc_start_main",
                        "gnu_get_libc_version", "printf"))
        r = check_elf(parse_elf(data))
        self.assertEqual(r.verdict, "INCOMPATIBLE")
        codes = {x.code for x in r.findings}
        self.assertIn("GLIBC_LIBC", codes)
        self.assertIn("GLIBC_SYMBOLS", codes)

    def test_unsupported_arch(self):
        r = check_elf(parse_elf(build_elf(machine=243)))
        self.assertEqual(r.verdict, "INCOMPATIBLE")
        self.assertIn("UNSUPPORTED_ARCH",
                      {x.code for x in r.findings})

    def test_determinism(self):
        data = build_elf()
        r1 = check_elf(parse_elf(data))
        r2 = check_elf(parse_elf(data))
        self.assertEqual(render_json(r1, "x"), render_json(r2, "x"))
        self.assertEqual(render_text(r1, "x"), render_text(r2, "x"))

    def test_bad_magic(self):
        with self.assertRaises(ElfError):
            parse_elf(b"not an elf")

    def test_gnu_abi_warn(self):
        r = check_elf(parse_elf(build_elf(gnu_abi=True)))
        self.assertIn("GNU_ABI_TAG", {x.code for x in r.findings})

    def test_gnu_hash_count(self):
        syms = ("printf", "malloc", "free", "strcmp",
                "__cxa_finalize")
        info = parse_elf(build_elf(undef_syms=syms, gnu_hash=True))
        self.assertEqual(info.undefined_symbols, sorted(syms))

    def test_static_glibc_symtab(self):
        data = build_elf(interp=None, needed=(), undef_syms=(),
                         symtab_syms=("__libc_start_main",
                                      "printf", "main"))
        info = parse_elf(data)
        self.assertIn("__libc_start_main", info.symtab_symbols)
        r = check_elf(info)
        self.assertEqual(r.verdict, "INCOMPATIBLE")
        self.assertIn("GLIBC_STATIC", {x.code for x in r.findings})


class TestMkgen(unittest.TestCase):
    def test_gen_makefile(self):
        files = generate_project("demo", ["main.c"], "aarch64le", ["m"])
        self.assertIn("qconfig.mk", files["Makefile"])
        self.assertIn("standard.mk", files["Makefile"])
        cm = files["aarch64le/common.mk"]
        self.assertIn("NAME=demo", cm)
        self.assertIn("LIBS+=m", cm)

    def test_validate_bad_mk(self):
        f = validate_makefile("all:\n\tgcc -o x x.c\n")
        codes = {x.code: x.severity for x in f}
        self.assertEqual(codes.get("MK_NO_QNX_HOST"), "ERROR")
        self.assertEqual(codes.get("MK_GCC_NOT_QCC"), "WARN")

    def test_validate_good_mk(self):
        files = generate_project("demo", ["main.c"], "aarch64le", ["m"])
        text = files["Makefile"] + files["aarch64le/common.mk"]
        f = validate_makefile(text)
        self.assertFalse([x for x in f if x.severity == "ERROR"])

    def test_cmake_toolchain(self):
        t = generate_cmake_toolchain("aarch64le")
        self.assertIn("CMAKE_SYSTEM_NAME QNX", t)
        self.assertIn("qcc", t)
        self.assertIn("gcc_ntoaarch64le", t)


class TestCli(unittest.TestCase):
    def test_cli_check_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "good")
            bad = os.path.join(d, "bad")
            with open(good, "wb") as fh:
                fh.write(build_elf())
            with open(bad, "wb") as fh:
                fh.write(build_elf(
                    machine=62,
                    interp="/lib64/ld-linux-x86-64.so.2",
                    needed=("libc.so.6",),
                    undef_syms=("__libc_start_main",)))
            self.assertEqual(cli.main(["check", good]), 0)
            self.assertEqual(cli.main(
                ["check", bad, "--fail-on-incompatible"]), 1)
            self.assertEqual(cli.main(["check", bad]), 0)


if __name__ == "__main__":
    unittest.main()
