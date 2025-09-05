#!/bin/python3
"""
Упаковка проекта в exe
"""

from unitools import cd_up_get__autor__, run_proc_unitools

__author__ = cd_up_get__autor__()

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("pack_from_nuitka")
    # run_proc_unitools("pack_from_pyinstaller")
