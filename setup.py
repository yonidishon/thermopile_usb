"""Build script for Cython-compiled thermopile_usb package.

Run:
    python setup.py bdist_wheel

The resulting wheel contains compiled .so/.pyd extensions for usb_reader and
readers -- no Python source is included for these modules.
"""
from pathlib import Path
from setuptools import setup, find_packages
from Cython.Build import cythonize

src = Path("src")

ext_modules = cythonize(
    [
        str(src / "thermopile_usb" / "usb_reader.py"),
        str(src / "thermopile_usb" / "readers.py"),
    ],
    compiler_directives={
        "language_level": "3",
        "embedsignature": True,
    },
    build_dir="build",
)

setup(
    name="thermopile-usb",
    package_dir={"": "src"},
    packages=find_packages(where="src"),
    ext_modules=ext_modules,
    package_data={
        # Exclude .py source for compiled modules; include everything else.
        "thermopile_usb": ["*.pyi", "py.typed", "*.rules"],
    },
    exclude_package_data={
        "thermopile_usb": ["usb_reader.py", "readers.py"],
    },
)
