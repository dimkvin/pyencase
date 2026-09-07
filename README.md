# pyencase

Модуль распространённых операций Python для кросплатформерной разработки.

### Установка

```
pip install pyencase
```

Запускать нужно из корня проекта, который собираем (там, где его pyproject.toml).

### Запуск

Если поставлен через pip:

```
pyencase make      # залпом: сборка Nuitka'й + системный пакет
pyencase build     # только сборка, без пакета
pyencase installer # упаковать уже готовую сборку
pyencase help      # полный список команд
```

Если подключён сабмодулем внутри проекта (как в Barriator):

```
python -m tools.pyencase make
python -m tools.pyencase build
python -m tools.pyencase installer
python -m tools.pyencase help
```

### git-сабмодули проекта

`upgrade` (а значит и `make`/`build`/...) сам зовёт `sync` первым делом - докачивает
и обновляет git-сабмодули проекта (`.gitmodules`), включая недокачанные/прерванные
клоны. Если системный `git` есть в PATH - используется он (`git submodule update
--init --recursive`). Если git`а нет - тот же результат через
[dulwich](https://www.dulwich.io/) (чистый Python, внешнего git не требует):

```
pip install pyencase[nogit]
```

Синхронизировать сабмодули отдельно, без остального `upgrade`, можно командой
`pyencase sync`. У проекта без сабмодулей (нет `.gitmodules`) это не заметно вообще.

### .ui/.qrc всегда свежие

`upgrade` (а значит и `make`/`build`/...) сам зовёт и `convert_ui` тоже - забыть
пересобрать .ui/.qrc перед сборкой больше нельзя. Раньше это был отдельный ручной
шаг: пропустишь его - и собранное приложение молча получает устаревшие или вовсе
отсутствующие `ui_*.py`/`resources_rc.py` (это сгенерированные артефакты, не под
git), а часть интерфейса (например иконки из .qrc) без единой ошибки просто не
работает как надо. У проекта без `[tool.pyencase.convert_ui]` в pyproject.toml
это не заметно вообще - см. example_pyproject.toml.

### Несколько целей сборки из одного репозитория

Простой проект (одно приложение) - как обычно, `[tool.pyencase]` с прямыми
icon/homename/src_path, никакого массива не нужно вовсе. Нужно НЕСКОЛЬКО целей
(например отдельный маленький инструмент рядом с основным приложением, который
не должен тянуть его целиком в свою сборку) - каждая цель РАВНОПРАВНЫМ
элементом массива `[[tool.pyencase.targets]]` (см. `example_pyproject.toml`),
номер - просто порядок объявления, с единицы; никакая цель не отдаётся особый
статус "основной". Команды `make`/`build`/`make_nuitka_debug`/
`make_pyinstaller*`/`installer` принимают позиционный аргумент - что собирать:

```
python -m tools.pyencase build        # цель "1" (по умолчанию)
python -m tools.pyencase build 2      # только вторая цель
python -m tools.pyencase build все    # все цели по очереди (или "all")
```

`make 1`/`make 2`/... в Makefile проекта - тот же номер целиком (полный
пайплайн sync+build+installer, `pyencase make N`), если завести правило
`%:` (см. Makefile самого pyencase-проекта Barriator - готовый образец).

У проекта без единого `[[tool.pyencase.targets]]` это не заметно вообще -
поведение без аргумента (или с "1") такое же, как у простого однопроектного
`[tool.pyencase]`.

### output_dir - куда класть сборку

По умолчанию всё (Nuitka `--output-dir`, `.dist`, `.deb`/Inno Setup инсталлятор)
складывается в `./output`. Переопределить - `output_dir` прямым ключом в
`[tool.pyencase]` (см. `example_pyproject.toml`):

```toml
[tool.pyencase]
output_dir = "dist"
```

### Лог

С момента, когда pyencase находит `pyproject.toml` проекта, весь вывод дублируется
(без ANSI-цветов) в `<корень_проекта>/output/pyencase.log` - удобно смотреть, что
происходило, если сборка упала посреди длинного вывода Nuitka/pip.
