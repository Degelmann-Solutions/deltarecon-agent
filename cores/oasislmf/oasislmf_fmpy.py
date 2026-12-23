"""The program ``fmpy`` of a call of the core: the financial module of the state under test.

    <interpreter of the pinned environment> -s oasislmf_fmpy.py STATE [ARGUMENTS OF fmpy]

An installed core has a start script of this name. The environment holds no installed core, so
the wrapper named ``fmpy`` (see ``oasislmf_worker``) starts this script, which does what the start
script does, ``oasislmf.pytools.fmpy:main``, with the package in the folder ``STATE``. Two things
differ:

- A program behind it in the pipe that ends early ends this one by the signal SIGPIPE, as it ends a
  compiled program, and not with an exception. So the worker can tell the program that failed from
  the one that only follows.
- numba stores what it compiles beside the source, to be read by later processes. Storing takes a
  lock here. Without it two processes that store at once can give two versions of a function the same
  file, and a later process then runs the code of the one with the types of the other.

It runs on Python 3.8 and imports the standard library, the core, and numba where the core does.
"""
import fcntl
import importlib
import os
import signal
import sys

STORE_LOCK = "oasislmf-adapter.lock"  # in the folder that holds the stored functions of a module


def lock_store():
    """Let one process at a time store a compiled function in a folder. Reading takes no lock: numba
    writes each file under another name and renames it."""
    caching = importlib.import_module("numba.core.caching")
    save = caching.IndexDataCacheFile.save

    def locked(self, key, data):
        with open(os.path.join(self._cache_path, STORE_LOCK), "a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)  # until the file is closed
            save(self, key, data)

    caching.IndexDataCacheFile.save = locked


def main():
    state = sys.argv.pop(1)
    sys.argv[0] = "fmpy"
    sys.path[0] = state  # in place of the folder of this script
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    fmpy = importlib.import_module("oasislmf.pytools.fmpy")
    if "numba" in sys.modules:  # importing the core compiles nothing, so nothing is stored before this
        lock_store()
    return fmpy.main()


if __name__ == "__main__":
    sys.exit(main())
