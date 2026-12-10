"""QNX 8.0 knowledge base for qnxcompat."""

QNX_SUPPORTED_MACHINES = {
    183: "aarch64le", 62: "x86_64", 40: "armle-v7", 3: "x86",
}

# QNX binaries typically point PT_INTERP at ldqnx.
QNX_INTERPRETERS = {"ldqnx.so.2", "/usr/lib/ldqnx.so.2", "ldqnx.so.1"}
LINUX_INTERPRETERS = ("ld-linux", "ld-musl", "/lib64/ld-", "/lib/ld-")

QNX_SYSTEM_LIBS = {
    "libc", "libm", "libsocket", "libdl", "librt",
    "libpthread", "libstdc++", "libc++", "libgcc_s",
    "libatomic", "libssl", "libcrypto", "libz",
    "libiconv", "libintl", "libscreen", "libasound",
    "libusbdi", "libpci", "libdvr", "libcamapi",
    "libmedia", "libslog2", "libtrace", "libmme",
    "libpps", "libnetdrvr", "liblog2", "libbcm",
    "libnvpair", "libqdb",
}

LIBC_SONAMES_QNX = {"libc.so.4", "libc.so"}
LIBC_SONAMES_GLIBC = {"libc.so.6"}
LIBC_SONAMES_MUSL = {"libc.musl-aarch64.so.1", "libc.musl-x86_64.so.1"}

GLIBC_VERSION_PREFIXES = ("GLIBC_",)

QNX_COMPILER_VARIANTS = {
    "aarch64le": "gcc_ntoaarch64le",
    "x86_64": "gcc_ntox86_64",
    "armle-v7": "gcc_ntoarmv7le",
    "x86": "gcc_ntox86",
}

# Symbols present in glibc but not in QNX libc.
GLIBC_ONLY_SYMBOLS = {
    "__libc_start_main", "__libc_csu_init",
    "gnu_get_libc_version", "gnu_get_libc_release",
    "__ctype_b_loc", "__ctype_tolower_loc",
    "__ctype_toupper_loc", "__errno_location",
    "__h_errno_location", "obstack_init", "argp_parse",
    "error_at_line", "program_invocation_name",
    "__progname", "backtrace_symbols_fd", "malloc_trim",
}
GLIBC_ONLY_SYMBOLS |= {
    "mallopt", "getauxval", "dlvsym", "__register_atfork",
    "canonicalize_file_name", "strchrnul", "rawmemchr",
    "mempcpy", "versionsort", "scandir64", "alphasort64",
    "fopencookie", "open_memstream", "qsort_r",
    "pthread_attr_setaffinity_np", "sched_getcpu",
    "inotify_init", "epoll_create", "eventfd",
}

# QNX Neutrino API symbols: positive evidence of a QNX build.
QNX_SPECIFIC_SYMBOLS = {
    "ChannelCreate", "ChannelCreate_r", "ConnectAttach",
    "ConnectDetach", "MsgSend", "MsgSend_r", "MsgReceive",
    "MsgReply", "MsgRead", "MsgWrite", "PulseCreate",
    "TimerCreate", "TimerSettime", "InterruptAttach",
    "InterruptWait", "ThreadCtl", "procmgr_daemon",
    "slog2_register", "slog2c", "name_attach", "name_open",
}
QNX_SPECIFIC_SYMBOLS |= {
    "resmgr_attach", "iofunc_attr_init", "dispatch_create",
    "ClockTime", "SyncMutexLock", "SyncCondvarWait",
    "MsgInfo", "ConnectServerInfo", "TimerInfo",
}
