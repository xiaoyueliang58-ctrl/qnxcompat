"""Minimal ELF parser (stdlib struct only)."""
import struct
from dataclasses import dataclass, field


class ElfError(Exception):
    pass


MACHINE_NAMES = {
    3: "x86", 8: "MIPS", 20: "PowerPC", 40: "ARM",
    62: "x86-64", 183: "AArch64", 243: "RISC-V",
}


@dataclass
class ElfInfo:
    elf_class: int = 64
    endianness: str = "little"
    e_type: int = 0
    e_machine: int = 0
    e_machine_name: str = "unknown"
    interpreter: object = None
    needed_libs: list = field(default_factory=list)
    soname: object = None
    rpaths: list = field(default_factory=list)
    undefined_symbols: list = field(default_factory=list)
    symtab_symbols: list = field(default_factory=list)
    defined_symbols_count: int = 0
    gnu_notes: list = field(default_factory=list)
    has_gnu_property: bool = False
    is_pie: bool = False
    entry_point: int = 0


PT_LOAD, PT_DYNAMIC, PT_INTERP, PT_NOTE = 1, 2, 3, 4
PT_GNU_PROPERTY = 0x6474E553
DT_NULL, DT_NEEDED, DT_HASH, DT_STRTAB = 0, 1, 4, 5
DT_SYMTAB, DT_STRSZ, DT_SYMENT = 6, 10, 11
DT_SONAME, DT_RPATH, DT_RUNPATH = 14, 15, 29
DT_GNU_HASH = 0x6FFFFEF5


def _need(data, off, size, what):
    if off < 0 or off + size > len(data):
        raise ElfError("truncated %s" % what)


def _cstr(data, off):
    if off < 0 or off >= len(data):
        return ""
    end = data.find(b"\x00", off)
    if end < 0:
        end = len(data)
    return data[off:end].decode("utf-8", "replace")


def _gnu_hash_count(data, goff, en, is64):
    if goff is None or goff + 16 > len(data):
        return 0
    nb, symoff, bsz, _sh = struct.unpack_from(
        en + "IIII", data, goff)
    boff = goff + 16 + bsz * (8 if is64 else 4)
    if boff + 4 * nb > len(data):
        return 0
    buckets = struct.unpack_from(en + "%dI" % nb, data, boff) \
        if nb else ()
    m = max(buckets) if buckets else 0
    if m == 0:
        return symoff
    idx = m - symoff
    if idx < 0:
        return 0
    coff = boff + 4 * nb
    walked = 0
    while True:
        o = coff + (idx + walked) * 4
        if o + 4 > len(data):
            return 0
        val, = struct.unpack_from(en + "I", data, o)
        walked += 1
        if val & 1:
            break
    return m + walked


def _parse_symtab(data, en, is64, shoff, shentsize, shnum):
    try:
        exp = 64 if is64 else 40
        if not shoff or shentsize < exp:
            return []
        if shoff + exp > len(data):
            return []
        if shnum == 0:
            so = shoff + (32 if is64 else 20)
            fmt = en + ("Q" if is64 else "I")
            sz = 8 if is64 else 4
            if so + sz > len(data):
                return []
            shnum, = struct.unpack_from(fmt, data, so)
        if shnum <= 0 or shnum > 10000:
            return []
        if shoff + shnum * shentsize > len(data):
            return []
        secs = []
        for i in range(shnum):
            o = shoff + i * shentsize
            if is64:
                v = struct.unpack_from(en + "IIQQQQIIQQ", data, o)
            else:
                v = struct.unpack_from(en + "IIIIIIIIII", data, o)
            secs.append(v)
        names = []
        for v in secs:
            if v[1] != 2:  # SHT_SYMTAB
                continue
            s_off, s_size, s_link, s_ent = v[4], v[5], v[6], v[9]
            sym_exp = 24 if is64 else 16
            if s_ent < sym_exp or s_link >= len(secs):
                return []
            if s_off + s_size > len(data):
                return []
            sv = secs[s_link]
            t_off, t_size = sv[4], sv[5]
            if t_off + t_size > len(data):
                return []
            count = s_size // s_ent
            for j in range(count):
                o = s_off + j * s_ent
                nm, = struct.unpack_from(en + "I", data, o)
                if nm == 0 or nm >= t_size:
                    continue
                s = _cstr(data, t_off + nm)
                if s:
                    names.append(s)
                if len(names) >= 20000:
                    break
        return sorted(set(names))[:20000]
    except (struct.error, IndexError, OverflowError):
        return []


def parse_elf(data):
    if len(data) < 16 or data[:4] != b"\x7fELF":
        raise ElfError("not an ELF file (bad magic)")
    ei_class, ei_data = data[4], data[5]
    if ei_class not in (1, 2):
        raise ElfError("unknown ELF class %d" % ei_class)
    if ei_data not in (1, 2):
        raise ElfError("unknown ELF encoding %d" % ei_data)
    is64 = ei_class == 2
    en = "<" if ei_data == 1 else ">"
    info = ElfInfo(elf_class=64 if is64 else 32,
                   endianness="little" if ei_data == 1 else "big")
    if is64:
        _need(data, 16, 48, "ELF header")
        vals = struct.unpack_from(en + "HHIQQQIHHHHHH", data, 16)
        (info.e_type, info.e_machine, _ver, info.entry_point,
         phoff, shoff, _flags, _eh, phentsize, phnum,
         shentsize, shnum, _shstrndx) = vals
    else:
        _need(data, 16, 36, "ELF header")
        vals = struct.unpack_from(en + "HHIIIIIHHHHHH", data, 16)
        (info.e_type, info.e_machine, _ver, info.entry_point,
         phoff, shoff, _flags, _eh, phentsize, phnum,
         shentsize, shnum, _shstrndx) = vals
    info.e_machine_name = MACHINE_NAMES.get(info.e_machine,
                                            "machine-%d" % info.e_machine)
    loads, dyn, notes = [], None, []
    interp_off = None
    if phoff and phnum:
        exp = 56 if is64 else 32
        if phentsize < exp:
            raise ElfError("bad program header size")
        for i in range(phnum):
            off = phoff + i * phentsize
            _need(data, off, exp, "program header")
            if is64:
                p_type, _pf, p_off, p_va, _pa, p_fsz, _msz, _al = \
                    struct.unpack_from(en + "IIQQQQQQ", data, off)
            else:
                p_type, p_off, p_va, _pa, p_fsz, _msz, _pf, _al = \
                    struct.unpack_from(en + "IIIIIIII", data, off)
            if p_type == PT_LOAD:
                loads.append((p_va, p_off, p_fsz))
            elif p_type == PT_INTERP:
                interp_off = (p_off, p_fsz)
            elif p_type == PT_DYNAMIC:
                dyn = (p_off, p_fsz)
            elif p_type == PT_NOTE:
                notes.append((p_off, p_fsz))
            elif p_type == PT_GNU_PROPERTY:
                info.has_gnu_property = True
    if interp_off:
        o, sz = interp_off
        _need(data, o, sz, "interpreter")
        info.interpreter = _cstr(data, o)
    info.is_pie = info.e_type == 3 and info.interpreter is not None

    def va2off(va):
        for lva, loff, lsz in loads:
            if lva <= va < lva + lsz:
                return loff + (va - lva)
        return va if 0 <= va < len(data) else None
    # GNU notes from PT_NOTE
    for noff, nsz in notes:
        pos, end = noff, noff + nsz
        while pos + 12 <= end and pos + 12 <= len(data):
            namesz, descsz, ntype = struct.unpack_from(
                en + "III", data, pos)
            name = _cstr(data, pos + 12)
            if name == "GNU" and ntype == 1:
                info.gnu_notes.append("GNU_ABI_TAG")
            elif name == "GNU" and ntype == 3:
                info.gnu_notes.append("GNU_BUILD_ID")
            step = 12 + ((namesz + 3) & ~3) + ((descsz + 3) & ~3)
            if step <= 0:
                break
            pos += step
    info.gnu_notes = sorted(set(info.gnu_notes))

    info.symtab_symbols = _parse_symtab(
        data, en, is64, shoff, shentsize, shnum)

    if dyn is None:
        return info
    doff, dsz = dyn
    esz = 16 if is64 else 8
    fmt = en + ("qQ" if is64 else "iI")
    tags = {}
    needed_offs = []
    pos = doff
    while pos + esz <= doff + dsz and pos + esz <= len(data):
        tag, val = struct.unpack_from(fmt, data, pos)
        pos += esz
        if tag == DT_NULL:
            break
        if tag == DT_NEEDED:
            needed_offs.append(val)
        else:
            tags[tag] = val
    strtab = va2off(tags.get(DT_STRTAB, 0)) if DT_STRTAB in tags else None
    strsz = tags.get(DT_STRSZ, 0)
    def dstr(o):
        if strtab is None or o >= strsz and strsz:
            return ""
        return _cstr(data, strtab + o)

    info.needed_libs = [dstr(o) for o in needed_offs if dstr(o)]
    if DT_SONAME in tags:
        info.soname = dstr(tags[DT_SONAME]) or None
    for t in (DT_RPATH, DT_RUNPATH):
        if t in tags:
            v = dstr(tags[t])
            if v:
                info.rpaths.extend(v.split(":"))
    # Symbol table
    nsyms = 0
    if DT_HASH in tags:
        hoff = va2off(tags[DT_HASH])
        if hoff is not None and hoff + 8 <= len(data):
            _nb, nsyms = struct.unpack_from(en + "II", data, hoff)
    elif DT_GNU_HASH in tags:
        nsyms = _gnu_hash_count(
            data, va2off(tags[DT_GNU_HASH]), en, is64)
    if DT_SYMTAB in tags and nsyms:
        soff = va2off(tags[DT_SYMTAB])
        syment = tags.get(DT_SYMENT, 24 if is64 else 16)
        undef, defined = [], 0
        if soff is not None:
            for i in range(nsyms):
                o = soff + i * syment
                if o + syment > len(data):
                    break
                if is64:
                    st_name, _si, _so, st_shndx = struct.unpack_from(
                        en + "IBBH", data, o)
                else:
                    st_name, _sv, _ssz, _si, _so, st_shndx = \
                        struct.unpack_from(en + "IIIBBH", data, o)
                name = dstr(st_name)
                if st_shndx == 0:
                    if name:
                        undef.append(name)
                else:
                    defined += 1
            info.undefined_symbols = sorted(set(undef))
            info.defined_symbols_count = defined
    return info
