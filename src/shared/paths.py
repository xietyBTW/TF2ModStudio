"""
Где лежит код и где лежат данные человека

Не от текущей папки процесса: ярлык - не единственный способ запуска, из
«Выполнить», из консоли, по ассоциации файла cwd будет чужой, и приложение
молча заведёт пустые ``config/`` и ``work/`` где попало

Вторая, более важная причина - обновления. Любой апдейтер (хоть тихая
переустановка через Inno, хоть Velopack) ЗАМЕНЯЕТ папку установки. Пока работы
человека лежат внутри неё, обновление либо стирает их, либо наслаивается на
старые файлы

Отсюда два корня:

    install_dir()   код и бандл: .exe, frontend, tools/crowbar, tools/VTF.
                    Только чтение. Обновление заменяет его целиком

    data_dir()      всё, что написал человек или насчитало приложение: config,
                    work, mods, export, cache, лог, временные папки сборки.
                    Обновление его не трогает

В разработке (не frozen) оба корня - точка, то есть текущая папка:
``data_dir() / 'cache'`` даёт тот же ``Path('cache')``. Так запуск из
репозитория, тесты и содержимое репозитория не меняются вообще, корни
расходятся только в собранном приложении
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Имя папки в %LOCALAPPDATA%. Совпадает с AppName в installer/*.iss - по нему
#: же человек найдёт свои работы руками, если понадобится
APP_DIR_NAME = "TF2ModStudio"

#: Папка данных до переименования приложения
_OLD_APP_DIR_NAME = "Tf2SkinGenerator"


def is_frozen() -> bool:
    """True - приложение собрано PyInstaller'ом"""
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """
    Папка с кодом и бандлом. Только чтение

    В собранном приложении это папка рядом с .exe (не ``_internal``: туда
    PyInstaller кладёт свои файлы, а tools/ и frontend/ лежат в корне вывода -
    см. build.ps1). В разработке - текущая папка
    """
    return Path(sys.executable).parent if is_frozen() else Path(".")


def data_dir() -> Path:
    """
    Папка данных человека. Пишем только сюда

    В собранном приложении - ``%LOCALAPPDATA%\\TF2ModStudio``. Если
    LOCALAPPDATA почему-то не задан (запуск из-под службы, урезанное
    окружение), падать нельзя: возвращаемся к папке рядом с .exe
    """
    if not is_frozen():
        return Path(".")
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return install_dir()
    return Path(base) / APP_DIR_NAME


def ensure_data_dir() -> Path:
    """Папка данных, созданная на диске"""
    path = data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def export_dir(chosen: str = '') -> Path:
    """
    Куда класть результат: собранные моды, извлечённое, справочники

    Папка из настроек, относительная (по умолчанию «export») считается от
    папки данных, а не от текущей папки процесса: иначе мод уходил бы куда
    угодно, смотря как запустили приложение. `chosen` - ещё не сохранённая
    """
    from src.config.app_config import AppConfig

    folder = Path(chosen or AppConfig.get("export_folder") or "export")
    return folder if folder.is_absolute() else data_dir() / folder


#: Папки человека: из старой переносится и то, чего в новой ещё нет. Работа
#: с занятым файлом в прошлый запуск осталась бы без edits.json навсегда
_MERGED = ('work', 'mods', 'charms', 'export')


def _move_into(source: Path, target: Path) -> None:
    """Папку целиком, а если она занята или уже есть - по файлам"""
    try:
        if not target.exists():
            os.rename(source, target)
            return
        if not (source.is_dir() and target.is_dir()):
            return
    except OSError as exc:                       # занято, нет прав - не фатально
        if not source.is_dir():
            logger.warning(f"Не удалось перенести {source}: {exc}")
            return
    try:
        target.mkdir(parents=True, exist_ok=True)
        for child in list(source.iterdir()):
            _move_into(child, target / child.name)
        source.rmdir()                           # только пустую
    except OSError as exc:
        logger.warning(f"{source} перенесена не вся: {exc}")


def migrate_legacy_data() -> None:
    """
    Переносит папку данных со старым именем приложения в новую

    По пунктам, а не одним переименованием: новая папка уже может быть -
    её заводит профиль WebView2 запуска из исходников. Что уже есть в новом
    месте, не трогаем, сбой на одном пункте не мешает остальным

    Из исходников не переносим: там папка данных - репозиторий
    """
    base = os.environ.get("LOCALAPPDATA")
    if not is_frozen() or not base:
        return
    old_root, new_root = Path(base) / _OLD_APP_DIR_NAME, data_dir()
    if not old_root.is_dir():
        return
    new_root.mkdir(parents=True, exist_ok=True)
    for source in list(old_root.iterdir()):
        target = new_root / source.name
        if target.exists() and source.name not in _MERGED:
            continue
        _move_into(source, target)
    try:
        old_root.rmdir()                             # только пустую
        logger.info(f"Данные перенесены: {old_root} -> {new_root}")
    except OSError:
        pass
