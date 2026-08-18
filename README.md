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
