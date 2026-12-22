"""
Мод с масками маскировки шпиона: только VTF+VMT по игровому пути
materials/models/player/spy/, без декомпиляции и компиляции модели
"""

import os
from pathlib import Path

from src.data.player_characters import SPY_DISGUISE_MASKS
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL
from src.shared.file_utils import ensure_directory_exists, copy_file_safe
from src.shared.logging_config import get_logger
from .packaging_service import PackagingService
from .texture_build.game_source import extract_original_vmt, put_edited_vmt, write_material_vmt
from .texture_service import TextureService
from .tf2_paths import TF2Paths

logger = get_logger(__name__)


def _game_vmt(name: str, folder: str, ctx, tf2_root_dir: str) -> Path:
    """Игровой VMT маски: без него маска не блестит и видна в невидимости"""
    _, misc_vpk, _ = TF2Paths.resolve(tf2_root_dir)
    found = extract_original_vmt(folder, name, TF2Paths.resolve_textures_vpk(tf2_root_dir),
                                 misc_vpk, ctx.decompile_dir)
    return Path(found or ctx.decompile_dir / f"{name}.vmt")


def build_spy_masks_vpk(
    ctx,
    image_path,
    size,
    format_type,
    flags,
    vtf_options,
    filename,
    export_folder,
    language,
    extra_texture_callback,
    tf2_root_dir,
    keep_temp_on_error,
    debug_mode,
    t,
    vtf_for=None,
):
    """
    Строит VPK-мод с кастомными масками маскировки шпиона

    В отличие от player skin, здесь НЕТ деcompile/patch/compile - только
    VTF+VMT файлы по оригинальному пути materials/models/player/spy/.
    Это гарантирует что body-текстуры шпиона остаются из игры
    """
    try:
        # Папка для текстур масок внутри vpkroot
        masks_dir = ctx.vpkroot_dir / "materials" / "models" / "player" / "spy"
        ensure_directory_exists(masks_dir)

        # Оригинальный cdmaterials - нужен для VMT $basetexture
        spy_cdmat = "models/player/spy"

        any_created = False

        for cls_key, vtf_name, name_en, name_ru, btn in SPY_DISGUISE_MASKS:
            mask_vtf_path = masks_dir / f"{vtf_name}.vtf"
            mask_vmt_path = masks_dir / f"{vtf_name}.vmt"

            # Спрашиваем пользователя через стандартный callback
            mask_img = extra_texture_callback(vtf_name, "spy") if extra_texture_callback else None
            # Свои настройки карточки маски (шестерёнка) поверх общих
            m_size, m_fmt, m_flags, m_opts = (vtf_for(vtf_name) if vtf_for
                                              else (size, format_type, flags, vtf_options))

            if mask_img == EXTRA_TEX_USE_GAME_ORIGINAL:
                # Мод пишет маски по игровому пути: без файла игра и так
                # берёт свою, копия была бы тем же файлом под тем же именем
                logger.info(f"Маска из игры, в мод не кладём: {vtf_name}")
            elif mask_img and str(mask_img).lower().endswith('.vtf'):
                # В карточку маски загрузили готовый VTF - копируем как есть
                copy_file_safe(mask_img, mask_vtf_path)
                logger.info(f"Маска: готовый VTF скопирован → {vtf_name}.vtf")
            elif mask_img and os.path.isfile(mask_img):
                # Конвертируем изображение пользователя.
                # ВАЖНО: имя PNG должно совпадать с именем VTF (без _tmp),
                # иначе create_vtf создаст файл с неправильным именем
                tmp_png = masks_dir / f"{vtf_name}.png"
                TextureService.process_image(mask_img, tmp_png, m_size)
                vtf_flags, merged = TextureService.resolve_vtf_flags_and_options(m_flags, m_opts, drop_normal=True)
                TextureService.create_vtf(str(tmp_png), str(masks_dir), m_fmt, vtf_flags, merged)
                if tmp_png.exists():
                    tmp_png.unlink()
                logger.info(f"Создан VTF маски: {vtf_name}.vtf")
            else:
                # Пользователь пропустил - не включаем
                logger.debug(f"Маска пропущена: {vtf_name}")

            game_vmt = _game_vmt(vtf_name, spy_cdmat, ctx, tf2_root_dir)
            edited = put_edited_vmt(vtf_name, mask_vmt_path, game_vmt, spy_cdmat)
            if mask_vtf_path.exists() and not edited:
                write_material_vmt(mask_vmt_path, game_vmt, spy_cdmat, vtf_name)
            any_created = any_created or mask_vmt_path.exists()

        if not any_created:
            ctx.cleanup(on_error=True, keep_on_error=keep_temp_on_error, debug_mode=debug_mode)
            return False, t.get('error_no_textures', 'No mask textures were provided.')

        # Пакуем VPK
        vpk_path = PackagingService.create_vpk_file(ctx, filename, export_folder, language)
        ctx.cleanup(on_error=False, keep_on_error=keep_temp_on_error, debug_mode=debug_mode)
        logger.info(f"VPK масок шпиона готов: {vpk_path}")
        return True, vpk_path

    except Exception as exc:
        logger.error(f"build_spy_masks_vpk: {exc}", exc_info=True)
        if ctx:
            ctx.cleanup(on_error=True, keep_on_error=keep_temp_on_error, debug_mode=debug_mode)
        return False, str(exc)
