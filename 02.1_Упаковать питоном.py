#!/bin/python3
"""
Упаковка проекта в exe
"""

import sys

from unitools import run_proc_unitools  # pyright: ignore[reportImplicitRelativeImport]

__author__ = run_proc_unitools('cd_up_get__autor__')

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("pack_from_pyinstaller", *sys.argv[1:])
