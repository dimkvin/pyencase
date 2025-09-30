#!/bin/python3
"""
Генерит ссылки на расширения
"""
from _00_Жмать_сюда import run_proc_unitools  # pyright: ignore[reportImplicitRelativeImport]

if __name__ == "__main__":
    
    run_proc_unitools("gen_url_vsix")