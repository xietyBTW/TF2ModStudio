"""
Получение декомпилированной модели: кэш -> VPK -> Crowbar

Один и тот же путь «найти MDL в VPK, распаковать набор файлов, прогнать через
Crowbar, положить в кэш» нужен 3D-превью, определению скинов и превью
вьюмодели, вместе с проверками отмены, чисткой temp-папок и порядком
«сначала кэш»

Что здесь НЕ решается: какой именно MDL искать. Список путей-кандидатов у
каждого вызывающего свой (шапки раскрываются по классам, персонажи идут прямым
путём, оружие - через ExtractModelService), и он остаётся снаружи. Сервис
получает готовый список и берёт первый существующий

Прогресс отдаётся стадиями (`Stage`), а не текстом: сервис не знает языка
интерфейса, а вызывающий уже имеет свои переводы
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional, Sequence

from src.services import decompile_cache, mdl_anims, mdl_mesh
from src.services.model_build_service import ModelBuildService
from src.services.tf2_paths import TF2Paths
from src.services.tf2_vpk_extract_service import TF2VPKExtractService
from src.services.vpk_cache import open_vpk_cached
from src.shared.logging_config import get_logger
from src.shared.game_paths import game_path

logger = get_logger(__name__)


class Stage(Enum):
    """Долгий шаг, о котором стоит сказать пользователю"""
    EXTRACTING = "extracting"
    DECOMPILING = "decompiling"


class DecompileError(Exception):
    """Декомпиляция невозможна: нет VPK, нет Crowbar, Crowbar упал

    Отсутствие самой модели в VPK ошибкой НЕ считается - это обычный «нечего
    показывать», и `ensure_decompiled` возвращает на него None
    """


@dataclass(frozen=True)
class Decompiled:
    """Результат: папка с QC и SMD"""

    directory: str
    #: Путь MDL внутри VPK, который реально нашёлся (может отличаться от первого
    #: кандидата - например у шапки, лежащей в workshop/)
    mdl_rel: str
    #: True - папка живёт в кэше и переживёт процесс. False - temp-папка,
    #: которую сохранить не удалось, вызывающий волен удалить её после себя
    cached: bool


def ensure_decompiled(
    weapon_key: str,
    misc_vpk_path: str,
    mdl_candidates: Sequence[str],
    *,
    cancelled: Optional[Callable[[], bool]] = None,
    on_progress: Optional[Callable[[Stage], None]] = None,
) -> Optional[Decompiled]:
    """
    Папка с декомпилированной моделью - из кэша или после Crowbar

    Args:
        weapon_key:     Ключ записи кэша и метка для логов. Для общих ресурсов
                        (руки, анимации классов) годится синтетический ключ.
        misc_vpk_path:  tf2_misc_dir.vpk - из него извлекается модель.
        mdl_candidates: Пути MDL внутри VPK в порядке приоритета.
        cancelled:      Проверка отмены, вызывается между долгими шагами.
        on_progress:    Уведомление о стадии перед долгим шагом

    Returns:
        Decompiled, либо None - если модель не нашлась в VPK или работу отменили

    Raises:
        DecompileError: нет VPK, нет Crowbar или Crowbar завершился с ошибкой
    """
    stop = cancelled or (lambda: False)

    def progress(stage: Stage) -> None:
        if on_progress is not None:
            on_progress(stage)

    if not misc_vpk_path or not os.path.exists(misc_vpk_path):
        raise DecompileError(f"VPK not found: {misc_vpk_path}")

    crowbar = os.path.abspath(TF2Paths.get_crowbar_path())
    if not os.path.exists(crowbar):
        raise DecompileError(f"Crowbar not found: {crowbar}")

    # Кэш: проверяем КАЖДОГО кандидата
    # Ключ кэша включает путь MDL, а сохраняется запись под тем путём, который
    # реально нашёлся. Проверка только первого кандидата означала бы вечный
    # промах для всего, что лежит не по своему прямому пути (шапки в workshop/,
    # мультиклассовые модели): такие модели декомпилировались заново каждый раз.
    # Промах стоит один stat(), так что перебор здесь бесплатный
    for candidate in mdl_candidates:
        hit = decompile_cache.get_cached_decompile(
            weapon_key, misc_vpk_path, candidate
        )
        if hit:
            logger.info(f"[decomp] кэш: {weapon_key} ({candidate})")
            return Decompiled(directory=hit, mdl_rel=candidate, cached=True)

    if stop():
        return None

    found_rel = _first_existing(misc_vpk_path, mdl_candidates, stop)
    if not found_rel:
        logger.warning(
            f"[decomp] MDL не найден в VPK для {weapon_key}. "
            f"Пробовали: {list(mdl_candidates)[:3]}"
        )
        return None

    # Одна распаковка на модель. Превью и поиск стилей открывают её разом -
    # было два Crowbar на одну модель одновременно, второй ждёт первого и
    # берёт готовое. Та же модель под другим ключом (модель класса у тела,
    # у насмешки и у шапки «На модели») второй раз не распаковывается
    lock = _model_lock(misc_vpk_path, found_rel)
    waiting = False
    while not lock.acquire(timeout=0.25):
        if stop():
            return None
        if not waiting:
            waiting = True
            progress(Stage.DECOMPILING)     # её уже распаковывает другой поток
    try:
        hit = decompile_cache.get_cached_decompile(weapon_key, misc_vpk_path, found_rel)
        if hit:
            return Decompiled(directory=hit, mdl_rel=found_rel, cached=True)
        same = decompile_cache.find_same_model(misc_vpk_path, found_rel)
        if same and weapon_key.startswith(SCENE_KEY):
            decompile_cache.touch(same)
            return Decompiled(directory=same, mdl_rel=found_rel, cached=True)
        copied = (decompile_cache.save_to_cache(weapon_key, misc_vpk_path, found_rel, same)
                  if same else None)
        if copied:
            logger.info(f"[decomp] {weapon_key}: та же модель уже распакована - копия")
            return Decompiled(directory=copied, mdl_rel=found_rel, cached=True)
        return _extract_and_decompile(
            weapon_key, misc_vpk_path, found_rel, crowbar, stop, progress
        )
    finally:
        lock.release()


def decompile_into(
    weapon_key: str,
    misc_vpk_path: str,
    mdl_candidates: Sequence[str],
    target_dir: str,
    **kwargs,
) -> Optional[str]:
    """
    `ensure_decompiled` + своя копия в target_dir: сборка и экспорт правят
    SMD/QC на месте, а запись кэша должна остаться как её отдал Crowbar

    Returns:
        Путь к QC в target_dir, либо None (как у ensure_decompiled)
    """
    found = ensure_decompiled(weapon_key, misc_vpk_path, mdl_candidates, **kwargs)
    if found is None:
        return None
    try:
        return decompile_cache.restore_from_cache(found.directory, target_dir)
    finally:
        if not found.cached:
            shutil.rmtree(found.directory, ignore_errors=True)


def prefetch(misc_vpk_path: str, models: Sequence[tuple],
             cancelled: Optional[Callable[[], bool]] = None) -> None:
    """
    Распаковывает модели сцены одновременно: ``models`` - [(ключ, [пути MDL])]

    Не ждёт и об ошибках молчит: сцена следом зовёт `ensure_decompiled` по
    порядку, как раньше, и либо застаёт готовое, либо ждёт замок своей модели.
    Crowbar почти весь однопоточный, три модели разом вдвое быстрее, чем подряд
    """
    def one(key: str, candidates: Sequence[str]) -> None:
        try:
            got = ensure_decompiled(key, misc_vpk_path, candidates, cancelled=cancelled)
        except Exception as exc:                              # noqa: BLE001
            logger.debug(f"[decomp] заранее не вышло, {key}: {exc}")
            return
        if got is not None and not got.cached:
            shutil.rmtree(got.directory, ignore_errors=True)

    for key, candidates in models:
        threading.Thread(target=one, args=(key, candidates), daemon=True,
                         name=f"decomp-{key}").start()


#: Начало ключей, под которыми модели берут сцены (тело класса, реквизит,
#: анимации). По ним запись никто не ищет (find_cached_qc_for_weapon), поэтому
#: своя копия модели им не нужна
SCENE_KEY = "__"

#: {(VPK, модель): замок} - см. ensure_decompiled
_MODEL_LOCKS: dict = {}
_MODEL_LOCKS_GUARD = threading.Lock()


def _model_lock(vpk_path: str, mdl_rel: str) -> threading.Lock:
    key = (os.path.normcase(vpk_path), game_path(mdl_rel))
    with _MODEL_LOCKS_GUARD:
        return _MODEL_LOCKS.setdefault(key, threading.Lock())


def _first_existing(
    misc_vpk_path: str,
    candidates: Sequence[str],
    stop: Callable[[], bool],
) -> Optional[str]:
    """Первый кандидат, который есть в VPK. None - ни одного (или отмена)"""
    from src.services.model_locator import first_existing
    return first_existing(misc_vpk_path, candidates, stop)[0]


def _read_animations(mdl_file: str, target_dir: str) -> bool:
    """Папка модели анимаций без Crowbar. False - это другая модель или
    прочитать её не вышло"""
    if not mdl_file.endswith("_animations.mdl"):
        return False
    try:
        with open(mdl_file, "rb") as f:
            mdl_anims.write_folder(f.read(), os.path.basename(mdl_file)[:-4], target_dir)
        return True
    except mdl_anims.Unsupported as exc:
        logger.warning(f"[decomp] {os.path.basename(mdl_file)} читает Crowbar: {exc}")
        return False


def _order_folders(qc_path: str, mdl_file: str, misc_vpk_path: str) -> None:
    try:
        pak = open_vpk_cached(misc_vpk_path)
        with open(mdl_file, "rb") as f:
            mdl_mesh.order_cdmaterials(qc_path, f.read(), lambda path: f"materials/{path}.vmt" in pak)
    except Exception as exc:                          # noqa: BLE001
        logger.warning(f"[decomp] порядок папок материалов не проверен: {exc}")


def _extract_and_decompile(
    weapon_key: str,
    misc_vpk_path: str,
    mdl_rel: str,
    crowbar: str,
    stop: Callable[[], bool],
    progress: Callable[[Stage], None],
) -> Optional[Decompiled]:
    """Распаковка набора файлов модели + Crowbar + сохранение в кэш"""
    mdl_dir: Optional[str] = None
    decomp_dir: Optional[str] = None
    cached_dir: Optional[str] = None
    try:
        progress(Stage.EXTRACTING)
        mdl_dir = tempfile.mkdtemp(prefix="tf2sg_mdl_")
        extracted = TF2VPKExtractService.extract_file_set(
            misc_vpk_path, mdl_rel, mdl_dir
        )
        mdl_file = next((f for f in extracted if f.endswith(".mdl")), None)
        if not mdl_file:
            raise DecompileError(
                f"MDL file missing after extraction: {extracted}"
            )
        if stop():
            return None

        # Не mkdtemp: он закрывает папку правами, и они уехали бы в кэш
        decomp_dir = os.path.join(tempfile.gettempdir(), f"tf2sg_decomp_{uuid.uuid4().hex}")
        os.mkdir(decomp_dir)
        if not (weapon_key.startswith(SCENE_KEY) and _read_animations(mdl_file, decomp_dir)):
            progress(Stage.DECOMPILING)
            logger.info(f"[decomp] Crowbar: {os.path.basename(mdl_file)} → {decomp_dir}")
            qc_path = ModelBuildService.decompile(mdl_file, decomp_dir, crowbar)
            _order_folders(qc_path, mdl_file, misc_vpk_path)

        # Разбор подменённой модели (прелоадер) без оригинала в кэш не идёт:
        # ключ кэша - время каталога VPK, а прелоадер и проверка файлов в
        # Steam меняют только архивы, и подмена жила бы в кэше вечно
        from src.services import game_integrity
        cached_dir = None if game_integrity.is_modified(mdl_rel[:-4]) else (
            decompile_cache.save_to_cache(weapon_key, misc_vpk_path, mdl_rel, decomp_dir,
                                          move=True))
        return Decompiled(
            directory=cached_dir or decomp_dir,
            mdl_rel=mdl_rel,
            cached=bool(cached_dir),
        )

    except DecompileError:
        raise
    except Exception as exc:
        logger.error(f"[decomp] ошибка для {weapon_key}: {exc}", exc_info=True)
        raise DecompileError(f"Decompile error: {exc}") from exc
    finally:
        if mdl_dir:
            shutil.rmtree(mdl_dir, ignore_errors=True)
        # temp-папку убираем только когда её содержимое уже лежит в кэше:
        # иначе вызывающий продолжает читать SMD именно из неё
        if decomp_dir and cached_dir:
            shutil.rmtree(decomp_dir, ignore_errors=True)
