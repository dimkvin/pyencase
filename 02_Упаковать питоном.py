#!/bin/python3
"""
Упаковка проекта в exe
"""

from pytools import unitools

__author__ = unitools.cd_up_get__autor__()

if __name__ == "__main__":

    unitools.run_proc_unitools("print_author_info")

    # unitools.auto_pack_to_exe(Path() / "auto-py-to-exe" / "_auto-py-to-exe.json")
    unitools.run_proc_unitools("pack_to_exe")
