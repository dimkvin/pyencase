#!/bin/python3
"""
Скидывает на мою флешку
"""

from pytools import unitools

__author__ = unitools.cd_up_get__autor__()

if __name__ == "__main__":

    unitools.run_proc_unitools("print_author_info")

    unitools.run_proc_unitools("my_flash_upload")
