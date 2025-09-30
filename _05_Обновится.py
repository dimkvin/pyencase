#!/bin/python3
"""
Устанавливает пакеты из ./requirements.txt с помощью pip (можно ещё как аргумент какой-нибудь другой указать)
"""
import sys
from _00_Жмать_сюда import run_proc_unitools  # pyright: ignore[reportImplicitRelativeImport]

if __name__ == "__main__":
    
    run_proc_unitools("pip_install_requiments", *sys.argv)
