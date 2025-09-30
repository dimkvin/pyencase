#!/bin/python3
"""
Скрипт для людей с ограниченной ответственностью - кнопка 'дай мне программу'
"""

from _00_Жмать_сюда import run_proc_unitools  # pyright: ignore[reportImplicitRelativeImport]

if __name__ == "__main__":
    
    run_proc_unitools("upgrade_and_pack")  # pyright: ignore[reportUnusedCallResult]
