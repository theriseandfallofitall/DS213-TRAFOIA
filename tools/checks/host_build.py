"""Build firmware sources as a shared library for PC tests."""
import ctypes
import os
import shutil
import subprocess
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
APP = os.path.join(ROOT, "DS213-TRAFOIA", "Program", "APP")
CC = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
NO_CC = "no host C compiler (gcc/clang) found"


class HostLib:
    def __init__(self, *sources, flags=("-Wall", "-Wextra", "-Werror")):
        self.tmp = tempfile.mkdtemp(prefix="ds213-")
        lib = os.path.join(self.tmp, "fw" + (".dll" if os.name == "nt" else ".so"))
        # The sources need no C runtime start-up, and some MinGW installs lack it.
        extra = ["-nostartfiles", "-Wl,--entry=0"] if os.name == "nt" else ["-fPIC"]
        subprocess.run([CC, *extra, "-shared", "-O1", *flags, "-o", lib,
                        *(os.path.join(APP, source) for source in sources)],
                       check=True, timeout=60)
        if os.name == "nt":
            os.add_dll_directory(os.path.dirname(CC))
        self.c = ctypes.CDLL(lib)

    def close(self):
        handle = self.c._handle
        del self.c
        if os.name == "nt":
            ctypes.windll.kernel32.FreeLibrary(ctypes.c_void_p(handle))
        shutil.rmtree(self.tmp, ignore_errors=True)
