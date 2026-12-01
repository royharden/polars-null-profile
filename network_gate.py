"""Linux process-tree network denial; run before importing the checker."""
import ctypes
import errno
import json
import os
from pathlib import Path
import socket
import subprocess
import sys


def deny_network():
    if sys.platform != "linux":
        raise RuntimeError("unsupported policy platform")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
        raise RuntimeError("no_new_privs failed")
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                    ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("policy allocation failed")
    try:
        for name in (b"connect", b"bind", b"sendto", b"sendmsg", b"sendmmsg",
                     b"io_uring_setup"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number < 0 or lib.seccomp_rule_add(
                    context, 0x00050000 | errno.EACCES, number, 0):
                raise RuntimeError("policy rule failed")
        if lib.seccomp_load(context):
            raise RuntimeError("policy installation failed")
    finally:
        lib.seccomp_release(context)


def canaries():
    # socket() must succeed; only the policy-denied operation counts as proof.
    for family, address in ((socket.AF_INET, ("127.0.0.1", 0)),
                            (socket.AF_INET6, ("::1", 0))):
        for operation in ("connect", "bind"):
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(1)
                try:
                    getattr(sock, operation)(address)
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EPERM):
                        raise RuntimeError("unproven denial") from None
                else:
                    raise RuntimeError("network operation allowed")


def verify_tree():
    deny_network()
    canaries()
    child = subprocess.run(
        [sys.executable, "-I", str(Path(__file__).resolve()), "--child"],
        capture_output=True, text=True, timeout=15, check=False,
        env={"PATH": os.defpath, "HOME": os.environ["HOME"],
             "TMPDIR": os.environ["TMPDIR"]},
    )
    if child.returncode != 0 or child.stdout != "denied\n" or child.stderr:
        raise RuntimeError("unproven policy inheritance")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--child"]:
            canaries()  # Deliberately do not install policy in the child.
            print("denied")
        elif sys.argv[1:] == ["--probe"]:
            verify_tree()
            print(json.dumps({"connect": "denied", "bind": "denied",
                              "inheritance": "verified"}, sort_keys=True))
        else:
            raise RuntimeError("unsupported invocation")
    except Exception:
        print('{"error":"checker_error","status":"error"}')
        sys.exit(2)
