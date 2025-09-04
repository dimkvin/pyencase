#!/bin/python3
"""
Конвертация всех моих ui файлов
"""

from unitools import cd_up_get__autor__, run_proc_unitools


__author__ = cd_up_get__autor__()

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("convert_ui")
