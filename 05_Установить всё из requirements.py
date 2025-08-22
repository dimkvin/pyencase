#!/bin/python3
"""
Устанавливает пакеты из моего requirements.txt с помощью pip
"""

from pytools import unitools

__author__ = unitools.cd_up_get__autor__()

if __name__ == "__main__":

    unitools.run_proc_unitools("print_author_info")

    unitools.run_proc_unitools("pip_install_requiments")
