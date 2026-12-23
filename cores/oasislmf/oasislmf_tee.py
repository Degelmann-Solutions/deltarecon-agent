"""The program ``tee`` of a call of the core: copy the standard input to the standard output and to
every file named.

    <interpreter of the pinned environment> -I -S oasislmf_tee.py [FILE ...]

The core sends every stream of losses through ``tee``. This one stands in for that of the machine,
whose behaviour on a broken pipe differs from one edition to the next. It writes every byte or ends
with a status other than 0: a write that fails raises, and a program behind it that ends early
ends it by the signal SIGPIPE. It runs on Python 3.8 and uses the standard library alone.
"""
import os
import signal
import sys


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    targets = [1, *(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666) for name in sys.argv[1:])]
    while True:
        part = os.read(0, 1 << 16)
        if not part:
            break
        for target in targets:
            rest = memoryview(part)
            while rest:
                rest = rest[os.write(target, rest):]
    for target in targets:  # some file systems report a write that failed only here
        os.close(target)


if __name__ == "__main__":
    main()
