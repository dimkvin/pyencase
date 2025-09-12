#!/bin/python3
"""
Упаковка проекта в exe
"""

from unitools import cd_up_get__autor__, run_proc_unitools, os

__author__ = cd_up_get__autor__()

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("pack_from_pyinstaller", *os.sys.argv[1:])
