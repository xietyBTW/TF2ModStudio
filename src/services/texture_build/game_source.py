"""
Оригиналы игры и общие записи VMT: VTF/VMT материала из игровых VPK,
$basetexture родного VMT, правка VMT человека поверх записанного
"""

import os
from pathlib import Path
from typing import Callable, Optional, Tuple

from src.services import qc_skin_parser, vmt_parse
from src.services.game_vpk_reader import GameVtf  # noqa: F401 - часть контракта модуля
from src.services.tf2_vpk_extract_service import TF2VPKExtractService
from src.services.vmt_service import VMTService
from src.shared.file_utils import copy_file_safe
from src.shared.logging_config import get_logger
from src.shared.team_names import is_blue, team_form

logger = get_logger(__name__)


def write_material_vmt(target_vmt_path, base_vmt_path, cdmaterials_path: str, tex_name: str) -> None:
    """
    Записывает VMT вторичного материала (extra / variant / shared / BLU)

    Если базовый VMT существует - копирует его и переставляет $basetexture
    на tex_name; иначе создаёт VMT из шаблона по $cdmaterials
    """
    if base_vmt_path.exists():
        copy_file_safe(base_vmt_path, target_vmt_path)
        VMTService.update_vmt_basetexture_path(str(target_vmt_path), cdmaterials_path, tex_name)
    else:
        VMTService.create_vmt_template_from_cdmaterials(str(target_vmt_path), cdmaterials_path, tex_name)
    logger.info(f"Создан VMT вторичного материала: {target_vmt_path.name}")


def is_eye_vmt(vmt_path) -> bool:
    """Глаз персонажа: шейдер EyeRefract, картинка в нём - радужка $iris"""
    from src.services import vmt_parse

    if not vmt_path or not Path(vmt_path).is_file():
        return False
    text = Path(vmt_path).read_text(encoding='utf-8', errors='replace')
    return vmt_parse.parse(text).shader.lower() == 'eyerefract'


def write_eye_vmt(target_vmt_path, eye_vmt_path, cdmaterials_path: str, tex_name: str) -> None:
    """Глаз со своей радужкой: игровой VMT, где $iris смотрит на текстуру мода

    $basetexture шейдер глаза не читает, и ставить его нельзя - поэтому не
    write_material_vmt. Ключ правится только в корне: $iris внутри запасного
    блока Eyes_dx8 - для DirectX 8, его не трогаем
    """
    from src.services import vmt_spread

    text = Path(eye_vmt_path).read_bytes().decode('utf-8', errors='replace')
    texture = VMTService._get_texture_path_from_cdmaterials(cdmaterials_path, tex_name)
    Path(target_vmt_path).write_bytes(
        vmt_spread.set_key(text, '$iris', f'"{texture}"').encode('utf-8'))
    logger.info(f"Глаз '{tex_name}': своя радужка {texture}")


def get_original_vtf_bytes(
    mat_name: str,
    cdmaterials_paths,
    textures_vpk: Optional[str],
    misc_vpk: Optional[str],
    log_not_found: bool = True,
) -> Optional[bytes]:
    """Байты оригинального VTF (см. find_original_vtf)"""
    found = find_original_vtf(
        mat_name, cdmaterials_paths, textures_vpk, misc_vpk, log_not_found)
    return found.data if found else None


def find_original_vtf(
    mat_name: str,
    cdmaterials_paths,          # str | list[str] | None
    textures_vpk: Optional[str],
    misc_vpk: Optional[str],
    log_not_found: bool = True,
) -> Optional[GameVtf]:
    """
    Оригинальный VTF материала из игры - той же цепочкой, что у превью
    (MaterialResolver.find_vtf): VMT -> $basetexture, без VMT - догадки

    Пути $cdmaterials разрешаются общей нормализацией: Crowbar-префикс
    ``console\\`` снимается, '../../effects' рядом с 'models/player/spy' -
    это 'models/effects', где лежит убер-эффект

    Returns:
        GameVtf или None если не найдено
    """
    found, has_own_texture = _find(mat_name, cdmaterials_paths, textures_vpk, misc_vpk)
    if found:
        return found
    if not has_own_texture:
        # Не потеря, а неверный вопрос: у EyeRefract (глаза персонажей)
        # $basetexture нет вовсе - картинка собирается из $Iris и
        # $CorneaTexture. Копировать в мод тут нечего
        logger.info(
            f"У материала '{mat_name}' нет своей текстуры "
            f"($basetexture в VMT отсутствует) - оригинал не нужен"
        )
    elif log_not_found:
        logger.warning(
            f"Оригинальный VTF не найден в игре для '{mat_name}' "
            f"(cdmaterials={cdmaterials_paths})"
        )
    else:
        logger.debug(f"Shared texture не в основном cdmaterials, пропускаем: '{mat_name}'")
    return None


def vtf_via_vmt(mat_lower: str, cdmaterials: list,
                 textures_vpk: str, misc_vpk: str) -> Tuple[Optional[bytes], bool]:
    """Сырые байты VTF материала - без краски и без PNG: в мод ложится ровно
    тот файл, что в игре, командный цвет из VMT движок накладывает сам

    Returns:
        (байты | None, есть ли у материала своя текстура). Второе нужно
        ради лога: у шейдеров вроде EyeRefract $basetexture нет вовсе, и
        «оригинал не найден» для них - не потеря, а неверный вопрос
    """
    found, has_own = _find(mat_lower, cdmaterials, textures_vpk, misc_vpk)
    return (found.data if found else None), has_own


def _find(mat_name, cdmaterials_paths, textures_vpk, misc_vpk) -> Tuple[Optional[GameVtf], bool]:
    from src.services import texture_guess
    from src.services.game_vpk_reader import GameVpkReader
    from src.services.material_resolver import MaterialResolver

    if cdmaterials_paths is None:
        raw: list = []
    elif isinstance(cdmaterials_paths, str):
        raw = [cdmaterials_paths]
    else:
        raw = list(cdmaterials_paths)
    cdmats = qc_skin_parser.resolve_cdmaterials(raw)
    name = mat_name.lower()
    try:
        reader = GameVpkReader([textures_vpk, misc_vpk])
        try:
            resolver = MaterialResolver(reader, "", apply_tint=False)
            found = resolver.find_vtf(
                name, cdmats, guesses=(texture_guess.weapon_paths(name)
                                       + [f"models/player/{name}/{name}"]))
            info = resolver.describe(name, cdmats)
            return found, not (info.vmt_path and not info.basetexture)
        finally:
            reader.close()
    except Exception as exc:                       # noqa: BLE001
        logger.warning(f"Поиск оригинала '{mat_name}': {exc}")
        return None, True


def extract_original_vmt(
    cdmaterials_path: Optional[str],
    texture_filename: str,
    tf2_textures_vpk: Optional[str],
    tf2_misc_vpk: str,
    decompile_dir,
) -> Optional[str]:
    """
    Извлекает оригинальный VMT текстуры из игровых VPK

    Порядок: tf2_textures_dir.vpk -> tf2_misc_dir.vpk (Valve кладёт текстуры
    то туда, то туда). Возвращает путь к извлечённому VMT или None
    """
    if not cdmaterials_path:
        return None
    if tf2_textures_vpk:
        vmt = TF2VPKExtractService.extract_vmt_file(
            tf2_textures_vpk, cdmaterials_path, texture_filename, decompile_dir
        )
        if vmt:
            logger.info(f"Извлечен VMT файл: {vmt}")
            return vmt
    vmt = TF2VPKExtractService.extract_vmt_file(
        tf2_misc_vpk, cdmaterials_path, texture_filename, str(decompile_dir)
    )
    if vmt:
        logger.info(f"Извлечен VMT файл из misc: {vmt}")
    return vmt


def read_vmt_basetexture(vmt_path: str) -> Optional[str]:
    """Читает $basetexture из VMT (путь к VTF без расширения, как в файле)

    Нужно для «use game original»: у головы/варианта имя VTF ≠ имя материала
    (demoman_head_red -> $basetexture "models/player/demo/demoman_head"), поэтому
    реальный VTF резолвим именно по $basetexture, а не по имени материала"""
    try:
        import re as _re_bt
        with open(vmt_path, encoding='utf-8', errors='ignore') as _f:
            _txt = _f.read()
        m = _re_bt.search(r'"?\$basetexture"?\s+"([^"]+)"', _txt, _re_bt.IGNORECASE)
        return m.group(1).strip() if m else None
    except Exception:
        return None


def find_vmt_or_red(name, ctx, slots):
    """Родной VMT материала, а у дописанного синего (золото «сделать
    командным») - VMT его красного: своего в игре нет, вид тот же"""
    found = find_original_vmt(name, ctx, slots)
    if not found and is_blue(name):
        found = find_original_vmt(team_form(name)[0], ctx, slots)
    return found


def find_original_vmt(name, ctx, slots):
    """Родной VMT материала по путям $cdmaterials модели (или None)

    Пути разрешённые, как у поиска VTF (get_original_vtf_bytes): у тела
    шпиона убер-эффект invulnfx лежит по `..\\..\\effects` рядом с
    `models\\player\\spy`, и по сырому пути его VMT не находился
    """
    for _cd in qc_skin_parser.resolve_cdmaterials(
            list(slots.original_cdmaterials_paths or [])):
        found = extract_original_vmt(
            _cd, name, slots.tf2_textures_vpk, slots.tf2_misc_vpk,
            ctx.decompile_dir)
        if found and os.path.exists(found):
            return found
    return None


def own_look(name, ctx, slots) -> Path:
    """VMT, с которого писать материал со своей картинкой: его игровой, как и
    показывает превью. Стекло остаётся прозрачным, огонёк огнемёта светится.
    Нет такого в игре (своя модель) - главный"""
    found = find_vmt_or_red(name, ctx, slots)
    return Path(found) if found else slots.vmt_path


def drop_uv_maps(vmt_path) -> None:
    """У своей модели своя развёртка: карта блеска обреза легла бы пятнами"""
    from src.services.part_materials import without_uv_maps

    path = Path(vmt_path)
    path.write_text(without_uv_maps(path.read_text(encoding='utf-8', errors='replace')),
                    encoding='utf-8')


def game_texture(name, ctx, slots) -> Optional[str]:
    """$basetexture родного VMT материала, если такая текстура есть в игре
    (путь без materials/ и .vtf), иначе None"""
    from src.services.tf2_vpk_extract_service import _open_vpk_cached

    found = find_original_vmt(name, ctx, slots)
    bt = read_vmt_basetexture(found) if found else None
    if not bt:
        return None
    bt = bt.replace('\\', '/').strip().strip('/')
    want = f"materials/{bt.lower()}.vtf"
    for vpk_path in filter(None, (slots.tf2_textures_vpk, slots.tf2_misc_vpk)):
        try:
            pak = _open_vpk_cached(vpk_path) if os.path.exists(vpk_path) else None
        except Exception:   # noqa: BLE001 - нет архива: проверим следующий
            pak = None
        if pak is not None and want in pak:
            return bt
    return None


def basetexture_fps(vmt_path) -> Optional[float]:
    """Частота прокси AnimatedTexture, который листает $basetexture (или
    None). Только он: у тел есть и прокси огня по $detail"""
    from src.services import vmt_parse

    try:
        text = Path(vmt_path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    for node in vmt_parse.blocks_named(vmt_parse.parse(text).root, "animatedtexture"):
        var = str(node.get("animatedtexturevar") or "").strip().lstrip("$").lower()
        if var == "basetexture":
            try:
                return float(node.get("animatedtextureframerate"))
            except (TypeError, ValueError):
                return None
    return None


def basetexture_chosen(edited_vmt, game_vmt) -> bool:
    """В правке $basetexture другой, чем в игровом VMT материала

    Без игрового VMT сравнить не с чем - считаем, что правили старый путь
    (как было до этой проверки)
    """
    def norm(path):
        base = read_vmt_basetexture(str(path)) if path else None
        if not base:
            return None
        from src.shared.game_paths import texture_key
        return texture_key(base)

    if not (game_vmt and Path(game_vmt).exists()):
        return False
    edited, game = norm(edited_vmt), norm(game_vmt)
    return bool(edited and game and edited != game)


def texture_chosen(name: str, game_vmt) -> bool:
    """Направил ли человек материал `name` в редакторе на другую текстуру

    У материала своей модели игрового VMT нет - сравниваем с текстом, который
    редактор показал как исходный
    """
    from src.services.edited_vmt_service import EditedVMTService
    from src.shared.game_paths import texture_key

    edited = edited_vmt(name)
    if not edited or (game_vmt and Path(game_vmt).exists()):
        return bool(edited) and basetexture_chosen(edited, game_vmt)
    mine, shown = (texture_key(vmt_parse.parse(text or '').get('basetexture') or '')
                   for text in (EditedVMTService.get_text(name),
                                EditedVMTService.read_original_backup(name)))
    return bool(mine and shown and mine != shown)


def edited_vmt(name: str) -> Optional[str]:
    """Файл правки VMT материала `name` из редактора или None"""
    from src.services.edited_vmt_service import EditedVMTService

    edited = EditedVMTService.get_edited_vmt(name)
    return edited if edited and os.path.exists(edited) else None


def put_edited_vmt(name: str, vmt_path, orig_vmt, patched_dir: str,
                   own_texture: bool = True) -> bool:
    """
    Правка VMT материала `name` из редактора - в `vmt_path`. Одно правило на
    все материалы мода (главный, доп., синий, вариант): own_texture - VTF
    материала лежит в моде, и $basetexture правки переводится на него, если
    человек не выбрал в правке свой (texture_chosen). False - правки нет,
    файл не тронут
    """
    edited = edited_vmt(name)
    if not edited:
        return False
    copy_file_safe(edited, vmt_path)
    if own_texture and not texture_chosen(name, orig_vmt):
        VMTService.update_vmt_basetexture_path(str(vmt_path), patched_dir, name)
    logger.info(f"[{name}] VMT из редактора")
    return True


def apply_edited_vmt(name, vmt_path, orig_vmt, slots, own_texture: bool,
                      strip_paints: bool = False) -> None:
    """
    Правка VMT из редактора поверх того, что записала сборка для доп.
    материала (голова тела, «Прочее», второй материал шапки). strip_paints -
    шапка без «Красок из игры»: прокси краски снимаются и здесь, как у
    главного, иначе второй материал красился бы, а главный нет
    """
    put_edited_vmt(name, vmt_path, orig_vmt, slots.patched_cdmaterials_path, own_texture)
    if strip_paints and Path(vmt_path).exists():
        VMTService.remove_paint_proxies(str(vmt_path))


def put_silent_edit(name, file_name, ctx, slots, own_texture: bool) -> None:
    """
    Правка VMT материала, про который сборка не спрашивает: рукав в модели
    рук, служебный. `file_name` - под каким именем он в моде. Синий без своей
    правки берёт правку красного, как и показывает редактор
    """
    from src.services.part_materials import overlay_vmt

    vmt = slots.vmt(file_name)
    if not vmt.exists():
        return
    base, blue = team_form(name)
    owner = next((n for n in (name, *((f"{base}_red", base) if blue else ())) if edited_vmt(n)), None)
    if owner is None:
        return
    text = _vmt_text(edited_vmt(owner))
    if owner != name:
        games = [find_original_vmt(n, ctx, slots) for n in (name, owner)]
        if not all(games):
            return
        text = overlay_vmt(*map(_vmt_text, games), text)
    vmt.write_text(text, encoding="utf-8")
    if own_texture and not basetexture_chosen(vmt, find_vmt_or_red(name, ctx, slots)):
        VMTService.update_vmt_basetexture_path(str(vmt), slots.patched_cdmaterials_path, file_name)
    logger.info(f"[{file_name}] VMT из редактора")


def _vmt_text(path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def texture_reader(local_root: Optional[Path], vpk_paths) -> Callable[[str], Optional[bytes]]:
    """Читалка текстур по пути из VMT: сначала файлы мода
    (`local_root`/materials), затем VPK игры"""
    from src.services.game_vpk_reader import GameVpkReader

    paks = [p for p in (vpk_paths or []) if p]
    reader = GameVpkReader(paks) if paks else None

    def read(texture: str) -> Optional[bytes]:
        from src.services.mod_textures import texture_key
        key = texture_key(texture)
        if local_root is not None:
            local = Path(local_root) / "materials" / f"{key}.vtf"
            if local.is_file():
                return local.read_bytes()
        return reader.find_vtf_for_basetexture(key) if reader else None

    return read
