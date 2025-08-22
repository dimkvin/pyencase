""" Набор частоиспользуеммых функций для инструментов (скриптов) разработки"""

__version__ = "0.3"

import glob
import platform
import shutil
from pathlib import Path

from .get_and_build import (
    CompletedProcess,
    __author__,
    get_git_callbacks,
    pip_install_requiments,  # noqa: F401
    print_doc_and_result,
    run,
    run_bash,  # noqa: F401
    run_code_in_venv,
    run_in_venv,  # noqa: F401
    shell,
)

author_info = __author__


@print_doc_and_result
def cd_up_get__autor__() -> str:

    import os
    from pathlib import Path

    if Path().absolute().name != "MOSControl":
        os.chdir("..")

    global __author__
    return __author__


def run_in_myvenv():
    """НЕРЕАЛИЗОВАННАЯ ФУНКЦИЯ
    запуск скрипта в моём окружении"""
    pass


@print_doc_and_result
def func_author_info(func):

    def decorator():
        func._author = "Дмитрий (@DimeLight) | <dimkvin@ya.ru>"
        return func

    return decorator


def print_author_info(author_info=author_info):
    "Напечатать всё мои контактики"

    shell.print(author_info, shell.palette.BIWhite, shell.fillers.caption)
    from qrcode import QRCode

    qr_author_contact = QRCode()
    qr_author_contact.add_data("https://t.me/DimeLight")
    qr_author_contact.print_ascii()


@print_doc_and_result
def run_capture(command: str | list[str]) -> CompletedProcess:
    "Запуск команды с захватом заложников"

    return run(
        command.split(" ") if type(command) is str else command,
        capture_output=True,
        text=True,
    )


@print_doc_and_result
def run_proc_unitools(proc_name: str):
    "Запуск процедуры из unitools в ../.venv"

    run_code_in_venv(f'"from tools.pytools.unitools import {proc_name}; {proc_name}()"')


############ ======================== COMPILE START ======================== ############


def pack_to_exe():
    """Упаковка в exe
    вызов настроенного pyinstaller`а"""

    icon_path = str(Path("./ui/resources/icon.ico").absolute())
    "Путь к иконке"
    add_data = str(Path("./moscontrol").absolute()) + ":./moscontrol"
    "Путь к приложению и соответсвубщее расположение внутри файла"
    dist_path = str(Path("./output").absolute())
    "Папка вывода"
    main_path = str(Path("./moscontrol/__main__.py").absolute())
    "Что собираем"

    command = [
        "pyinstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--icon",
        icon_path,
        "--name",
        "MOSControl",
        "--clean",
        "--optimize",
        "2",
        f"--add-data={add_data}",
        f"--distpath={dist_path}",  # Where to put the bundled app (default: ./dist)
        main_path,
    ]

    # print(shell.palette.BBlack)

    if run(command).returncode == 0:

        print(shell.palette.NC)

        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)

    # print(shell.palette.NC)


def auto_pack_to_exe(path_to_configs: Path):
    """Упаковка в exe
    auto-py-to-exe с настройками"""

    command = ["auto-py-to-exe", "-c", path_to_configs]

    if run(command).returncode == 0:
        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)


def nuitka_interpret_and_compile(path_to_py: Path, *args: [str]):
    "Интерпретация и компиляция Nuitka`ой"

    command = ["nuitka", *args, path_to_py]

    if run(command).returncode == 0:
        shell.print("Собралось", shell.palette.BIYellow, shell.fillers.caption)


def nuitka_debug():
    "Интерпретировать и скомпилировать Nuitka`ой с моими аргументами"

    args_debug = [
        ## Options:
        # "--module",
        # Create an importable binary extension module
        # executable instead of a program. Defaults to off.
        #
        # "--mode=COMPILATION_MODE",
        # Mode in which to compile. Accelerated runs in your
        # Python installation and depends on it. Standalone
        # creates a folder with an executable contained to run
        # it. Onefile creates a single executable to deploy. App
        # is onefile except on macOS where it's not to be used.
        # Module makes a module, and package includes also all
        # sub-modules and sub-packages. Default is
        # 'accelerated'.
        #
        # "--standalone",
        # Enable standalone mode for output. This allows you to
        # transfer the created binary to other machines without
        # it using an existing Python installation. This also
        # means it will become big. It implies these option: "--
        # follow-imports" and "--python-flag=no_site". Defaults
        # to off.
        #
        "--onefile",
        # On top of standalone mode, enable onefile mode. This
        # means not a folder, but a compressed executable is
        # created and used. Defaults to off.
        #
        # "--python-flag=FLAG",
        # Python flags to use. Default is what you are using to
        # run Nuitka, this enforces a specific mode. These are
        # options that also exist to standard Python executable.
        # Currently supported: "-S" (alias "no_site"),
        # "static_hashes" (do not use hash randomization),
        # "no_warnings" (do not give Python run time warnings),
        # "-O" (alias "no_asserts"), "no_docstrings" (do not use
        # doc strings), "-u" (alias "unbuffered"), "isolated",
        # (do not load outside code) and "-m" (package mode,
        # compile as "package.__main__"). Default empty.
        #
        # "--python-debug",
        # Use debug version or not. Default uses what you are
        # using to run Nuitka, most likely a non-debug version.
        # Only for debugging and testing purposes.
        #
        # "--python-for-scons=PATH",
        # When compiling with Python 3.4 provide the path of a
        # Python binary to use for Scons. Otherwise Nuitka can
        # use what you run Nuitka with, or find Python
        # installation, e.g. from Windows registry. On Windows,
        # a Python 3.5 or higher is needed. On non-Windows, a
        # Python 2.6 or 2.7 will do as well.
        #
        # "--main=PATH",
        # If specified once, this takes the place of the
        # positional argument, i.e. the filename to compile.
        # When given multiple times, it enables "multidist" (see
        # User Manual) it allows you to create binaries that
        # depending on file name or invocation name.
        ## Control the inclusion of modules and packages in result:
        #
        # "--include-package=PACKAGE",
        # Include a whole package. Give as a Python namespace,
        # e.g. "some_package.sub_package" and Nuitka will then
        # find it and include it and all the modules found below
        # that disk location in the binary or extension module
        # it creates, and make it available for import by the
        # code. To avoid unwanted sub packages, e.g. tests you
        # can e.g. do this "--nofollow-import-to=*.tests".
        # Default empty.
        #
        # "--include-module=MODULE",
        # Include a single module. Give as a Python namespace,
        # e.g. "some_package.some_module" and Nuitka will then
        # find it and include it in the binary or extension
        # module it creates, and make it available for import by
        # the code. Default empty.
        #
        "--include-plugin-directory=moscontrol",
        # Include also the code found in that directory,
        # considering as if they are each given as a main file.
        # Overrides all other inclusion options. You ought to
        # prefer other inclusion options, that go by names,
        # rather than filenames, those find things through being
        # in "sys.path". This option is for very special use
        # cases only. Can be given multiple times. Default
        # empty.
        #
        # "--include-plugin-files=PATTERN",
        # Include into files matching the PATTERN. Overrides all
        # other follow options. Can be given multiple times.
        # Default empty.
        #
        "--prefer-source-code",
        # For already compiled extension modules, where there is
        # both a source file and an extension module, normally
        # the extension module is used, but it should be better
        # to compile the module from available source code for
        # best performance. If not desired, there is --no-
        # prefer-source-code to disable warnings about it.
        # Default off.
        ## Control the following into imported modules:
        #
        # "--follow-imports",
        # Descend into all imported modules. Defaults to on in
        # standalone mode, otherwise off.
        #
        # "--follow-import-to=MODULE/PACKAGE",
        # Follow to that module if used, or if a package, to the
        # whole package. Can be given multiple times. Default
        # empty.
        #
        # "--nofollow-import-to=MODULE/PACKAGE",
        # Do not follow to that module name even if used, or if
        # a package name, to the whole package in any case,
        # overrides all other options. This can also contain
        # patterns, e.g. "*.tests". Can be given multiple times.
        # Default empty.
        #
        # "--nofollow-imports"
        # Do not descend into any imported modules at all,
        # overrides all other inclusion options and not usable
        # for standalone mode. Defaults to off.
        #
        # "--follow-stdlib"
        # Also descend into imported modules from standard
        # library. This will increase the compilation time by a
        # lot and is also not well tested at this time and
        # sometimes won't work. Defaults to off.
        # Onefile options:
        #
        # "--onefile-tempdir-spec=ONEFILE_TEMPDIR_SPEC",
        # Use this as a folder to unpack to in onefile mode.
        # Defaults to '{TEMP}/onefile_{PID}_{TIME}', i.e. user
        # temporary directory and being non-static it's removed.
        # Use e.g. a string like
        #'{CACHE_DIR}/{COMPANY}/{PRODUCT}/{VERSION}' which is a
        # good static cache path, this will then not be removed.
        #
        # "--onefile-child-grace-time=GRACE_TIME_MS",
        # When stopping the child, e.g. due to CTRL-C or
        # shutdown, etc. the Python code gets a
        # "KeyboardInterrupt", that it may handle e.g. to flush
        # data. This is the amount of time in ms, before the
        # child it killed in the hard way. Unit is ms, and
        # default 5000.
        #
        "--onefile-no-compression",
        # When creating the onefile, disable compression of the
        # payload. This is mostly for debug purposes, or to save
        # time. Default is off.
        #
        # "--onefile-as-archive",
        # When creating the onefile, use an archive format, that
        # can be unpacked with "nuitka-onefile-unpack" rather
        # than a stream that only the onefile program itself
        # unpacks. Default is off.
        ## Data files:
        #
        # "--include-package-data=PACKAGE",
        # Include data files for the given package name. DLLs
        # and extension modules are not data files and never
        # included like this. Can use patterns the filenames as
        # indicated below. Data files of packages are not
        # included by default, but package configuration can do
        # it. This will only include non-DLL, non-extension
        # modules, i.e. actual data files. After a ":",
        # optionally a filename pattern can be given as well,
        # selecting only matching files. Examples: "--include-
        # package-data=package_name" (all files) "--include-
        # package-data=package_name:*.txt" (only certain type) ",
        # --include-package-data=package_name:some_filename.dat
        # (concrete file) Default empty.
        #
        # "--include-data-files=DESC",
        # Include data files by filenames in the distribution.
        # There are many allowed forms. With '--include-data-
        # files=/path/to/file/*.txt=folder_name/some.txt' it
        # will copy a single file and complain if it's multiple.
        # With '--include-data-
        # files=/path/to/files/*.txt=folder_name/' it will put
        # all matching files into that folder. For recursive
        # copy there is a form with 3 values that '--include-
        # data-files=/path/to/scan=folder_name/=**/*.txt' that
        # will preserve directory structure. Default empty.
        #
        # "--include-data-dir=DIRECTORY",
        # Include data files from complete directory in the
        # distribution. This is recursive. Check '--include-
        # data-files' with patterns if you want non-recursive
        # inclusion. An example would be '--include-data-
        # dir=/path/some_dir=data/some_dir' for plain copy, of
        # the whole directory. All non-code files are copied, if
        # you want to use '--noinclude-data-files' option to
        # remove them. Default empty.
        #
        # "--noinclude-data-files=PATTERN",
        # Do not include data files matching the filename
        # pattern given. This is against the target filename,
        # not source paths. So to ignore a file pattern from
        # package data for 'package_name' should be matched as
        #'package_name/*.txt'. Or for the whole directory
        # simply use 'package_name'. Default empty.
        #
        # "--include-onefile-external-data=PATTERN",
        # Include the specified data file patterns outside of
        # the onefile binary, rather than on the inside. Makes
        # only sense in case of '--onefile' compilation. First
        # files have to be specified as included with other
        # `--include-*data*` options, and then this refers to
        # target paths inside the distribution. Default empty.
        #
        # "--list-package-data=LIST_PACKAGE_DATA",
        # Output the data files found for a given package name.
        # Default not done.
        #
        # "--include-raw-dir=DIRECTORY",
        # Include raw directories completely in the
        # distribution. This is recursive. Check '--include-
        # data-dir' to use the sane option. Default empty.
        # Metadata support:
        #
        # "--include-distribution-metadata=DISTRIBUTION",
        # Include metadata information for the given
        # distribution name. Some packages check metadata for
        # presence, version, entry points, etc. and without this
        # option given, it only works when it's recognized at
        # compile time which is not always happening. This of
        # course only makes sense for packages that are included
        # in the compilation. Default empty.
        # DLL files:
        #
        # "--noinclude-dlls=PATTERN",
        # Do not include DLL files matching the filename pattern
        # given. This is against the target filename, not source
        # paths. So ignore a DLL 'someDLL' contained in the
        # package 'package_name' it should be matched as
        #'package_name/someDLL.*'. Default empty.
        #
        # "--list-package-dlls=LIST_PACKAGE_DLLS",
        # Output the DLLs found for a given package name.
        # Default not done.
        #
        # "--list-package-exe=LIST_PACKAGE_EXE",
        # Output the EXEs found for a given package name.
        # Default not done.
        # Control the warnings to be given by Nuitka:
        #
        "--warn-implicit-exceptions",
        # Enable warnings for implicit exceptions detected at
        # compile time.
        #
        "--warn-unusual-code",
        # Enable warnings for unusual code detected at compile
        # time.
        #
        "--assume-yes-for-downloads",
        # Allow Nuitka to download external code if necessary,
        # e.g. dependency walker, ccache, and even gcc on
        # Windows. To disable, redirect input from nul device,
        # e.g. "</dev/null" or "<NUL:". Default is to prompt.
        #
        # "--nowarn-mnemonic=MNEMONIC",
        # Disable warning for a given mnemonic. These are given
        # to make sure you are aware of certain topics, and
        # typically point to the Nuitka website. The mnemonic is
        # the part of the URL at the end, without the HTML
        # suffix. Can be given multiple times and accepts shell
        # pattern. Default empty.
        ## Immediate execution after compilation:
        #
        "--run",
        # Execute immediately the created binary (or import the
        # compiled module). Defaults to off.
        #
        "--debugger",
        # Execute inside a debugger, e.g. "gdb" or "lldb" to
        # automatically get a stack trace. The debugger is
        # automatically chosen unless specified by name with the
        # NUITKA_DEBUGGER_CHOICE environment variable. Defaults
        # to off.
        ## Compilation choices:
        #
        # "--user-package-configuration-file=YAML_FILENAME",
        # User provided Yaml file with package configuration.
        # You can include DLLs, remove bloat, add hidden
        # dependencies. Check the Nuitka Package Configuration
        # Manual for a complete description of the format to
        # use. Can be given multiple times. Defaults to empty.
        #
        # "--full-compat",
        # Enforce absolute compatibility with CPython. Do not
        # even allow minor deviations from CPython behavior,
        # e.g. not having better tracebacks or exception
        # messages which are not really incompatible, but only
        # different or worse. This is intended for tests only
        # and should *not* be used.
        #
        # "--file-reference-choice=FILE_MODE",
        # Select what value "__file__" is going to be. With
        # "runtime" (default for standalone binary mode and
        # module mode), the created binaries and modules, use
        # the location of themselves to deduct the value of
        # "__file__". Included packages pretend to be in
        # directories below that location. This allows you to
        # include data files in deployments. If you merely seek
        # acceleration, it's better for you to use the
        # "original" value, where the source files location will
        # be used. With "frozen" a notation "<frozen
        # module_name>" is used. For compatibility reasons, the
        # "__file__" value will always have ".py" suffix
        # independent of what it really is.
        #
        # "--module-name-choice=MODULE_NAME_MODE",
        # Select what value "__name__" and "__package__" are
        # going to be. With "runtime" (default for module mode),
        # the created module uses the parent package to deduce
        # the value of "__package__", to be fully compatible.
        # The value "original" (default for other modes) allows
        # for more static optimization to happen, but is
        # incompatible for modules that normally can be loaded
        # into any package.
        ## Output choices:
        #
        "--output-filename=MOSControl",
        # Specify how the executable should be named. For
        # extension modules there is no choice, also not for
        # standalone mode and using it will be an error. This
        # may include path information that needs to exist
        # though. Defaults to '<program_name>.bin' on this
        # platform.
        #
        "--output-dir=output",
        # Specify where intermediate and final output files
        # should be put. The DIRECTORY will be populated with
        # build folder, dist folder, binaries, etc. Defaults to
        # current directory.
        #
        # "--remove-output",
        # Removes the build directory after producing the module
        # or exe file. Defaults to off.
        #
        # "--no-pyi-file",
        # Do not create a '.pyi' file for extension modules
        # created by Nuitka. This is used to detect implicit
        # imports. Defaults to off.
        #
        # "--no-pyi-stubs",
        # Do not use stubgen when creating a '.pyi' file for
        # extension modules created by Nuitka. They expose your
        # API, but stubgen may cause issues. Defaults to off.
        ## Deployment control:
        #
        "--deployment",
        # Disable code aimed at making finding compatibility
        # issues easier. This will e.g. prevent execution with
        # "-c" argument, which is often used by code that
        # attempts run a module, and causes a program to start
        # itself over and over potentially. Disable once you
        # deploy to end users, for finding typical issues, this
        # is very helpful during development. Default off.
        #
        # "--no-deployment-flag=FLAG",
        # Keep deployment mode, but disable selectively parts of
        # it. Errors from deployment mode will output these
        # identifiers. Default empty.
        # Environment control:
        #
        # "--force-runtime-environment-variable=VARIABLE_SPEC",
        # Force an environment variables to a given value.
        # Default empty.
        # Debug features:
        #
        "--debug",
        # Executing all self checks possible to find errors in
        # Nuitka, do not use for production. Defaults to off.
        #
        # "--no-debug-immortal-assumptions",
        # Disable check normally done with "--debug". With
        # Python3.12+ do not check known immortal object
        # assumptions. Some C libraries corrupt them. Defaults
        # to check being made if "--debug" is on.
        #
        # "--unstripped",
        # Keep debug info in the resulting object file for
        # better debugger interaction. Defaults to off.
        #
        # "--profile",
        # Enable vmprof based profiling of time spent. Not
        # working currently. Defaults to off.
        #
        "--trace-execution",
        # Traced execution output, output the line of code
        # before executing it. Defaults to off.
        #
        # "--xml=XML_FILENAME",
        # Write the internal program structure, result of
        # optimization in XML form to given filename.
        #
        # "--experimental=FLAG",
        # Use features declared as 'experimental'. May have no
        # effect if no experimental features are present in the
        # code. Uses secret tags (check source) per experimented
        # feature.
        #
        # "--low-memory",
        # Attempt to use less memory, by forking less C
        # compilation jobs and using options that use less
        # memory. For use on embedded machines. Use this in case
        # of out of memory problems. Defaults to off.
        #
        # "--create-environment-from-report=CREATE_ENVIRONMENT_FROM_REPORT",
        # Create a new virtualenv in that non-existing path from
        # the report file given with e.g. '--report=compilation-
        # report.xml'. Default not done.
        #
        # "--generate-c-only",
        # Generate only C source code, and do not compile it to
        # binary or module. This is for debugging and code
        # coverage analysis that doesn't waste CPU. Defaults to
        # off. Do not think you can use this directly.
        ## Nuitka Development features:
        #
        "--devel-missing-code-helpers",
        # Report warnings for code helpers for types that were
        # attempted, but don't exist. This helps to identify
        # opportunities for improving optimization of generated
        # code from type knowledge not used. Default False.
        #
        "--devel-missing-trust",
        # Report warnings for imports that could be trusted, but
        # currently are not. This is to identify opportunities
        # for improving handling of hard modules, where this
        # sometimes could allow more static optimization.
        # Default False.
        #
        # "--devel-recompile-c-only",
        # This is not incremental compilation, but for Nuitka
        # development only. Takes existing files and simply
        # compiles them as C again after doing the Python steps.
        # Allows compiling edited C files for manual debugging
        # changes to the generated source. Allows us to add
        # printing, check and print values, but it is now what
        # users would want. Depends on compiling Python source
        # to determine which files it should look at.
        #
        # "--devel-internal-graph",
        # Create graph of optimization process internals, do not
        # use for whole programs, but only for small test cases.
        # Defaults to off.
        ## Backend C compiler choice:
        #
        # "--clang",
        # Enforce the use of clang. On Windows this requires a
        # working Visual Studio version to piggy back on.
        # Defaults to off.
        #
        # "--mingw64",
        # Enforce the use of MinGW64 on Windows. Defaults to off
        # unless MSYS2 with MinGW Python is used.
        #
        # "--msvc=MSVC_VERSION",
        # Enforce the use of specific MSVC version on Windows.
        # Allowed values are e.g. "14.3" (MSVC 2022) and other
        # MSVC version numbers, specify "list" for a list of
        # installed compilers, or use "latest".  Defaults to
        # latest MSVC being used if installed, otherwise MinGW64
        # is used.
        #
        # "--jobs=N",
        # Specify the allowed number of parallel C compiler
        # jobs. Negative values are system CPU minus the given
        # value. Defaults to the full system CPU count unless
        # low memory mode is activated, then it defaults to 1.
        #
        # "--lto=choice",
        # Use link time optimizations (MSVC, gcc, clang).
        # Allowed values are "yes", "no", and "auto" (when it's
        # known to work). Defaults to "auto".
        #
        # "--static-libpython=choice",
        # Use static link library of Python. Allowed values are
        # "yes", "no", and "auto" (when it's known to work).
        # Defaults to "auto".
        #
        # "--cf-protection=PROTECTION_MODE",
        # This option is gcc specific. For the gcc compiler,
        # select the "cf-protection" mode. Default "auto" is to
        # use the gcc default value, but you can override it,
        # e.g. to disable it with "none" value. Refer to gcc
        # documentation for "-fcf-protection" for the details.
        ## Cache Control:
        #
        # "--disable-cache=DISABLED_CACHES",
        # Disable selected caches, specify "all" for all cached.
        # Currently allowed values are:
        # "all","ccache","bytecode","compression". can be given
        # multiple times or with comma separated values. Default
        # none.
        #
        # "--clean-cache=CLEAN_CACHES",
        # Clean the given caches before executing, specify "all",
        # for all cached. Currently allowed values are:
        # "all","ccache","bytecode","compression". can be given
        # multiple times or with comma separated values. Default
        # none.
        ## PGO compilation choices:
        #
        # "--pgo-c",
        # Enables C level profile guided optimization (PGO), by
        # executing a dedicated build first for a profiling run,
        # and then using the result to feedback into the C
        # compilation. Note: This is experimental and not
        # working with standalone modes of Nuitka yet. Defaults
        # to off.
        #
        # "--pgo-args=PGO_ARGS",
        # Arguments to be passed in case of profile guided
        # optimization. These are passed to the special built
        # executable during the PGO profiling run. Default
        # empty.
        #
        # "--pgo-executable=PGO_EXECUTABLE",
        # Command to execute when collecting profile
        # information. Use this only, if you need to launch it
        # through a script that prepares it to run. Default use
        # created program.
        ## Tracing features:
        #
        "--report=./output/nuitka_report.log",
        # Report module, data files, compilation, plugin, etc.
        # details in an XML output file. This is also super
        # useful for issue reporting. These reports can e.g. be
        # used to re-create the environment easily using it with
        # '--create-environment-from-report', but contain a lot
        # of information. Default is off.
        #
        # "--report-diffable",
        # Report data in diffable form, i.e. no timing or memory
        # usage values that vary from run to run. Default is
        # off.
        #
        # "--report-user-provided=KEY_VALUE",
        # Report data from you. This can be given multiple times
        # and be anything in 'key=value' form, where key should
        # be an identifier, e.g. use '--report-user-
        # provided=pipenv-lock-hash=64a5e4' to track some input
        # values. Default is empty.
        #
        # "--report-template=REPORT_DESC",
        # Report via template. Provide template and output
        # filename 'template.rst.j2:output.rst'. For built-in
        # templates, check the User Manual for what these are.
        # Can be given multiple times. Default is empty.
        #
        # "--quiet",
        # Disable all information outputs, but show warnings.
        # Defaults to off.
        #
        # "--show-scons",
        # Run the C building backend Scons with verbose
        # information, showing the executed commands, detected
        # compilers. Defaults to off.
        #
        # "--no-progressbar",
        # Disable progress bars. Defaults to off.
        #
        "--show-progress",
        # Obsolete: Provide progress information and statistics.
        # Disables normal progress bar. Defaults to off.
        #
        "--show-memory",
        # Provide memory information and statistics. Defaults to
        # off.
        #
        "--show-modules",
        # Provide information for included modules and DLLs
        # Obsolete: You should use '--report' file instead.
        # Defaults to off.
        #
        "--show-modules-output=./output/nuitka_modules.log",
        # Where to output '--show-modules', should be a
        # filename. Default is standard output.
        #
        # "--verbose",
        # Output details of actions taken, esp. in
        # optimizations. Can become a lot. Defaults to off.
        #
        # "--verbose-output=PATH",
        # Where to output from '--verbose', should be a
        # filename. Default is standard output.
        ## General OS controls:
        #
        # "--force-stdout-spec=FORCE_STDOUT_SPEC",
        # Force standard output of the program to go to this
        # location. Useful for programs with disabled console
        # and programs using the Windows Services Plugin of
        # Nuitka commercial. Defaults to not active, use e.g.
        #'{PROGRAM_BASE}.out.txt', i.e. file near your program,
        # check User Manual for full list of available values.
        #
        # "--force-stderr-spec=FORCE_STDERR_SPEC",
        # Force standard error of the program to go to this
        # location. Useful for programs with disabled console
        # and programs using the Windows Services Plugin of
        # Nuitka commercial. Defaults to not active, use e.g.
        #'{PROGRAM_BASE}.err.txt', i.e. file near your program,
        # check User Manual for full list of available values.
        # Windows specific controls:
        #
        "--windows-console-mode=disable",
        # Select console mode to use. Default mode is 'force'
        # and creates a console window unless the program was
        # started from one. With 'disable' it doesn't create or
        # use a console at all. With 'attach' an existing
        # console will be used for outputs. With 'hide' a newly
        # spawned console will be hidden and an already existing
        # console will behave like 'force'. Default is 'force'.
        #
        "--windows-icon-from-ico=ui/resources/icon.ico",
        # Add executable icon. Can be given multiple times for
        # different resolutions or files with multiple icons
        # inside. In the later case, you may also suffix with
        # <n> where n is an integer index starting from 1,
        # specifying a specific icon to be included, and all
        # others to be ignored.
        #
        # "--windows-icon-from-exe=ICON_EXE_PATH",
        # Copy executable icons from this existing executable
        # (Windows only).
        #
        "--onefile-windows-splash-screen-image=./ui/resources/splash.png",
        # When compiling for Windows and onefile, show this
        # while loading the application. Defaults to off.
        #
        "--windows-uac-admin",
        # Request Windows User Control, to grant admin rights on
        # execution. (Windows only). Defaults to off.
        #
        # "--windows-uac-uiaccess",
        # Request Windows User Control, to enforce running from
        # a few folders only, remote desktop access. (Windows
        # only). Defaults to off.
        ## macOS specific controls:
        #
        # "--macos-create-app-bundle",
        # When compiling for macOS, create a bundle rather than
        # a plain binary application. This is the only way to
        # unlock the disabling of console, get high DPI
        # graphics, etc. and implies standalone mode. Defaults
        # to off.
        #
        # "--macos-target-arch=MACOS_TARGET_ARCH",
        # What architectures is this to supposed to run on.
        # Default and limit is what the running Python allows
        # for. Default is "native" which is the architecture the
        # Python is run with.
        #
        # "--macos-app-icon=ICON_PATH",
        # Add icon for the application bundle to use. Can be
        # given only one time. Defaults to Python icon if
        # available.
        #
        # "--macos-signed-app-name=MACOS_SIGNED_APP_NAME",
        # Name of the application to use for macOS signing.
        # Follow "com.YourCompany.AppName" naming results for
        # best results, as these have to be globally unique, and
        # will potentially grant protected API accesses.
        #
        # "--macos-app-name=MACOS_APP_NAME",
        # Name of the product to use in macOS bundle
        # information. Defaults to base filename of the binary.
        #
        # "--macos-app-mode=APP_MODE",
        # Mode of application for the application bundle. When
        # launching a Window, and appearing in Docker is
        # desired, default value "gui" is a good fit. Without a
        # Window ever, the application is a "background",
        # application. For UI elements that get to display
        # later, "ui-element" is in-between. The application
        # will not appear in dock, but get full access to
        # desktop when it does open a Window later.
        #
        # "--macos-sign-identity=MACOS_APP_VERSION",
        # When signing on macOS, by default an ad-hoc identify
        # will be used, but with this option your get to specify
        # another identity to use. The signing of code is now
        # mandatory on macOS and cannot be disabled. Use "auto",
        # to detect your only identity installed. Default "ad-
        # hoc" if not given.
        #
        # "--macos-sign-notarization",
        # When signing for notarization, using a proper TeamID
        # identity from Apple, use the required runtime signing
        # option, such that it can be accepted.
        #
        # "--macos-app-version=MACOS_APP_VERSION",
        # Product version to use in macOS bundle information.
        # Defaults to "1.0" if not given.
        #
        # "--macos-app-protected-resource=RESOURCE_DESC",
        # Request an entitlement for access to a macOS protected
        # resources, e.g.
        # "NSMicrophoneUsageDescription:Microphone access for
        # recording audio." requests access to the microphone
        # and provides an informative text for the user, why
        # that is needed. Before the colon, is an OS identifier
        # for an access right, then the informative text. Legal
        # values can be found on https://developer.apple.com/doc
        # umentation/bundleresources/information_property_list/p
        # rotected_resources and the option can be specified
        # multiple times. Default empty.
        ## Linux specific controls:
        #
        "--linux-icon=ui/resources/icon.ico",
        # Add executable icon for onefile binary to use. Can be
        # given only one time. Defaults to Python icon if
        # available.
        # Binary Version Information:
        #
        "--company-name=VALCOM",
        # Name of the company to use in version information.
        # Defaults to unused.
        #
        # "--product-name=PRODUCT_NAME",
        # Name of the product to use in version information.
        # Defaults to base filename of the binary.
        #
        # "--file-version=FILE_VERSION",
        # File version to use in version information. Must be a
        # sequence of up to 4 numbers, e.g. 1.0 or 1.0.0.0, no
        # more digits are allowed, no strings are allowed.
        # Defaults to unused.
        #
        "--product-version=0.4",
        # Product version to use in version information. Same
        # rules as for file version. Defaults to unused.
        #
        # "--file-description=FILE_DESCRIPTION",
        # Description of the file used in version information.
        # Windows only at this time. Defaults to binary
        # filename.
        #
        # "--copyright=COPYRIGHT_TEXT",
        # Copyright used in version information. Windows/macOS
        # only at this time. Defaults to not present.
        #
        # "--trademarks=TRADEMARK_TEXT",
        # Trademark used in version information. Windows/macOS
        # only at this time. Defaults to not present.
        # Plugin control:
        #
        "--enable-plugins=pyside6",
        # Enabled plugins. Must be plug-in names. Use '--plugin-
        # list' to query the full list and exit. Default empty.
        #
        # "--disable-plugins=PLUGIN_NAME",
        # Disabled plugins. Must be plug-in names. Use '--
        # plugin-list' to query the full list and exit. Most
        # standard plugins are not a good idea to disable.
        # Default empty.
        #
        # "--user-plugin=PATH",
        # The file name of user plugin. Can be given multiple
        # times. Default empty.
        #
        # "--plugin-list",
        # Show list of all available plugins and exit. Defaults
        # to off.
        #
        # "--plugin-no-detection",
        # Plugins can detect if they might be used, and the you
        # can disable the warning via "--disable-plugin=plugin-
        # that-warned", or you can use this option to disable
        # the mechanism entirely, which also speeds up
        # compilation slightly of course as this detection code
        # is run in vain once you are certain of which plugins
        # to use. Defaults to off.
        #
        # "--module-parameter=MODULE_PARAMETERS",
        # Provide a module parameter. You are asked by some
        # packages to provide extra decisions. Format is
        # currently --module-parameter=module.name-option-
        # name=value Default empty.
        #
        # "--show-source-changes=SHOW_SOURCE_CHANGES",
        # ?Show source changes to original Python file content
        # before compilation. Mostly intended for developing
        # plugins and Nuitka package configuration. Use e.g. '--
        # show-source-changes=numpy.**' to see all changes below
        # a given namespace or use '*' to see everything which
        # can get a lot. Default empty.
        ## Cross compilation:
        #
        # "--target=TARGET_DESC",
        # Cross compilation target. Highly experimental and in
        # development, not supposed to work yet. We are working
        # on '--target=wasi' and nothing else yet.
        ## Plugin options of 'anti-bloat' (categories: core):
        #
        "--show-anti-bloat-changes",
        # Annotate what changes are done by the plugin.
        #
        # "--noinclude-setuptools-mode=NOINCLUDE_SETUPTOOLS_MODE",
        # What to do if a 'setuptools' or import is encountered.
        # This package can be big with dependencies, and should
        # definitely be avoided. Also handles 'setuptools_scm'.
        #
        # "--noinclude-pytest-mode=NOINCLUDE_PYTEST_MODE",
        # What to do if a 'pytest' import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided. Also handles 'nose' imports.
        #
        # "--noinclude-unittest-mode=NOINCLUDE_UNITTEST_MODE",
        # What to do if a unittest import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-pydoc-mode=NOINCLUDE_PYDOC_MODE",
        # What to do if a pydoc import is encountered. This
        # package use is mark of useless code for deployments
        # and should be avoided.
        #
        # "--noinclude-IPython-mode=NOINCLUDE_IPYTHON_MODE",
        # What to do if a IPython import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-dask-mode=NOINCLUDE_DASK_MODE",
        # What to do if a 'dask' import is encountered. This
        # package can be big with dependencies, and should
        # definitely be avoided.
        #
        # "--noinclude-numba-mode=NOINCLUDE_NUMBA_MODE",
        # What to do if a 'numba' import is encountered. This
        # package can be big with dependencies, and is currently
        # not working for standalone. This package is big with
        # dependencies, and should definitely be avoided.
        #
        # "--noinclude-default-mode=NOINCLUDE_DEFAULT_MODE",
        # This actually provides the default "warning" value for
        # above options, and can be used to turn all of these
        # on.
        #
        # "--noinclude-custom-mode=CUSTOM_CHOICES",
        # What to do if a specific import is encountered. Format
        # is module name, which can and should be a top level
        # package and then one choice, "error", "warning",
        # "nofollow", e.g. PyQt5:error.
    ]

    nuitka_interpret_and_compile(Path() / "moscontrol" / "__main__.py", *args_debug)


############ ======================== COMPILE END ======================== ############

############ ======================== INVIENV START ======================== ############


def upgrade_and_pack():

    "освежить/установить зависимости, подготовится и упаковать"

    shell.print("Обоновляем пакеты", shell.palette.Cyan, shell.fillers.caption)

    pip_install_requiments()
    # псевдо опасная операция, обновляем пакеты

    shell.print("Обоновили пакеты", shell.palette.Cyan, shell.fillers.caption)

    # ======================== разобрались с окружением ========================

    shell.print("Обновляем UI", shell.palette.Cyan, shell.fillers.caption)

    convert_ui()

    shell.print("Обновили UI", shell.palette.Cyan, shell.fillers.caption)
    # ======================== разобрались с UI ========================

    shell.print("Проект готов к сборке", shell.palette.BIYellow, shell.fillers.caption)
    # shell.print(
    #     "Начинаем упаковывать, сейчас откроется окно, нужно нажать\nбольшую внизу кнопку, подождать 2 кнопки и закрыть окно",
    #     shell.palette.BIYellow,
    #     shell.fillers.warning,
    # )

    pack_to_exe()
    # unitools.auto_pack_to_exe(moscontrol_home / "auto-py-to-exe" / "_auto-py-to-exe.json")

    shell.print(
        "Готово, программа в папке MOSControl/output/",
        shell.palette.BIYellow,
        shell.fillers.caption,
    )


############ ======================== INVIENV END ======================== ############

############ ======================== UI START ======================== ############


@print_doc_and_result
def pyside6_rcc(relative_full_name_qrc: str, relative_full_name_rc_py: str):
    """Запуск pyside6-rcc

    relative_full_name_qrc - входной .qrc файл
    relative_full_name_rc_py - выходной .py файл
    """

    command = ["pyside6-rcc", relative_full_name_qrc, "-o", relative_full_name_rc_py]

    if run_capture(command) == 0:
        shell.print(f"Файл ресурсов успешно обновлён в {relative_full_name_rc_py} !")


@print_doc_and_result
def parsing_ui_recursive(relative_path_app_root: Path, relative_full_name_rc_py: Path):
    """Замена проклятой строки
    меняет в папке и подпапках app_dir
    во всех ui_файлах.py
    строку import resources_rc
    на import rec_dir.resources_rc"""

    search_term = "import resources_rc"
    switch_term = (
        "import "
        + str(relative_full_name_rc_py)[: (str(relative_full_name_rc_py).rindex("."))]
    ).replace("/", ".")

    for filename in glob.iglob(
        str(relative_path_app_root) + "/**/ui_*.py", recursive=True
    ):
        # для каждого файла в relative_path_app_root (и в поддиректориях)

        do_switch_term(filename, search_term, switch_term)


@print_doc_and_result
def delete_ui_recursive(relative_path_app_root: Path):
    """Удаление в папке и подпапках app_dir всех ui_файлов.py"""

    for filename in relative_path_app_root.glob("**/ui_*.py"):
        # для каждого файла в relative_path_app_root (и в поддиректориях)

        if platform.system() == "Windows":
            command = ["del", str(filename.absolute())]
        else:
            command = ["rm", str(filename.absolute())]

        run(command)  # удаляемс

        shell.print(f"Попрощайтесь, удалён {filename}", shell.palette.On_Red)


def do_switch_term(filename, search_term, switch_term):
    """Замена строки в файле
    search_term на switch_term"""

    with open(filename, "r", encoding="utf-8") as file:
        # Читаем весь файл
        lines = file.readlines()

    modified = False
    for i, line in enumerate(lines):
        # Модифицируем нужные строки
        if search_term in line:
            lines[i] = switch_term + "\n"  # Добавляем \n, если switch_term без него
            shell.print(f'Строка "{search_term}" найдена - {i}', shell.palette.IGreen)
            modified = True
            break

        elif i > 50:
            shell.print(f'Строка "{search_term}" не найдена', shell.palette.IBlue)
            break

    if modified:
        # Записываем обратно, только если были изменения
        with open(filename, "w", encoding="utf-8") as file:
            file.writelines(lines)
        shell.print(f"Откоректирован файл {filename} !", shell.palette.IGreen)
    else:
        shell.print(f"Не изменён файл {filename}", shell.palette.IBlue)


def convert_ui_to(
    relative_full_name_ui, relative_full_name_ui_py, relative_full_name_rc_py
):
    """Конвертация через pyside6-uic и изменение ссылки импорта на ресурсы

    Аргументы:
      relative_full_name_ui: входной .ui файл
      relative_full_name_ui_py: выходной ui_.py файл
      relative_full_name_rc_py: файл ресурсов _rc.py
    """

    command = ["pyside6-uic", relative_full_name_ui, "-o", relative_full_name_ui_py]

    run(command)

    shell.print(
        f"Файл {relative_full_name_ui} успешно конвертирован!", shell.palette.IYellow
    )

    search_term = "import resources_rc"
    switch_term = (
        (
            "import "
            + str(relative_full_name_rc_py)[
                : (str(relative_full_name_rc_py).rindex("."))
            ]
        )
        .replace("/", ".")
        .replace("\\", ".")
    )

    do_switch_term(relative_full_name_ui_py, search_term, switch_term)


def convert_ui():
    """Конвертация всех ui файлов для PySide
    с жесткими, относительными надпапки приложения, ссылками
    на конвертированные и исходные фалйы ui и ресурсов"""

    p = Path()
    relative_path_app_root = p / "moscontrol"
    "Где приложение"
    relative_full_name_qrc = p / "ui" / "resources.qrc"
    "Где ресурсы"
    relative_full_name_rc_py = relative_path_app_root / "shared" / "resources_rc.py"
    "Куда ресурсы"

    pyside6_rcc(relative_full_name_qrc, relative_full_name_rc_py)

    delete_ui_recursive(relative_path_app_root)  # можно включить, если всё надоело

    file_dict = {
        p / "ui" / "MOSControl.ui": p / "moscontrol" / "ui_moscontrol.py",
        p
        / "ui"
        / "CheckButtons.ui": p
        / "moscontrol"
        / "modules"
        / "checkbuttons"
        / "ui_checkbuttons.py",
        p
        / "ui"
        / "CheckCOM.ui": p
        / "moscontrol"
        / "modules"
        / "checkcom"
        / "ui_checkcom.py",
        p
        / "ui"
        / "COMViev.ui": p
        / "moscontrol"
        / "modules"
        / "checkcom"
        / "ui_comviev.py",
        p
        / "ui"
        / "LogsBox.ui": p
        / "moscontrol"
        / "modules"
        / "checkcom"
        / "ui_logsbox.py",
        p
        / "ui"
        / "InetViev.ui": p
        / "moscontrol"
        / "modules"
        / "checkinet"
        / "ui_inetviev.py",
        p
        / "ui"
        / "CheckInet.ui": p
        / "moscontrol"
        / "modules"
        / "checkinet"
        / "ui_checkinet.py",
    }
    # фу как непонятно и некрасиво Ruff пути отформатировал, это словарь должен быть если что)))
    # должно быть так:
    # p / "ui" / "MOSControl.ui": p / "moscontrol" / "ui_moscontrol.py"
    # с каждым
    # где файл.ui : куда ui_файл.py

    shell.print(
        f"Настроено {len(file_dict)} файлов, считаем:... ", shell.palette.On_IWhite
    )
    files_num = 0

    for ui, ui_py in file_dict.items():
        # перебираем настроенные файлы

        shell.print(f"Numero di un fascicolo |{files_num:2}|\ ", shell.palette.BIWhite)
        # пишем номер файла

        convert_ui_to(ui, ui_py, relative_full_name_rc_py)
        # конвертируем ui, меняем проклятую строку

        files_num += 1

    # parsing_ui_recursive(relative_path_app_root, relative_full_name_rc_py)


def run_designer():
    "Команда для запуска designer"

    if run_capture("pyside6-designer").returncode < 1:
        shell.print(
            "Дизайнер завершился без ошибок",
            shell.palette.BICyan,
            shell.fillers.caption,
        )


############ ======================== UI END ======================== ############
############ ======================== FLASHUPLD START ======================== ############


def flash_upload(src: Path, dest: Path):
    "скинуть на флешку"

    shutil.copy(src.absolute(), (Path(dest / src.absolute().name)))


def my_flash_upload():
    "скинуть на мою флешку"
    flash_upload(Path("output/MOSControl"), Path("/media/user/purple/"))
    shell.print("Скинулось", shell.palette.BIYellow, shell.fillers.caption)


############ ======================== FLASHUPLD END ======================== ############
