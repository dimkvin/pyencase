#!/bin/python3
"""
Упаковка проекта в exe
"""

from _00_Жмать_сюда import run_proc_unitools  # pyright: ignore[reportImplicitRelativeImport]

if __name__ == "__main__":
    
    run_proc_unitools("pack_from_pyinstaller")  # pyright: ignore[reportUnusedCallResult]
