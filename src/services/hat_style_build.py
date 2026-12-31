"""
Неоткрытые стили шапки в сборке

У стиля своя модель и свои правки (снимок из сеанса). Открытый стиль собирает
основной конвейер, остальные - отсюда, в тот же мод
"""

import hashlib
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Tuple

from src.data.translations import tr
from src.services import model_decompile_service as mds
from src.services import class_place, qc_skin_parser
from src.services.build_context import MaterialSlots
from src.services.model_build_service import ModelBuildService
from src.services.model_service import ModelService
from src.services.part_materials import overlay_vmt
from src.services.smd_service import SMDService
from src.services.texture_build import game_source, panel_extras, style_maps
from src.services.texture_build.relief import Relief
from src.services.tf2_vpk_extract_service import TF2VPKExtractService
from src.services.vmt_service import VMTService
from src.services.vpk_model_pipeline import VpkModelPipeline, materials_of, own_skin_table
from src.shared.file_utils import ensure_directory_exists
from src.shared.game_paths import game_path
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def texture_slot_key(cdmaterials_path: str, material: str) -> str:
    """
    Ключ «куда ляжет файл текстуры»: папка обхода + имя материала

    Нормализует слэши и регистр: путь приходит и в QC-виде (обратные слэши),
    и в VPK-виде (прямые), а на диске это один и тот же файл
    """
    cd = (cdmaterials_path or "").replace(chr(92), "/").strip().strip("/")
    name = (material or "").replace(chr(92), "/").strip("/")
    return f"{cd}/{name}".lower()


def _style_look(slots: MaterialSlots, main: str, extract_dir: Path) -> Callable[[str], Path]:
    """VMT, с которого пишется материал стиля: его игровой, а не главный VMT мода.
    В том уже карты и правки открытого стиля, и соседний светился бы целиком"""
    here = SimpleNamespace(decompile_dir=extract_dir)

    def look(name: str) -> Path:
        found = (game_source.find_vmt_or_red(name, here, slots)
                 or game_source.find_vmt_or_red(main, here, slots))
        return Path(found) if found else slots.vmt_path
    return look


def _apply_vmt_edits(qc_path: str, slots: MaterialSlots, kept: List[str], extract_dir: Path) -> None:
    """Правки из редактора VMT - материалам без своей картинки (со своей их
    положил render_extra_texture) и синим, у которых своей правки нет"""
    for name in kept:
        game_source.put_edited_vmt(name, slots.vmt(name), None,
                                   slots.patched_cdmaterials_path, own_texture=False)
    model = qc_skin_parser.load_model(os.path.dirname(qc_path))
    here = SimpleNamespace(decompile_dir=extract_dir)
    for red, blue in (model.team_map if model else {}).items():
        edit, vmt = game_source.edited_vmt(red), slots.vmt(blue)
        game = game_source.find_original_vmt(red, here, slots) if edit else None
        if game and vmt.exists() and red.lower() != blue.lower() and not game_source.edited_vmt(blue):
            text = [Path(p).read_bytes().decode("utf-8", errors="replace") for p in (vmt, game, edit)]
            vmt.write_bytes(overlay_vmt(*text).encode("utf-8"))


def build_extra_styles(
    ctx,
    hat_style_builds: list,
    tf2_misc_vpk: str,
    studiomdl_exe: str,
    tf_dir: str,
    language: str,
    emit_sub,
    size: Tuple[int, int],
    format_type: str,
    flags: List[str],
    vtf_options: dict,
    base_vmt_path: Path,
    bypass_prefix: str = "console",
    written_textures: Optional[dict] = None,
    textures_vpk: Optional[str] = None,
    strip_paints: bool = False,
) -> None:
    """
    Собирает доп. ИЗМЕНЁННЫЕ стили-модели шапки - каждый со СВОЕЙ моделью и
    СВОЕЙ текстурой в тот же VPK (накопленные пер-стилевые правки из UI)

    Для каждого стиля и каждой его MDL:
      1. декомпилируем MDL (с кэшем);
      2. при наличии - вставляем геометрию пользователя (replace_smd) в
         reference SMD этого стиля (скелет берём стиля);
      3. патчим $cdmaterials под console\\ (чтобы модель нашла нашу текстуру);
      4. компилируем и кладём модель в vpkroot по её $modelname;
      5. пишем текстуру стиля {texture_filename}.vtf + .vmt по console-пути

    Папка материалов у каждого стиля своя: в игре стили нередко делят
    материал, а модели мы собираем сами. Общей она остаётся у стилей с одной
    моделью (отличаются тем, что прячут на персонаже). Ошибки одного стиля
    не валят сборку
    """
    if not hat_style_builds:
        return

    written = dict(written_textures or {})
    # Свои картинки открытого стиля уже в моде, игровые копии не в счёт
    materials = ctx.vpkroot_dir / "materials"
    read_texture = game_source.texture_reader(
        ctx.vpkroot_dir, [textures_vpk, tf2_misc_vpk])
    failed: list = []
    folder_of: dict = {}        # модель стиля -> папка её материалов
    for vtf in materials.rglob("*.vtf"):
        if hashlib.sha1(vtf.read_bytes()).hexdigest() not in ctx.game_textures:
            written.setdefault(texture_slot_key(
                vtf.parent.relative_to(materials).as_posix(), vtf.stem), "")

    for number, entry in enumerate(hat_style_builds, 1):
        replace_smd = entry.get('replace_smd')
        keep_mat = bool(entry.get('keep_materials'))
        own_home = (class_place.home_smd(entry.get('home_model'), tf2_misc_vpk, str(ctx.temp_dir))
                    if replace_smd else '')
        img = entry.get('vtf_path') or entry.get('image_path')
        mapped: set = set()
        # Стиль-черновик собирается одной своей текстурой: материалы
        # частей переносит только сборка открытого стиля. Молча терять их
        # нельзя - человек их делал
        if entry.get('part_materials'):
            ctx.warn("Свои материалы частей неоткрытого стиля в мод не попали: "
                     "их собирает только открытый стиль")
        # Одна модель стиля бывает общей на все девять классов
        for mdl_rel in dict.fromkeys(entry.get('mdl_paths') or []):
            if ctx.cancelled():
                return
            mdl_norm = game_path(mdl_rel)
            if not mdl_norm:
                continue
            wk = Path(mdl_norm).stem
            built = (ctx.vpkroot_dir / mdl_norm).exists()
            prefix = folder_of.setdefault(
                mdl_norm.lower(), bypass_prefix if built else f"{bypass_prefix}\\s{number}")
            try:
                if not TF2VPKExtractService.check_mdl_exists(tf2_misc_vpk, mdl_norm):
                    raise FileNotFoundError(f"style MDL not in the game: {mdl_norm}")
                emit_sub(-1, tr(language, 'build_sub_style_model', name=wk))
                # Очки лежат как items/<класс>/summer_shades.mdl: по имени
                # модели классов попали бы в одну папку
                st_root = Path(tempfile.mkdtemp(prefix=f"{wk[:24]}_", dir=ctx.temp_dir))
                decomp_d = st_root / "decompile"
                comp_d = st_root / "compile"
                ensure_directory_exists(comp_d)

                qc_p = mds.decompile_into(wk, tf2_misc_vpk, [mdl_norm], str(decomp_d))
                if not qc_p or not os.path.exists(qc_p):
                    raise FileNotFoundError("QC file not found")

                names = materials_of(qc_p)
                if entry.get('vmt_only') and not any(map(game_source.edited_vmt, names)):
                    continue

                # Имя текстуры и cdmaterials стиля - ДО патча console\
                cds = ModelBuildService.extract_all_cdmaterials_paths_from_qc(qc_p)
                tex_name = game_name = ModelBuildService.extract_texturegroup_filename(qc_p)
                cdmat0 = ModelBuildService.extract_cdmaterials_path_from_qc(qc_p)
                if not tex_name or not cdmat0:
                    raise ValueError("no texturegroup or cdmaterials in QC")

                # Замена геометрии стиля (если пользователь загрузил свою модель)
                if replace_smd and os.path.exists(replace_smd):
                    ref_smd = VpkModelPipeline._find_decompiled_reference_smd(qc_p, wk, decomp_d)
                    if ref_smd:
                        SMDService.replace_model_sections(
                            class_place.placed(replace_smd, own_home, ref_smd, str(st_root)),
                            ref_smd, ref_smd, keep_user_materials=keep_mat, qc_path=qc_p,
                        )
                        if keep_mat:
                            ModelBuildService.define_missing_bones(qc_p, ref_smd)
                            names = own_skin_table(qc_p, ref_smd)
                            tex_name = names[0]
                    else:
                        ctx.warn(f"Своя модель стиля {wk} не встала - в мод попадёт игровая")

                # Патчим cdmaterials в папку обхода и компилируем
                ModelBuildService.patch_qc_file(qc_p, prefix)
                ModelBuildService.compile(qc_p, str(comp_d), studiomdl_exe, tf_dir)
                _sub = type('SubCtx', (), {'compile_dir': comp_d, 'vpkroot_dir': ctx.vpkroot_dir})()
                ModelService.copy_compiled_models_to_vpkroot(_sub, qc_p)

                # Текстуры стиля -> materials/<папка обхода>/<cdmat0>/
                patched_cd = ModelBuildService.apply_cdmaterials_prefix(
                    cdmat0, prefix)
                materials_rel = "materials/" + patched_cd.replace('\\', '/').strip().rstrip('/')
                vtf_dir = ctx.vpkroot_dir
                for part in materials_rel.split('/'):
                    vtf_dir = vtf_dir / part
                shared = {p.stem.lower() for p in vtf_dir.glob('*.vmt')}
                slots = MaterialSlots(vtf_dir, base_vmt_path, patched_cd, cds,
                                      textures_vpk, tf2_misc_vpk)
                relief: Dict[str, tuple] = {}
                count = write_style_textures(
                    qc_p, entry, img, tex_name, vtf_dir,
                    _style_look(slots, game_name, st_root / "orig_vmt"), patched_cd,
                    size, format_type, flags, vtf_options,
                    written_textures=written, ctx=ctx, label=wk, relief=relief,
                )
                kept = VpkModelPipeline.keep_untouched_materials(
                    qc_p, cds, vtf_dir, textures_vpk, tf2_misc_vpk,
                    str(st_root / "orig_vmt"))
                for name in names:
                    if replace_smd and keep_mat and not slots.vmt(name).exists():
                        ctx.warn(f"У материала {name} нет картинки: в игре он будет фиолетовым")
                _apply_vmt_edits(qc_p, slots, kept, st_root / "orig_vmt")
                for name in names:
                    if strip_paints and slots.vmt(name).exists():
                        VMTService.remove_paint_proxies(str(slots.vmt(name)))
                # Модели классов одного стиля делят материал: второй раз
                # рельеф лёг бы на VMT, где маска блеска уже снята
                Relief({name: (image, None) for name, (image, _) in relief.items()
                        if not slots.vtf(f"{name}_normal").exists()},
                       '', slots, lambda name, made=relief: made[name][1],
                       not entry.get('replace_smd'), str.lower, lambda name: None).apply()
                style_maps.apply_style_maps(
                    entry, tex_name, img, vtf_dir, patched_cd, size, read_texture,
                    st_root, shared, mapped, ctx.warn)
                logger.info(f"[HAT STYLE] стиль {wk}: своих текстур {count}, "
                            f"игровых материалов {kept}")
            except Exception as exc:
                failed.append(wk)
                logger.warning(
                    f"[HAT STYLE] {wk}: ошибка сборки стиля - пропуск: {exc}",
                    exc_info=True,
                )
    if failed:
        ctx.warn(f"Эти модели стилей останутся игровыми: {', '.join(failed)}. "
                 "Они не собрались, причина в журнале")


def write_style_textures(
    qc_path: str,
    entry: dict,
    main_img: Optional[str],
    main_tex: str,
    vtf_dir: Path,
    look: Callable[[str], Path],
    patched_cd: str,
    size: Tuple[int, int],
    format_type: str,
    flags: List[str],
    vtf_options: dict,
    written_textures: Optional[dict] = None,
    ctx=None,
    label: str = "",
    relief: Optional[Dict[str, tuple]] = None,
) -> int:
    """
    Пишет ВСЕ текстуры одного стиля: каждый его материал и командный вариант

    С одной главной текстурой пер-материальные и BLU-правки молча терялись
    бы, и только в игре оказывалось бы, что у стиля заменена часть. Это не
    редкость:
    из 1401 модели стилей в стоке у 605 несколько материалов, у 575 есть
    команда

    Правки пользователя хранятся по имени RED-материала, поэтому синяя
    картинка пишется под именем ЕГО командной пары из $texturegroup. `look` -
    с какого VMT писать материал. В `relief` складывает материалы, которым
    нужен рельеф: {имя: (картинка, настройки)}

    Returns:
        Сколько текстур записано
    """
    from src.shared.constants import Team

    textures = entry.get('textures') or {}
    red_edits = {str(k).lower(): v
                 for k, v in (textures.get(Team.RED) or {}).items()}
    blu_edits = {str(k).lower(): v
                 for k, v in (textures.get(Team.BLU) or {}).items()}
    like_red = {str(m).lower() for m in entry.get('blu_like_red') or ()}
    # Карточка одноматериальной модели живёт под служебным ключом
    from src.domain.preview.texture_state import SINGLE_TEX_KEY, blue_image
    if SINGLE_TEX_KEY in like_red and main_tex:
        like_red.add(main_tex.lower())
    if main_tex and blu_edits.get(SINGLE_TEX_KEY):
        blu_edits.setdefault(main_tex.lower(), blu_edits[SINGLE_TEX_KEY])

    model = qc_skin_parser.load_model(os.path.dirname(qc_path))
    mats = list(model.skin0) if model else []
    team_map = model.team_map if model else {}
    if main_tex and not any(m.lower() == main_tex.lower() for m in mats):
        mats.insert(0, main_tex)

    seen = written_textures if written_textures is not None else {}

    # Свои настройки карточек стиля (шестерёнка) - из его снимка, синий
    # материал собирается настройками своей красной карточки
    from src.data.texture_overrides import own_settings, vtf_settings
    overrides = entry.get('texture_overrides') or {}

    def _render(name: str, img: Optional[str], card: Optional[str] = None) -> bool:
        if not (img and os.path.isfile(img)):
            return False
        # Стили с одной моделью делят и материал: разными их текстуры не
        # сделать. Говорим об этом
        key = texture_slot_key(patched_cd, name)
        prev = seen.setdefault(key, img)
        if os.path.abspath(prev or '.') != os.path.abspath(img):
            if ctx:
                ctx.warn(
                    f"Стили шапки делят материал '{name}': в игре они не могут "
                    f"выглядеть по-разному, в мод попадёт одна текстура."
                )
            return False    # открытый стиль главнее остальных
        settings = vtf_settings(size, format_type, flags, vtf_options,
                                own_settings(overrides, card or name, main_tex or ''))
        done = panel_extras.render_extra_texture(
            name, img, vtf_dir, look(name), patched_cd, *settings)
        if done and relief is not None and settings[3].get('normal'):
            relief[name.lower()] = (img, settings)
        return bool(done)

    written = 0
    for mat in mats:
        low = mat.lower()
        # Общая картинка стиля достаётся главному материалу - тому, что
        # показан на главной карточке превью
        img = red_edits.get(low)
        if not img and low == (main_tex or '').lower():
            img = main_img
        if _render(mat, img):
            written += 1

        blu_mat = team_map.get(mat)
        if blu_mat and not qc_skin_parser.is_shared_column(mat, blu_mat):
            # «Как красная» - синяя той же картинкой, что красная
            blu_img = blue_image(blu_edits.get(low), img, low in like_red)
            if _render(blu_mat, blu_img, mat):
                written += 1

    # Свои картинки строк скина (клоунская строка «ДетКепи»)
    rows = model.layout.all_rows if model else []
    head = [m.lower() for m in rows[0]] if rows else []
    for row, images in (entry.get('skin_rows') or {}).items():
        if not int(row) < len(rows):
            continue
        for card, img in (images or {}).items():
            base = (main_tex or '') if card == SINGLE_TEX_KEY else str(card)
            col = head.index(base.lower()) if base.lower() in head else -1
            if 0 <= col < len(rows[int(row)]) and rows[int(row)][col].lower() != base.lower():
                written += _render(rows[int(row)][col], img, card)
    return written
