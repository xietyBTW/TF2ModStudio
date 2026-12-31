"""
Стадия «доп. материалы»: столбцы $texturegroup кроме главного, «Прочее»
(убер/зомби-варианты), служебные/ЧС материалы оригиналом, изолированные
плечи рук и материалы, следующие за общей текстурой
"""

import os
from pathlib import Path

from src.services import build_notes
from src.services.texture_service import TextureService
from src.services.vmt_service import VMTService
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL
from src.shared.file_utils import copy_file_safe
from src.shared.logging_config import get_logger

from . import game_source

logger = get_logger(__name__)


def build_extra_material_textures(
    extra_materials, weapon_key, ctx, slots, tex,
    extra_texture_callback, animated_fps, strip_paints: bool = False,
) -> dict:
    """
    Создаёт VTF+VMT для доп. материалов модели (столбцы 1+ RED-строки
    $texturegroup: shell, scope и т.п.). На каждый материал спрашивает
    текстуру через callback, либо берёт оригинал из игры, либо пропускает

    strip_paints - шапка без «Красок из игры» (см. game_source.apply_edited_vmt)

    Returns:
        {material_name: vtf_path} - для последующего копирования в BLU
    """
    from src.data.material_filter import is_editable_material
    vtf_paths = {}

    # Сколько ещё спросим после этого. Число едет в вопрос: предлагать
    # «и так для остальных», когда остальных нет, - врать человеку.
    # Считается только здесь: остальные вызовы callback условные (BLU,
    # главный материал), и обещать по ним нечего
    for asked, name in enumerate(extra_materials):
        logger.info(f"Создаем текстуры для дополнительного материала: {name}")
        # Спрашиваем пользователя - нужна ли отдельная текстура для этого материала
        img = extra_texture_callback(
            name, weapon_key, len(extra_materials) - asked - 1) if extra_texture_callback else None
        # Родной VMT материала: из него берутся и $basetexture, и шейдер
        orig_vmt = game_source.find_original_vmt(name, ctx, slots)
        editable = is_editable_material(name)
        # Частота анимации VMT: своей картинки, иначе главной
        fps = animated_fps
        if img == EXTRA_TEX_USE_GAME_ORIGINAL:
            if _from_game(name, orig_vmt, editable, slots, ctx, strip_paints, vtf_paths):
                continue
            # Совсем ничего - НЕ подменяем текстурой тела
            img = None

        if img and not os.path.isfile(img):
            logger.warning(f"Файл не найден: {img}")
            img = None
        if img:
            # Пользователь предоставил отдельное изображение для этого материала
            logger.info(f"Используем отдельное изображение для {name}: {img}")
            fps = _render_own_image(name, img, slots, tex)
        elif not slots.vtf(name).exists() and not game_source.texture_chosen(name, orig_vmt):
            # В мод попадает ТОЛЬКО то, что пользователь явно загрузил
            # или выбрал «использовать из игры». Всё остальное движок
            # найдёт через другие $cdmaterials пути - не добавляем
            build_notes.warn(f"У материала {name} нет картинки: в игре он будет фиолетовым")
            continue

        vtf_paths[name] = slots.vtf(name)
        if game_source.is_eye_vmt(orig_vmt):
            # Глаз: картинка - радужка, а шейдер, роговица и блик игровые
            game_source.write_eye_vmt(
                slots.vmt(name), orig_vmt, slots.patched_cdmaterials_path, name)
            continue
        base = game_source.own_look(name, ctx, slots)
        game_source.write_material_vmt(slots.vmt(name), base, slots.patched_cdmaterials_path, name)
        if base == slots.vmt_path:
            game_source.drop_uv_maps(slots.vmt(name))
        game_source.apply_edited_vmt(name, slots.vmt(name), orig_vmt, slots, True, strip_paints)
        if fps:
            VMTService.enable_animated_basetexture(str(slots.vmt(name)), fps)
    return vtf_paths


def _from_game(name, orig_vmt, editable, slots, ctx, strip_paints, vtf_paths) -> bool:
    """
    «Использовать из игры». Поиск VTF по ИМЕНИ МАТЕРИАЛА ненадёжен: у головы/
    варианта имя VTF ≠ имя материала (demoman_head_red -> $basetexture
    "models/player/demo/demoman_head"), и старый fallback подставлял текстуру
    ТЕЛА (главную) - отсюда «голова с текстурой тела». Поэтому VTF ищется по
    $basetexture родного VMT

    Returns:
        True - материал записан (VTF+VMT или один VMT); False - в игре ничего
    """
    vmt_path = slots.vmt(name)
    if orig_vmt and not editable:
        # Служебный из «Прочего» оставили игровым: родного VMT
        # достаточно - его $basetexture смотрит в игру, а копия VTF
        # была бы мёртвым весом (у зомби-кожи это по 700 КБ на штуку).
        # Обычным доп. материалам VTF нужен: с него BLU-цикл снимает
        # RED-вариант, когда синего в игре нет
        write_variant_original(vmt_path, orig_vmt, name, slots, ctx, strip_paints)
        return True
    logger.info(f"Извлекаем оригинал из игры для: {name}")
    game_vtf = None
    bt = game_source.read_vmt_basetexture(orig_vmt) if orig_vmt else None
    if bt:
        bt_dir, bt_name = os.path.split(bt.replace('\\', '/').strip().strip('/'))
        game_vtf = game_source.find_original_vtf(
            bt_name,
            ([bt_dir] if bt_dir else []) + list(slots.original_cdmaterials_paths or []),
            slots.tf2_textures_vpk, slots.tf2_misc_vpk,
            log_not_found=False,
        )
    if game_vtf is None:
        game_vtf = game_source.find_original_vtf(
            name, slots.original_cdmaterials_paths,
            slots.tf2_textures_vpk, slots.tf2_misc_vpk,
            log_not_found=False,
        )
    if game_vtf:
        # Копия нужна BLU-циклу (он снимает с неё RED-вариант); в мод она
        # не попадёт - game_links переведёт VMT на игру
        slots.put_game_vtf(name, game_vtf)
        # VMT: родной (сохраняет шейдер/детейл) с $basetexture,
        # перенаправленным на наш console-VTF
        base = Path(orig_vmt) if orig_vmt else slots.vmt_path
        game_source.write_material_vmt(vmt_path, base, slots.patched_cdmaterials_path, name)
        game_source.apply_edited_vmt(name, vmt_path, orig_vmt, slots, True, strip_paints)
        vtf_paths[name] = slots.vtf(name)
        logger.info(f"Оригинал из игры: {name} (VTF+VMT)")
        return True
    if orig_vmt:
        # Текстуру не нашли (глаза/зомби - абсолютные shared
        # пути): копируем VMT как есть, ссылки сами найдут
        write_variant_original(vmt_path, orig_vmt, name, slots, ctx, strip_paints)
        return True
    return False


def _render_own_image(name, img, slots, tex):
    """Своя картинка доп. материала -> его VTF с настройками его карточки
    (разрешение, формат, флаги). Возвращает частоту анимации или None"""
    mtex = tex.for_material(name)
    out_vtf = slots.vtf(name)
    if mtex.custom_vtf_path or img.lower().endswith('.vtf'):
        # Пользователь загрузил готовый VTF (глобально или в эту
        # карточку) - копируем как есть, без переконвертации
        copy_file_safe(img, out_vtf)
        return None
    # drop_normal: доп. материалы normal map не получают (иначе бамп уехал
    # бы в базовую текстуру)
    flags, merged = TextureService.resolve_vtf_flags_and_options(
        mtex.flags, mtex.vtf_options, drop_normal=True)
    if TextureService.is_animated_image(img):
        return TextureService.create_animated_vtf(
            img, str(out_vtf), mtex.size, mtex.format_type, flags, merged)
    mtex.image_to_vtf(img, f"{name}.png", flags, merged)
    return None


def write_variant_original(vmt_path, orig_vmt, name, slots=None, ctx=None,
                            strip_paints: bool = False) -> None:
    """Служебный вариант (убер/зомби) игровым: его родной VMT смотрит на
    игровую текстуру, и своей копии VTF не нужно. Родного VMT нет -
    пишем, как служебные без карточек (write_blacklisted_materials):
    материал под console-путём обязан быть, иначе он фиолетовый"""
    if orig_vmt:
        copy_file_safe(orig_vmt, vmt_path)
        logger.info(f"Оригинал из игры (только VMT): {name}")
    elif slots is not None and ctx is not None:
        write_blacklisted_materials([name], {}, ctx, slots)
    if slots is not None:
        game_source.apply_edited_vmt(
            name, vmt_path, orig_vmt, slots, False, strip_paints)


def follow_sheen_twins(ctx, slots) -> None:
    """
    Кулаки хэви рисует `<материал>_sheen`: копия материала рук ради сияния
    серий убийств. Карточки у него нет, поэтому правка VMT, карты и анимация
    основного материала переносятся и на него, иначе она кончается у запястья
    """
    from src.services.part_materials import overlay_vmt
    from src.services.vmt_effects import _add_proxies, split_proxies

    for twin in sorted(slots.vtf_output_path.glob('*_sheen.vmt')):
        main = twin.with_name(twin.name.replace('_sheen.vmt', '.vmt'))
        game = main.exists() and game_source.find_original_vmt(main.stem, ctx, slots)
        if not game or game_source.edited_vmt(twin.stem) or slots.vtf(twin.stem).exists():
            continue
        text = twin.read_text(encoding='utf-8', errors='replace')
        out = overlay_vmt(text, *(Path(p).read_text(encoding='utf-8', errors='replace')
                                  for p in (game, main)))
        kept = {name for name, _ in split_proxies(out)[1]}
        lost = ''.join(chunk for name, chunk in split_proxies(text)[1] if name and name not in kept)
        if lost:
            out = _add_proxies(out, '', lost)
        if out != text:
            twin.write_text(out, encoding='utf-8')
            logger.info(f"{twin.stem}: правки {main.stem}")


def follow_shared_textures(ctx, slots) -> None:
    """
    Служебный материал, который в игре рисуется ТОЙ ЖЕ текстурой, что и
    собранный материал мода, следует за ней

    У хэви руки (hvyweapon_red_sheen) в игре смотрят на текстуру тела
    (hvyweapon_red). Служебный материал уходил в мод игровым VMT, и со
    своей текстурой тела руки оставались стоковыми. Сравниваем $basetexture
    родных VMT: смотрящий в игру VMT служебного материала переводим на VTF
    материала, собранного из картинки человека. Только служебные: у
    материала части синяя строка без своей картинки игровая нарочно
    """
    from src.data.material_filter import is_editable_material

    from src.shared.game_paths import texture_key as norm

    own = {}
    for vtf in sorted(slots.vtf_output_path.glob('*.vtf')):
        if slots.own_vtf(vtf.stem) is None:
            continue
        orig = game_source.find_original_vmt(vtf.stem, ctx, slots)
        game = norm(game_source.read_vmt_basetexture(orig)) if orig else ''
        if game:
            own.setdefault(game, vtf.stem)
    if not own:
        return
    for vmt in sorted(slots.vtf_output_path.glob('*.vmt')):
        if is_editable_material(vmt.stem) or slots.vtf(vmt.stem).exists():
            continue
        target = own.get(norm(game_source.read_vmt_basetexture(str(vmt))))
        if target:
            VMTService.update_vmt_basetexture_path(
                str(vmt), slots.patched_cdmaterials_path, target)
            logger.info(f"{vmt.stem}: общая с {target} текстура - своя из мода")


def write_blacklisted_materials(
    blacklisted_extra, panel_extra_textures, ctx, slots,
) -> None:
    """
    Пишет ОРИГИНАЛЬНЫЙ VMT (и VTF при наличии) для служебных/ЧС материалов
    (глаза/убер/зомби и т.п.). Из-за console-cdmaterials модель ищет их VMT
    по новому пути - без него материал стал бы фиолетовым. Текстурные ссылки
    у таких VMT абсолютные, поэтому отдельный VTF чаще не нужен
    """
    # Регистр: имена группы после правки QC в нижнем регистре, а ключи
    # панели - как в превью
    _pet_keys = {k.lower() for k in (panel_extra_textures or {})}
    for _bl_mat in blacklisted_extra:
        # Пользователь заменил служебную текстуру через «Прочее» -
        # её запишет блок panel_extra_textures ниже (его правка важнее)
        if _bl_mat.lower() in _pet_keys:
            continue
        _bl_vmt = slots.vmt(_bl_mat)
        if _bl_vmt.exists():
            continue
        try:
            _src_vmt = game_source.find_vmt_or_red(_bl_mat, ctx, slots)
            if _src_vmt:
                # Родной VMT ссылается на текстуру ИГРОВЫМ путём, и он в
                # игре есть - своя копия VTF была бы мёртвым весом в моде
                # (у тела персонажа это мегабайты на голову и зомби-скины)
                copy_file_safe(_src_vmt, _bl_vmt)
            else:
                # Нет родного VMT - производный от главного.
                # Он смотрит в console-путь, значит текстуру надо положить
                _bl_orig = game_source.find_original_vtf(
                    _bl_mat, slots.original_cdmaterials_paths,
                    slots.tf2_textures_vpk, slots.tf2_misc_vpk,
                )
                if not _bl_orig:
                    continue   # ни VMT, ни VTF - движковый эффект, пропуск
                game_source.write_material_vmt(
                    _bl_vmt, slots.vmt_path, slots.patched_cdmaterials_path,
                    _bl_mat)
                slots.put_game_vtf(_bl_mat, _bl_orig)
            game_source.put_silent_edit(_bl_mat, _bl_mat, ctx, slots, own_texture=not _src_vmt)
            logger.info(f"Служебный материал записан оригиналом: {_bl_mat}")
        except Exception as _e:
            logger.warning(f"Не удалось записать служебный материал {_bl_mat}: {_e}")


def write_shoulder_iso_materials(shoulder_iso, ctx, slots, tex) -> None:
    """
    Пишет VTF+VMT для изолированных материалов плеч/тела вьюмодели (vm_<orig>)
    под главным console-путём. Источник каждого: пользовательская текстура
    (разрешена при детекте) либо оригинал тела из игры (чтобы плечи не стали
    фиолетовыми). Список готовит material_plan.apply_shoulder_isolation
    """
    for _new_name, _orig_name, _sh_src in shoulder_iso:
        _sh_vtf = slots.vtf(_new_name)
        _sh_vmt = slots.vmt(_new_name)
        # Источник уже разрешён при детекте (карточка/image_path/BLU);
        # без источника - берём оригинал из игры (без лишних диалогов)
        try:
            if _sh_src and os.path.isfile(_sh_src):
                if str(_sh_src).lower().endswith('.vtf'):
                    copy_file_safe(_sh_src, _sh_vtf)
                else:
                    _sh_png = slots.vtf_output_path / f"{_new_name}.png"
                    _mt = tex.for_material(_orig_name)   # настройки карточки плеч
                    TextureService.process_image(_sh_src, _sh_png, _mt.size)
                    _vf, _vo = TextureService.resolve_vtf_flags_and_options(_mt.flags, _mt.vtf_options, drop_normal=True)
                    TextureService.create_vtf(str(_sh_png), str(slots.vtf_output_path), _mt.format_type, _vf, _vo)
                    if _sh_png.exists():
                        _sh_png.unlink()
            elif _sh_src and slots.vtf(_sh_src).exists():
                copy_file_safe(slots.vtf(_sh_src), _sh_vtf)
            else:
                # По умолчанию - оригинальная текстура тела из игры
                # (по ОРИГИНАЛЬНОМУ имени), чтобы плечи не стали фиолетовыми
                _orig_vtf = game_source.find_original_vtf(
                    _orig_name, slots.original_cdmaterials_paths,
                    slots.tf2_textures_vpk, slots.tf2_misc_vpk
                )
                if _orig_vtf:
                    slots.put_game_vtf(_new_name, _orig_vtf)
                else:
                    ctx.warn(
                        f"Не найдена оригинальная текстура плеч '{_orig_name}' - "
                        f"плечи вьюмодели могут быть фиолетовыми."
                    )
                    continue
            game_source.write_material_vmt(
                _sh_vmt, game_source.own_look(_orig_name, ctx, slots),
                slots.patched_cdmaterials_path, _new_name)
            game_source.put_silent_edit(_orig_name, _new_name, ctx, slots, own_texture=True)
            logger.info(f"[SHOULDER ISO] записан материал плеч: {_new_name}")
        except Exception as _e:
            logger.error(f"[SHOULDER ISO] ошибка записи {_new_name}", exc_info=True)
            ctx.warn(f"Текстура рукава {_orig_name} не записана, в игре он будет фиолетовым: {_e}")
