#!/bin/python3
"""
Скидывает на мою флешку
"""

from .unitools import cd_up_get__autor__, run_proc_unitools  # pyright: ignore[reportUnknownVariableType]

__author__ = cd_up_get__autor__()

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("gen_url_vsix")