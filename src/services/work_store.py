"""
Хранилище правок: что человек сделал над предметом, между запусками

Зачем. Положенная текстура, своя геометрия и правленый QC не берутся ниоткуда:
их либо сохранили, либо потеряли. Всё остальное (имена материалов, игровые
оригиналы, кадры команд) модель отдаёт заново при каждой загрузке, и хранить
его нельзя - замёрзнут пути во временные папки

Ключ - ПРЕДМЕТ, а не мод: та же потеря происходит с обычным оружием, и второй
такой же механизм для него заводить незачем

Файлы, на которые ссылаются правки, копируются к себе. Причина та же, что у
библиотеки модов: текстура, пришедшая через браузер, лежит во временной папке
системы, и сохранённая работа рассыпалась бы при первой же её чистке
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, Optional, Tuple

from src.shared.file_utils import replace_busy, write_json_atomic
from src.shared.logging_config import get_logger
from src.shared.paths import data_dir

logger = get_logger(__name__)

#: Рядом с export и mods: это данные пользователя, а не служебный кэш
WORK_DIR = data_dir() / 'work'

#: Версия формата. Файл от другой версии не читаем - правила «моё/производное»
#: могут разойтись, и молча применённый чужой формат хуже потерянной работы
FORMAT = 1


#: Одна запись или чтение за раз. Автосохранения приходят из разных потоков
#: сервера, и уборка одного (_sweep) стирала бы копии, которые другое только
#: что положило. Снимок правок берут под этим же замком (work_keeper), иначе
#: старый снимок мог бы лечь поверх нового
lock = threading.RLock()


def work_dir() -> Path:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    return WORK_DIR


#: Потолок длины имени папки. Не про красоту: путь работы уходит вглубь
#: (`work/<ключ>/files/<файл>`), а у Windows есть предел на путь целиком
_KEY_MAX = 120


def key_for(mode: str, item: str = '') -> str:
    """
    Имя папки работы по предмету

    Режим плюс ключ предмета: у оружия это `scout_c_scattergun` + `c_scattergun`,
    у мода - `custom` + имя файла в библиотеке. Всё, что не буква и не цифра,
    сводим к подчёркиванию: ключом бывает и путь к MDL

    Слишком длинное имя дополняем отпечатком полного ключа, а не просто
    обрезаем: у мастерской пути длинные и различаются В КОНЦЕ
    (`…/hwn2019_horns/hwn2019_horns_demo.mdl`), и два предмета сошлись бы в
    одну папку. То же с нелатинскими именами: `пушка.vpk` и `ракета.vpk`
    сводятся к одному `___.vpk`
    """
    raw = f"{mode}__{item}" if item else str(mode)
    slug = re.sub(r'[^a-zA-Z0-9._-]+', '_', raw).strip('_').lower()
    plain = _marked(slug, slug) if len(slug) > _KEY_MAX else slug
    if raw.isascii() or _recorded_for(plain, item):
        return plain or 'unknown'
    return _marked(slug, raw.lower())


def _marked(slug: str, source: str) -> str:
    """Слаг в пределах _KEY_MAX с отпечатком полного имени"""
    mark = hashlib.sha1(source.encode('utf-8')).hexdigest()[:8]
    return f"{slug[:_KEY_MAX - len(mark) - 1]}_{mark}"


def _recorded_for(key: str, item: str) -> bool:
    """Работа под ключом без отпечатка записана для этого же предмета: такие
    ключи давали прежние версии, и без проверки работа пропала бы из виду"""
    owner = item_of(key)
    names = (os.path.basename(str(owner.get('mod') or '')), str(owner.get('key') or ''))
    return bool(item) and item.lower() in (n.lower() for n in names)


def _folder(key: str) -> Path:
    folder = work_dir() / key
    folder.mkdir(parents=True, exist_ok=True)
    return folder


#: Путь файла правки -> путь, который останется. None - файла нет
Own = Callable[[Optional[str]], Optional[str]]


def _existing(path: Optional[str]) -> Optional[str]:
    return path if path and os.path.isfile(path) else None


def _own_part_image(spec, own: Own):
    """Картинка части по новому пути, настройка посадки сохраняется.
    Картинок на части бывает несколько - списком, в порядке наложения"""
    if isinstance(spec, list):
        return [o for s in spec if (o := _own_part_image(s, own))] or None
    if isinstance(spec, dict):
        owned = own(spec.get('path'))
        return {**spec, 'path': owned} if owned else None
    return own(spec)


def _own_part_model(smd: Optional[str], own: Own) -> Optional[str]:
    """Своя модель части - с основой и записью подгонки рядом
    (part_model_import): без них подгонку после перезапуска не пересчитать"""
    kept = own(smd)
    if kept and os.path.isfile(smd) and os.path.abspath(kept) != os.path.abspath(smd):
        from src.services import part_model_import
        part_model_import.keep_with(smd, kept, own)
    return kept


#: Потолок имени копии без расширения
_STEM_MAX = 60

#: (исходник, папка работы) -> его копия
_copies: Dict[Tuple[str, str], str] = {}


def _own_file(path: Optional[str], files_dir: Path) -> Optional[str]:
    """
    Кладёт файл рядом с работой и отдаёт новый путь

    Файл, который уже внутри нашей папки, не копируется: иначе каждое
    сохранение плодило бы копию копии
    """
    if not path:
        return None
    if not os.path.isfile(path):
        # Исходник переложили, пока предмет открыт: копия осталась, и уборка
        # не должна счесть её лишней
        return _existing(_copies.get((_same(path), str(files_dir))))
    src = Path(path).resolve()
    files_dir.mkdir(parents=True, exist_ok=True)
    if src.parent == files_dir.resolve():
        return str(src)

    # Полный путь у Windows не длиннее 260 знаков, а имя картинки бывает на сотню
    target = files_dir / f"{src.stem[:_STEM_MAX]}{src.suffix}"
    # Разные материалы могут ссылаться на разные файлы с одинаковым именем.
    # Сравниваем СОДЕРЖИМОЕ, а не размер: два `texture.png` одного размера -
    # обычное дело (одна программа, одни размеры), и работа тогда молча
    # показывала на месте второй текстуры первую
    if target.exists() and not filecmp.cmp(str(src), str(target), shallow=False):
        stem, suffix = target.stem, target.suffix
        for i in range(1, 1000):
            candidate = files_dir / f"{stem}_{i}{suffix}"
            if not candidate.exists() or filecmp.cmp(str(src), str(candidate),
                                                     shallow=False):
                target = candidate
                break
    if not target.exists():
        shutil.copy2(src, target)
    # Покрашенная склейка без исходника с маской после перезапуска красилась
    # бы банкой целиком
    from src.services import vmt_tint
    for side, copy in zip(vmt_tint.sidecars(str(src)), vmt_tint.sidecars(str(target))):
        if os.path.isfile(side) and not os.path.exists(copy):
            shutil.copy2(side, copy)
    _copies[_same(path), str(files_dir)] = str(target)
    return str(target)


def own_copies(folder: Path, files: Dict[str, str]) -> Dict[str, str]:
    """{ключ: копия файла в `folder`}. Свой файл приходит из %TEMP%, а его
    приложение чистит на каждом старте"""
    return {k: own for k, path in files.items() if (own := _own_file(path, folder))}


def drop_unused(folder: Path, files: Dict[str, str]) -> None:
    """Убирает из папки копии, которых нет в `files`"""
    _sweep(folder, files)


def mended(edits: Dict[str, object], key: str) -> Tuple[Optional[dict], list]:
    """(правки с копиями вместо пропавших исходников, пропавшие без копии).
    Вместо правок None - менять нечего"""
    files_dir = str(WORK_DIR / key / 'files') if key else ''
    swapped, lost = [], []

    def own(path: Optional[str]) -> Optional[str]:
        if not path or os.path.isfile(path):
            return path
        copy = _existing(_copies.get((_same(path), files_dir)))
        (swapped if copy else lost).append(path)
        return copy or path

    # Без этих сборка обойдётся: первое - запас для «Убрать свою модель»,
    # второе - для подгонки
    spare = {name: edits[name] for name in ('custom_displaced', 'custom_source_path')
             if name in edits}
    fixed = _own_paths({**edits, **dict.fromkeys(spare)}, own)
    return ({**fixed, **spare} if swapped else None), lost


def _own_paths(edits: Dict[str, object], own: Own) -> Dict[str, object]:
    """
    Проводит все пути в правках через `own`: копия рядом с работой при записи,
    проверка «файл ещё есть» при чтении

    Места перечислены явно, а не обходом по всему словарю: так видно, что
    именно считается файлом, и случайная строка не превратится в копию
    """
    out = dict(edits)

    out['textures'] = {
        team: {mat: owned for mat, path in (paths or {}).items()
               if (owned := own(path))}
        for team, paths in (edits.get('textures') or {}).items()
    }
    out['skin_overrides'] = {
        skin: {mat: owned for mat, path in (paths or {}).items()
               if (owned := own(path))}
        for skin, paths in (edits.get('skin_overrides') or {}).items()
    }
    # Картинки частей: без своей копии «покрасил ствол» пропадало бы, стоило
    # человеку переложить исходник в другую папку. Запись бывает и строкой (так
    # писали до окна посадки), и словарём с настройкой - копируем файл, а
    # остальное оставляем как есть
    out['part_textures'] = {
        mat: {part: owned for part, spec in (items or {}).items()
              if (owned := _own_part_image(spec, own))}
        for mat, items in (edits.get('part_textures') or {}).items()
    }
    # Своя текстура человека ПОД мазками: сама склейка из неё и собирается.
    # Пусто - под мазками игровая, копировать нечего, пропавший файл - тоже
    # игровая, но слот остаётся покрашенным (запись есть - склейка наша)
    out['part_bases'] = {
        slot: (own(base) or '') if base else ''
        for slot, base in (edits.get('part_bases') or {}).items()
    }
    out['australium_user_tex'] = own(edits.get('australium_user_tex'))
    out['custom_smd_path'] = own(edits.get('custom_smd_path'))
    out['custom_source_path'] = own(edits.get('custom_source_path'))
    out['decor_models'] = {kind: owned for kind, smd in (edits.get('decor_models') or {}).items()
                           if (owned := own(smd))}
    out['decor_wrapped'] = {kind: owned for kind, smd in (edits.get('decor_wrapped') or {}).items()
                            if (owned := own(smd))}
    out['part_models'] = {part: owned for part, smd in (edits.get('part_models') or {}).items()
                          if (owned := _own_part_model(smd, own))}

    if edits.get('custom_displaced'):
        # Что стояло на карточке до картинки своей модели: вернётся вместе с
        # игровой моделью
        out['custom_displaced'] = {
            card: {**was, **{side: own(was[side]) or '' for side in ('placed', 'red', 'blu')
                             if was.get(side)}}
            for card, was in edits['custom_displaced'].items()}

    if edits.get('charms'):
        # Свои картинки брелка; сама модель живёт в «Моих брелках» (charms/library)
        out['charms'] = [{**c, 'textures': {m: owned for m, p in (c.get('textures') or {}).items()
                                            if (owned := own(p))}}
                         for c in edits['charms'] if isinstance(c, dict)]

    maps: Dict[str, dict] = {}
    for mat, by_id in (edits.get('texture_maps') or {}).items():
        clean = {}
        for map_id, spec in (by_id or {}).items():
            spec = dict(spec or {})
            if spec.get('image'):
                owned = own(spec['image'])
                if not owned:
                    continue          # картинки больше нет - карта без неё пуста
                spec['image'] = owned
            if spec.get('rim_image'):
                # Маска обводки: пропала - обводка «везде», а не битый путь
                owned = own(spec['rim_image'])
                if owned:
                    spec['rim_image'] = owned
                else:
                    spec.pop('rim_image')
                    spec['rim_mask'] = 'all'
            clean[map_id] = spec
        if clean:
            maps[mat] = clean
    out['texture_maps'] = maps
    return out


def _strings(node: object) -> Iterator[str]:
    """Все строки из правок - вглубь по словарям и спискам

    Обход общий, а не по перечисленным местам, как в `_own_paths`: там ошибка
    означала бы лишнюю копию, здесь - удалённый файл. Лишняя строка, принятая
    за путь, всего лишь оставит файл на диске, и это правильная сторона
    """
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _strings(value)


def _same(path: str) -> str:
    """Путь в виде, годном для сравнения: Windows не различает регистр"""
    return os.path.normcase(str(Path(path).resolve()))


def _sweep(files_dir: Path, owned: Dict[str, object],
           keep: Iterable[str] = ()) -> int:
    """
    Убирает копии, на которые больше никто не ссылается

    Склейка частей приходит каждый раз НОВЫМ именем (`parts_7.png`) - иначе
    браузер показал бы предыдущую из кэша. Копия оставалась здесь навсегда: у
    одного пистолета накопилось 24 МБ, из которых работе нужен был один файл

    Ходим только по своей папке и только после успешной записи: удалять по
    правкам, которые не легли на диск, значило бы стирать живую работу
    """
    if not files_dir.is_dir():
        return 0
    # Сравниваем разрешёнными путями: `_own_file` отдаёт resolve(), а обход
    # папки - то, что склеено из WORK_DIR (он относительный). Одна и та же
    # копия в двух видах выглядела бы разными файлами - и была бы удалена
    from src.services import vmt_tint

    paths = list(_strings(owned)) + [k for k in keep if k]
    alive = {_same(p) for path in paths for p in (path, *vmt_tint.sidecars(path))}
    dropped = 0
    for file in files_dir.iterdir():
        if not file.is_file():
            continue
        if _same(str(file)) in alive:
            continue
        try:
            file.unlink()
            dropped += 1
        except OSError:
            pass          # занят или уже нет - не повод рушить сохранение
    return dropped


def _read(path: Path) -> dict:
    """Работа с диска. ValueError - прочиталось не то, что мы пишем"""
    with lock:
        for attempt in range(5):
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                break
            except PermissionError:      # держит антивирус или второй процесс
                if attempt == 4:
                    raise
                time.sleep(0.05)
    if not isinstance(payload, dict):
        raise ValueError(f"{path.name}: not a dict")
    return _moved(payload, path.parent)


def _moved(node: object, folder: Path):
    """
    Пути к своим же файлам - по нынешнему месту папки данных

    В работе они абсолютные, а папку переименовывают вместе с приложением и
    переносят на другой компьютер. Без этого работа открывалась пустой, и
    первая же правка стирала её картинки
    """
    if isinstance(node, dict):
        return {key: _moved(value, folder) for key, value in node.items()}
    if isinstance(node, list):
        return [_moved(value, folder) for value in node]
    if isinstance(node, str) and os.path.isabs(node) and not os.path.isfile(node):
        head, name = os.path.split(node)
        parent, owner = os.path.basename(head), os.path.basename(os.path.dirname(head))
        here = None
        if parent == 'files' and owner == folder.name:
            here = folder / 'files' / name
        elif parent == 'mods':
            from src.services.mod_library_service import LIBRARY_DIR
            here = LIBRARY_DIR / name
        if here and here.is_file():
            return str(here.resolve())
    return node


def item_of(key: str) -> Dict[str, object]:
    """
    Чем предмет работы опознаётся, кроме имени папки. Пусто - не записано

    Имя папки - слаг: у шапки от `models/player/items/…/hat.mdl` в нём
    остаётся `models_player_items_…_hat.mdl`, и по такому ключу не найти ни
    имени в каталоге, ни иконки, ни самой модели. Поэтому рядом с правками
    лежит то, из чего работа открывается
    """
    path = WORK_DIR / key / 'edits.json'
    try:
        payload = _read(path)
    except (OSError, ValueError):
        return {}
    item = payload.get('item')
    return dict(item) if isinstance(item, dict) else {}


def save(key: str, edits: Dict[str, object],
         styles: Optional[Dict[int, dict]] = None,
         item: Optional[Dict[str, object]] = None) -> Optional[Path]:
    """Сохраняет правки предмета

    ``styles`` - снимки НЕактивных стилей шапки ({индекс: {models, edits,
    image_path}}): у стиля своя модель и свои правки, а мод собирается из
    всех сразу. Их файлы копируются к себе так же, как файлы самих правок -
    иначе снимок жил только в памяти сеанса и пропадал с перезапуском

    ``item`` - чем опознаётся предмет (см. `item_of`). None означает «не знаю»,
    и тогда записанное раньше остаётся: терять опознание из-за вызова, который
    про него не думал, работа не должна
    """
    if not key or not (edits or styles):
        return None
    with lock:
        return _save(key, edits, styles, item)


def _save(key: str, edits: Dict[str, object], styles: Optional[Dict[int, dict]],
          item: Optional[Dict[str, object]]) -> Optional[Path]:
    folder = _folder(key)
    files_dir = folder / 'files'

    def copied(path: Optional[str]) -> Optional[str]:
        return _own_file(path, files_dir)

    owned = _own_paths(edits or {}, copied)
    payload = {'format': FORMAT, 'edits': owned}
    if styles:
        payload['styles'] = {
            str(index): {**snap,
                         'edits': _own_paths(snap.get('edits') or {}, copied),
                         'image_path': copied(snap.get('image_path'))}
            for index, snap in styles.items()}
    item = dict(item) if item else item_of(key)
    if item:
        payload['item'] = item
    target = folder / 'edits.json'
    if not write_json_atomic(target, payload):
        logger.warning(f"работа «{key}» не сохранена")
        return None
    _sweep(files_dir, {'edits': owned, 'styles': payload.get('styles') or {}},
           _aside_files(key))
    return target


#: Прежние работы предмета, поверх которых начали новую. Лежат в той же папке:
#: пути к их файлам остаются верными
ASIDE = 'aside.json'

#: Работа, которая не читается: битый файл или запись более новой версии.
#: Картинки рядом с ней целы, и новая правка не должна их стереть
UNREAD = 'edits.unread.json'


def _asides(folder: Path) -> list:
    """Отложенные работы, первой та, что вернётся. OSError - файл занят"""
    path = folder / ASIDE
    if not path.is_file():
        return []
    try:
        found = _read(path)
    except ValueError as exc:
        logger.warning(f"отложенная работа «{folder.name}» не читается: {exc}")
        return []
    return found.get('queue') or [found]


def _put_asides(folder: Path, queue: list) -> bool:
    if queue:
        return write_json_atomic(folder / ASIDE, {'queue': queue})
    (folder / ASIDE).unlink(missing_ok=True)
    return True


def set_aside(key: str) -> bool:
    """Откладывает записанную работу. False - не вышло, и писать поверх нельзя

    У сохранённой человеком работы отложенное копится: среди него и то, что он
    сохранял. У черновика хранится одно последнее, иначе папка росла бы с
    каждой пробой
    """
    folder = work_dir() / key
    if has(key) and _payload(key) is None:
        try:
            replace_busy(folder / 'edits.json', folder / UNREAD)
            return True
        except OSError as exc:
            logger.warning(f"нечитаемая работа «{key}» не отложена: {exc}")
            return False
    if not holds_edits(key):
        return True
    try:
        older = _asides(folder) if is_kept(key) else []
        return _put_asides(folder, [_read(folder / 'edits.json'), *older])
    except (OSError, ValueError) as exc:
        logger.warning(f"работа «{key}» не отложена: {exc}")
        return False


def has_aside(key: str) -> bool:
    return bool(key) and (work_dir() / key / ASIDE).is_file()


def bring_back(key: str) -> bool:
    """Отложенная работа снова записана как текущая. False - её нет"""
    folder = work_dir() / key
    if not (has_aside(key) or key and (folder / UNREAD).is_file()):
        return False
    try:
        queue = _asides(folder)
        if not queue:
            replace_busy(folder / UNREAD, folder / 'edits.json')
        elif write_json_atomic(folder / 'edits.json', queue[0]):
            _put_asides(folder, queue[1:])
    except OSError as exc:
        logger.warning(f"отложенная работа «{key}» не вернулась: {exc}")
    # И при неудаче True: папку с ней удалять нельзя
    return True


def swap_aside(key: str) -> bool:
    """Возвращает первую из отложенных, а записанную ставит в конец очереди:
    повторные нажатия обходят все"""
    folder = work_dir() / key
    try:
        current, queue = _read(folder / 'edits.json'), _asides(folder)
    except (OSError, ValueError) as exc:
        logger.warning(f"отложенная работа «{key}» не читается: {exc}")
        return False
    if not queue or not write_json_atomic(folder / 'edits.json', queue[0]):
        return False
    if _put_asides(folder, [*queue[1:], current]):
        return True
    # Иначе записанной работы не осталось бы на диске нигде
    write_json_atomic(folder / 'edits.json', current)
    return False


def _aside_files(key: str) -> Iterable[str]:
    """Файлы отложенной работы: уборка их не трогает"""
    folder = work_dir() / key
    try:
        if not (folder / UNREAD).is_file():
            return list(_strings(_read(folder / ASIDE))) if has_aside(key) else ()
    except (OSError, ValueError):
        pass
    return [str(p) for p in (folder / 'files').iterdir()]


def load(key: str) -> Optional[Dict[str, object]]:
    """
    Возвращает правки предмета или None

    Пути, файлов по которым уже нет, отбрасываются: лучше вернуть три текстуры
    из четырёх, чем упасть или показать пустой кадр вместо картинки
    """
    payload = _payload(key)
    return None if payload is None else _prune(payload.get('edits') or {})


def _payload(key: str) -> Optional[dict]:
    """Записанная работа целиком. None - её нет или прочитать нельзя"""
    path = work_dir() / key / 'edits.json'
    if not path.is_file():
        return None
    try:
        payload = _read(path)
    except (OSError, ValueError) as exc:
        logger.warning(f"работа «{key}» не прочитана: {exc}")
        return None
    if payload.get('format') != FORMAT:
        logger.info(f"работа «{key}» от другой версии формата - пропущена")
        return None
    return payload


def _prune(edits: Dict[str, object]) -> Dict[str, object]:
    """Правки без путей, файлов по которым уже нет"""
    left = _own_paths(edits, _existing)
    return {key: left[key] for key in edits}


def styles_of(key: str) -> Dict[int, dict]:
    """Снимки стилей шапки из работы: {индекс: {models, edits, image_path}}"""
    path = work_dir() / key / 'edits.json'
    if not path.is_file():
        return {}
    try:
        payload = _read(path)
    except (OSError, ValueError):
        return {}
    out: Dict[int, dict] = {}
    for index, snap in (payload.get('styles') or {}).items():
        snap = dict(snap or {})
        snap['edits'] = _prune(snap.get('edits') or {})
        snap['image_path'] = _existing(snap.get('image_path'))
        out[int(index)] = snap
    return out


def forget(key: str) -> bool:
    """Удаляет работу над предметом вместе с её файлами"""
    folder = work_dir() / key
    if not folder.is_dir():
        return False
    with lock:
        shutil.rmtree(folder, ignore_errors=True)
    logger.info(f"работа «{key}» удалена")
    return not folder.exists()


#: Метка «эту работу человек сохранил сам». Пустой файл, а не поле в
#: edits.json: автосохранение переписывает файл на каждую правку, и поле
#: пришлось бы вычитывать и переносить при каждой записи - а метку не трогает
#: никто, кроме `keep` и `forget`
KEPT = 'kept'


def keep(key: str) -> bool:
    """Помечает работу сохранённой - в библиотеке видны только такие"""
    folder = work_dir() / key
    if not key or not (folder / 'edits.json').is_file():
        return False
    try:
        (folder / KEPT).write_bytes(b'')
    except OSError as exc:
        logger.warning(f"работа «{key}» не помечена сохранённой: {exc}")
        return False
    return True


#: Снимок модели с правками - обложка работы в библиотеке
SHOT = 'shot.png'


def save_shot(key: str, png: bytes) -> Optional[Path]:
    """Обложка сохранённой работы. Черновику она не нужна: в списке его нет"""
    from src.services.cover_shot import write_png

    if not is_kept(key):
        return None
    return write_png(png, work_dir() / key / SHOT)


def is_kept(key: str) -> bool:
    """Сохранял ли человек эту работу сам (а не автосохранение молча)"""
    return bool(key) and (work_dir() / key / KEPT).is_file()


def _listing(kept: bool) -> list:
    """Работы с меткой `kept` или без неё: (ключ, когда сохранено)

    Ключ разбирается обратно вызывающим - здесь про предметы ничего не знают.
    Папка без `edits.json` работой не считается: такие остаются от прерванной
    записи и от `forget`, который не смог убрать каталог
    """
    root = WORK_DIR
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(root.iterdir()):
        edits = folder / 'edits.json'
        if not edits.is_file() or (folder / KEPT).is_file() is not kept:
            continue
        try:
            when = edits.stat().st_mtime
        except OSError:
            when = 0.0
        shot = folder / SHOT
        out.append({'key': folder.name, 'saved_at': when,
                    'item': item_of(folder.name),
                    # Время снимка - версией в адресе: файл переписывается
                    # на том же месте при каждом открытии работы
                    'shot': str(shot) if shot.is_file() else '',
                    'shot_at': shot.stat().st_mtime if shot.is_file() else 0})
    out.sort(key=lambda w: w['saved_at'], reverse=True)
    return out


def list_saved() -> list:
    """Сохранённые человеком работы

    Черновиков автосохранения здесь нет: оно пишет всё, к чему человек
    прикоснулся, и библиотека заросла бы предметами, которые просто открывали.
    Черновик возвращается кнопкой на самом предмете
    """
    return _listing(kept=True)


def list_drafts() -> list:
    """Черновики автосохранения: работы, которые никто не сохранял сам

    Нужны для уборки. Каждый открытый и хоть раз тронутый предмет оставляет
    здесь папку с копиями текстур, и добраться до неё можно было только заново
    открыв тот же предмет - то есть на практике никак
    """
    return _listing(kept=False)


def has(key: str) -> bool:
    """Лежит ли на диске файл работы. Про его содержимое - `holds_edits`"""
    return (work_dir() / key / 'edits.json').is_file()


def holds_edits(key: str) -> bool:
    """Есть ли в записанной работе то, что стоит предлагать вернуть

    Наличия файла мало: `edits.json` остаётся и от старых версий формата, и
    от работы, в которой не осталось ничего, кроме настроек сборки. По нему
    приложение всю жизнь предмета предлагало «вернуть правки», хотя в
    текстуре человек ничего не менял. Правило то же, что у сеанса, - одно на
    двоих, иначе они снова разъедутся
    """
    from src.domain.preview.session import has_real_edits
    # Правлен только соседний стиль шапки - тоже есть что вернуть
    return has_real_edits(load(key)) or bool(styles_of(key))


def size_of(key: str) -> int:
    """Сколько места занимает работа, байтами. Нет работы - ноль

    Показывается перед удалением черновиков: «удалить 12 черновиков» и
    «удалить 12 черновиков (280 МБ)» - это два разных решения
    """
    from src.shared.file_utils import folder_size

    return folder_size(WORK_DIR / key)
