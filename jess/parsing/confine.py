"""
Giving up all but computing (tech §2.9): after `confine`, this process has its memory and its open pipes, and no more.

A seccomp filter lets through the system calls listed here alone. Any other fails: opening a file, a socket, starting a
program, touching another process. It can't be taken back, and holds for every thread. Where the filter can't be put in
place, as on another system than Linux, this raises, and nothing is read.
"""

import ctypes
import os
import platform
import resource
import struct
import sys
from dataclasses import dataclass

_ALLOW, _REFUSE, _KILL = 0x7FFF0000, 0x00050000 | 1, 0x80000000  # `| 1`: with EPERM
_LOAD, _JUMP_IF_EQUAL, _RETURN = 0x20, 0x15, 0x06
_NUMBER_AT, _ARCH_AT = 0, 4
_SET_NO_NEW_PRIVS, _SET_MODE_FILTER, _ALL_THREADS = 38, 1, 1


@dataclass(frozen=True)
class _Machine:
    """`arch`: as the kernel names it. A call made in another machine's way, such as a 32-bit one, kills the process."""

    arch: int
    seccomp: int
    allowed: tuple[int, ...]


# What a program needs to compute and to use the pipes it has, in this order:
#   read, write, close, fstat, lseek, mmap, mprotect, munmap, brk, rt_sigaction, rt_sigprocmask, rt_sigreturn,  # noqa: ERA001
#   mremap, sched_yield, madvise, nanosleep, getpid, exit, gettimeofday, sysinfo, sigaltstack, gettid, futex,
#   clock_gettime, clock_getres, clock_nanosleep, exit_group, getrandom, and on x86_64 time
_MACHINES = {
    "x86_64": _Machine(
        0xC000003E,
        317,
        (
            *(0, 1, 3, 5, 8, 9, 10, 11, 12, 13, 14, 15, 25, 24, 28, 35, 39, 60, 96, 99, 131, 186, 202, 228, 229, 230),
            *(231, 318, 201),
        ),
    ),
    "aarch64": _Machine(
        0xC00000B7,
        277,
        (
            *(63, 64, 57, 80, 62, 222, 226, 215, 214, 134, 135, 139, 216, 124, 233, 101, 172, 93, 169, 179, 132, 178),
            *(98, 113, 114, 115, 94, 278),
        ),
    ),
}


class CantConfineError(Exception):
    pass


class _Program(ctypes.Structure):
    _fields_ = (("length", ctypes.c_ushort), ("filter", ctypes.c_void_p))


def limit(memory_bytes: int, cpu_seconds: int) -> None:
    """What the kernel counts. First of all, so that the parsers' own code is under it too."""
    for what, most in (
        (resource.RLIMIT_AS, memory_bytes),
        (resource.RLIMIT_CPU, cpu_seconds),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NOFILE, 64),
    ):
        hard = resource.getrlimit(what)[1]
        most_of_all = most if hard == resource.RLIM_INFINITY else min(most, hard)
        resource.setrlimit(what, (most_of_all, most_of_all))


def confine() -> None:
    """For good. Every module and codec used after must be there already: no file can be opened any more."""
    machine = _MACHINES.get(platform.machine())
    if sys.platform != "linux" or machine is None or struct.calcsize("P") != 8:  # noqa: PLR2004 - 64 bits
        raise CantConfineError
    os.closerange(3, 64)
    code = _filter(machine)
    lines = ctypes.create_string_buffer(code, len(code))
    program = _Program(len(code) // 8, ctypes.cast(lines, ctypes.c_void_p))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    if libc.prctl(_SET_NO_NEW_PRIVS, *(ctypes.c_ulong(each) for each in (1, 0, 0, 0))) != 0:
        raise CantConfineError
    number, mode, flags = (ctypes.c_long(each) for each in (machine.seccomp, _SET_MODE_FILTER, _ALL_THREADS))
    if libc.syscall(number, mode, flags, ctypes.byref(program)) != 0:
        raise CantConfineError


def _filter(machine: _Machine) -> bytes:
    """Of the BPF instructions (code, jump if true, jump if false, value), each jump over that many of the next."""
    count = len(machine.allowed)
    lines = [
        (_LOAD, 0, 0, _ARCH_AT),
        (_JUMP_IF_EQUAL, 1, 0, machine.arch),
        (_RETURN, 0, 0, _KILL),
        (_LOAD, 0, 0, _NUMBER_AT),
        *((_JUMP_IF_EQUAL, count - at, 0, number) for at, number in enumerate(machine.allowed)),
        (_RETURN, 0, 0, _REFUSE),
        (_RETURN, 0, 0, _ALLOW),
    ]
    return b"".join(struct.pack("HBBI", *line) for line in lines)
