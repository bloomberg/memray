import subprocess

from setuptools import Extension
from setuptools import setup

# Compile the shared library before building the extension. It must be PIC.
subprocess.run(
    [
        "gcc",
        "-shared",
        "-fPIC",
        "-o",
        "sharedlibs/sharedlib.so",
        "sharedlibs/sharedlib.c",
    ],
    check=True,
)


setup(
    name="ext",
    version="1.0",
    ext_modules=[
        Extension(
            "ext",
            sources=["ext.c"],
            extra_link_args=["-Wl,-rpath,$ORIGIN/sharedlibs"],
        )
    ],
)
