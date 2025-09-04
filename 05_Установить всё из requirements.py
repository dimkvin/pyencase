#!/bin/python3
"""
Устанавливает пакеты из моего requirements.txt с помощью pip
"""

from unitools import cd_up_get__autor__, run_proc_unitools

__author__ = cd_up_get__autor__()

if __name__ == "__main__":

    run_proc_unitools("print_author_info")

    run_proc_unitools("pip_install_requiments")
