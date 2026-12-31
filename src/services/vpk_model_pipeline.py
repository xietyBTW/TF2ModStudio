"""
Модельный конвейер VPK-сборки (вынесено из VPKService)

Поиск/подбор .mdl, разрешение SMD замены модели, получение декомпилированного
QC, применение замены модели, сборка доп. классовых/стилевых моделей шапок,
копирование прекомпилированных моделей и запуск компиляции. Извлечено
extract-class из ``VPKService``; методы статические, внутренние вызовы
переиспользуют этот класс, вторичная текстура идёт в ``texture_build.panel_extras``,
копирование скомпилированных моделей - напрямую в ``ModelService``
"""

import os
import tempfile
import threading
import contextvars
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from src.services.debug_service import DebugService
from src.services import model_decompile_service as mds
from src.services import class_place, qc_skin_parser
from src.services.model_build_service import ModelBuildService
from src.services.model_service import ModelService
from src.services import smd_service
from src.services.smd_service import SMDService
from src.services.tf2_vpk_extract_service import TF2VPKExtractService
from src.services.vmt_service import VMTService
from src.services.texture_build import game_source
from src.data.weapons import WEAPON_MDL_PATHS
from src.data.item_kinds import kind_of
from src.data.translations import tr
from src.shared.game_paths import game_path
from src.shared.file_utils import ensure_directory_exists, copy_file_safe
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def materials_of(qc_path: str) -> List[str]:
    """Материалы модели. Именно этот QC: рядом бывают другие (стили шапки, гирлянда)"""
    return sorted({m for row in qc_skin_parser.parse_skin_layout(qc_path).all_rows for m in row},
                  key=str.lower)


def own_skin_table(qc_path: str, ref_smd: str) -> List[str]:
    """Таблица скинов модели «со своими материалами» - по материалам меша.
    Игровая вернула бы синим игровую картинку. Returns: материалы меша"""
    names = SMDService.ordered_unique_materials(ref_smd)
    ModelBuildService.replace_texturegroup_in_qc(
        qc_path, ModelBuildService.generate_renamed_texturegroup([names], {}))
    return names


def same_materials(qc_path: str, main_qc: str) -> None:
    """Модели класса - таблица скинов и папки текстур основной модели: своя
    сетка со своими материалами у них одна на всех"""
    rows = qc_skin_parser.parse_texturegroup_rows(main_qc)
    if rows:
        ModelBuildService.replace_texturegroup_in_qc(
            qc_path, ModelBuildService.generate_renamed_texturegroup(rows, {}))
    mine, main = (Path(p).read_text(encoding='utf-8').splitlines() for p in (qc_path, main_qc))

    def folder(line: str) -> bool:
        return line.lstrip().lower().startswith('$cdmaterials')
    lines = [line for line in mine if not folder(line)] + list(filter(folder, main))
    Path(qc_path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


class VpkModelPipeline:
    """Модельный конвейер VPK-сборки (см. модуль)"""

    @staticmethod
    def _build_mdl_search_paths(
        mode: str,
        weapon_key: str,
        hat_mdl_path: Optional[str],
        t: dict,
        tf2_root: Optional[str] = None,
    ) -> Tuple[List[str], Optional[str]]:
        """
        Строит список путей-кандидатов к MDL внутри игрового VPK

        TF2 хранит модели в разных местах (workshop / workshop_partner /
        weapons/c_models / c_items / player/items), поэтому пробуем все
        вероятные варианты по порядку

        Returns:
            (paths_to_try, error). error != None - фатальная ошибка режима
            (нет mdl_path для персонажа или оружие не найдено в конфиге);
            вызывающий код должен очистить ctx и вернуть ошибку
        """
        from src.domain.preview.model_key import model_key_for
        from src.services.model_locator import mdl_candidates

        kind = kind_of(mode)
        # Шапка: путь из items_game.txt, возможно с %s-плейсхолдером
        if kind.is_hat and hat_mdl_path:
            return mdl_candidates(mode, hat_mdl_path), None
        # Тело персонажа / маски шпиона: путь MDL знает режим
        if kind.model_by_path and not kind.is_hat:
            mdl = model_key_for(mode)
            if not mdl:
                return [], f"No mdl_path defined for character mode: {mode}"
            return [mdl], None
        # Оружие и руки: ключ должен быть в таблице, дальше - раскладки папок
        if weapon_key not in WEAPON_MDL_PATHS:
            return [], t['error_weapon_not_found'].format(weapon_key=weapon_key)
        return mdl_candidates(mode, weapon_key, tf2_root), None
    
    @staticmethod
    def _find_existing_mdl(
        paths_to_try: List[str],
        tf2_misc_vpk: str,
        weapon_key: str,
        t: dict,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Ищет первый существующий MDL среди путей-кандидатов внутри VPK

        Только проверяет наличие (check_mdl_exists), не распаковывая файлы -
        так быстрее, чем тащить всю папку

        Returns:
            (found_path, error). Ровно одно из значений не None
        """
        from src.services.model_locator import first_existing, not_found_error

        found, last_error = first_existing(tf2_misc_vpk, paths_to_try)
        if found:
            return found, None
        logger.error(f"Модель не найдена для {weapon_key}. Проверенные пути: {len(paths_to_try)}")
        return None, not_found_error(t, paths_to_try, tf2_misc_vpk, last_error)

    @staticmethod
    def _resolve_replace_model_smd(
        replace_model_enabled: bool,
        model_ready_path: Optional[str],
        replace_model_path: Optional[str],
        model_file_callback,
    ) -> Optional[str]:
        """
        Определяет путь к пользовательскому SMD для режима «замена модели»

        Источники по приоритету: прямой путь (тесты) -> callback (UI-поток).
        Возвращает None, если режим выключен, задан model_ready_path или
        пользователь отменил выбор

        Своего диалога здесь нет намеренно: показывать окна - дело слоя UI,
        а сборка идёт в фоновом потоке. Кому нужен выбор файла - передаёт
        model_file_callback, который UI исполняет в своём потоке
        """
        if not replace_model_enabled or model_ready_path:
            return None

        if replace_model_path and os.path.exists(replace_model_path):
            logger.info(f"Используется предустановленный файл для замены модели: {replace_model_path}")
            return replace_model_path

        if model_file_callback:
            # Файл спрашиваем у страницы через callback
            file_path = model_file_callback()
            if file_path and os.path.exists(file_path):
                logger.info(f"Выбран файл для замены модели через callback: {file_path}")
                return file_path
            logger.info("Выбор SMD файла отменен, продолжаем без замены модели")
            return None

        logger.warning("Режим замены модели включен, но путь к модели не указан и нет способа запросить файл")
        return None


    @staticmethod
    def _find_decompiled_reference_smd(qc_path: str, weapon_key: str, decompile_dir) -> Optional[str]:
        """
        Находит основной reference-SMD декомпилированной модели

        Сначала через QC-директивы ($body/studio) - надёжнее, т.к. Crowbar
        может назвать SMD иначе, чем weapon_key (особенно для шапок).
        Иначе - запасной поиск по имени файла
        """
        smd = ModelBuildService.extract_main_body_smd(qc_path, weapon_key)
        if not smd:
            smd = smd_service.find_reference_smd(str(decompile_dir), weapon_key)
        return smd

    @staticmethod
    def _obtain_decompiled_qc(
        ctx,
        found_mdl_path: str,
        weapon_key: str,
        tf2_misc_vpk: str,
        debug_mode: bool,
        language: str,
        t: dict,
        emit_sub,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        QC декомпилированной модели в ctx.decompile_dir: из кэша или после
        Crowbar (общий путь с превью, см. model_decompile_service)

        Returns:
            (qc_path, error). error != None -> фатальная ошибка, вызывающий
            код чистит ctx и возвращает ошибку
        """
        stage_text = {
            mds.Stage.EXTRACTING: tr(language, 'build_extracting'),
            mds.Stage.DECOMPILING: tr(language, 'build_decompiling'),
        }
        qc_path = mds.decompile_into(
            weapon_key, tf2_misc_vpk, [found_mdl_path], str(ctx.decompile_dir),
            on_progress=lambda stage: emit_sub(-1, stage_text[stage]),
        )
        if not qc_path:
            return None, t['error_mdl_not_extracted'].format(path=found_mdl_path)
        if debug_mode:
            DebugService.save_decompiled_stage(ctx, ctx.decompile_dir)
        return qc_path, None

    @staticmethod
    def _apply_model_replacement(
        ctx,
        qc_path: str,
        weapon_key: str,
        replace_model_smd_path: Optional[str],
        extra_model_callback,
        language: str,
        emit_sub,
        keep_user_materials: bool = False,
        part_models: Optional[dict] = None,
        own_home_smd: str = '',
    ) -> None:
        """
        Применяет пользовательскую замену модели поверх декомпилированных SMD

        1. Главный reference-SMD: nodes/skeleton/материалы - из оригинала,
           данные треугольников - из пользовательского файла.
        2. Доп. части (shell, scope и т.п.): своя модель из сеанса
           (part_models - снаряд в оружии, он и без своей модели оружия),
           иначе вопрос через extra_model_callback; замена по тому же принципу

        Ошибки замены не прерывают сборку - логируются, сборка продолжается
        с оригинальной моделью
        """
        own_parts = {str(k).lower(): v for k, v in (part_models or {}).items()}
        if not (replace_model_smd_path and os.path.exists(replace_model_smd_path)):
            # Своя модель основного состояния (целый Далокош) без своей модели
            # всего оружия: та же сшивка, что у остальных состояний
            VpkModelPipeline._replace_own_main_state(
                ctx, qc_path, weapon_key, own_parts, language, emit_sub)
        if replace_model_smd_path and os.path.exists(replace_model_smd_path):
            try:
                # Ищем основной reference-SMD через QC-директивы ($body/studio).
                # Это надёжнее поиска по имени файла, т.к. Crowbar может назвать SMD
                # иначе чем weapon_key (особенно для шапок)
                _smd_files_in_decompile = [f for f in os.listdir(ctx.decompile_dir) if f.endswith('.smd')] if ctx.decompile_dir.exists() else []
                logger.info(f"[REPLACE] weapon_key={weapon_key!r}  decompile SMDs={_smd_files_in_decompile}")

                original_smd_path = VpkModelPipeline._find_decompiled_reference_smd(
                    qc_path, weapon_key, ctx.decompile_dir
                )

                if original_smd_path:
                    logger.info(f"Заменяем модель: {replace_model_smd_path} -> {original_smd_path}")
                    emit_sub(-1, tr(language, 'build_sub_replacing_model'))
                    # Заменяем секции: nodes и skeleton из оригинального (иначе модель не скомпилируется),
                    # названия материалов из оригинального (иначе текстуры не загрузятся),
                    # данные треугольников из пользовательского (это то, что юзер хочет заменить)
                    SMDService.replace_model_sections(
                        class_place.placed(replace_model_smd_path, own_home_smd,
                                           original_smd_path, str(ctx.temp_dir / 'own_main')),
                        original_smd_path,
                        original_smd_path,  # Перезаписываем оригинальный файл под тем же именем
                        progress_cb=lambda pct: emit_sub(pct, tr(language, 'build_sub_replacing_model')),
                        keep_user_materials=keep_user_materials, qc_path=qc_path,
                    )
                    if keep_user_materials:
                        # Свои кости модели - в QC, иначе studiomdl свернёт их
                        # в родителя (кость без анимации ему не нужна)
                        ModelBuildService.define_missing_bones(qc_path, original_smd_path)
                    logger.info(
                        f"Модель успешно заменена: {original_smd_path} "
                        f"(keep_user_materials={keep_user_materials})"
                    )
                else:
                    ctx.warn(
                        "Замена модели не выполнена: не найден reference SMD "
                        f"для {weapon_key}. В мод попадёт оригинальная геометрия."
                    )
                    if ctx.decompile_dir.exists():
                        smd_files = [f for f in os.listdir(ctx.decompile_dir) if f.endswith('.smd')]
                        logger.debug(f"Доступные SMD файлы в директории: {smd_files}")
            except Exception as e:
                logger.error(f"Ошибка при замене модели: {e}", exc_info=True)
                ctx.warn(
                    "Замена модели завершилась ошибкой - в мод попадёт "
                    f"оригинальная модель. ({e})"
                )
                # Не прерываем сборку, просто продолжаем с оригинальной моделью (лучше так, чем упасть)
                    
        # Замена дополнительных частей модели (shell, scope и т.д.)
        # Проверяем, есть ли в QC файле дополнительные bodygroup SMD
        extra_body_smds = ModelBuildService.extract_extra_body_smds(qc_path, weapon_key)
        if extra_body_smds:
            extra_smd_names = [os.path.basename(s) for s in extra_body_smds]
            logger.info(f"Найдены дополнительные части модели: {extra_smd_names}")
                        
            if extra_model_callback or own_parts:
                for extra_smd_path in extra_body_smds:
                    extra_smd_name = os.path.basename(extra_smd_path)
                    extra_smd_base = os.path.splitext(extra_smd_name)[0]
                                
                    try:
                        # Своя деталь из сеанса, иначе спрашиваем через callback
                        user_extra_smd = own_parts.get(extra_smd_base.lower())
                        if not user_extra_smd and extra_model_callback:
                            user_extra_smd = extra_model_callback(extra_smd_base, weapon_key)
                                    
                        if user_extra_smd and os.path.exists(user_extra_smd):
                            logger.info(f"Заменяем доп. часть модели: {user_extra_smd} -> {extra_smd_path}")
                            emit_sub(-1, tr(language, 'build_sub_replacing_part', name=extra_smd_base))
                            SMDService.replace_model_sections(
                                user_extra_smd,
                                extra_smd_path,
                                extra_smd_path,  # Перезаписываем оригинал
                                progress_cb=lambda pct: emit_sub(pct, tr(language, 'build_sub_replacing_part', name=extra_smd_base)),
                            )
                            logger.info(f"Доп. часть модели успешно заменена: {extra_smd_name}")
                        else:
                            logger.info(f"Пользователь пропустил замену доп. части: {extra_smd_name}")
                    except Exception as e:
                        logger.error(f"Ошибка при замене доп. части модели {extra_smd_name}: {e}", exc_info=True)
                        ctx.warn(f"Своя модель части {extra_smd_base} не встала - "
                                 f"в мод попадёт игровая. ({e})")
            else:
                logger.debug("Нет callback для замены доп. частей модели, пропускаем")

    @staticmethod
    def _replace_own_main_state(ctx, qc_path: str, weapon_key: str, own_parts: dict,
                                language: str, emit_sub) -> None:
        """Основной SMD - своей моделью из part_models, если она там есть"""
        main = VpkModelPipeline._find_decompiled_reference_smd(
            qc_path, weapon_key, ctx.decompile_dir)
        base = os.path.splitext(os.path.basename(main or ''))[0].lower()
        user = own_parts.get(base) if base else None
        if not (user and os.path.exists(user)):
            return
        name = os.path.basename(main)
        try:
            emit_sub(-1, tr(language, 'build_sub_replacing_part', name=base))
            SMDService.replace_model_sections(user, main, main)
            logger.info(f"Своя модель основного состояния: {user} -> {name}")
        except Exception as e:
            logger.error(f"Ошибка при замене основного состояния {name}: {e}", exc_info=True)
            ctx.warn(f"Своя модель состояния {base} не встала - в мод попадёт игровая. ({e})")

    @staticmethod
    def _build_extra_class_hat_models(
        ctx,
        hat_mdl_path: str,
        built_mdl_path: Optional[str],
        replace_model_smd_path: Optional[str],
        keep_user_materials: bool,
        tf2_misc_vpk: str,
        studiomdl_exe: str,
        tf_dir: str,
        language: str,
        emit_sub,
        target_mdl_paths: Optional[list] = None,
        bypass_prefix: str = "console",
        part_specs: Optional[list] = None,
        part_source_qc: str = "",
        part_names: Iterable[str] = (),
        style_cells: Optional[dict] = None,
        textures_vpk: Optional[str] = None,
        strip_paints: bool = False,
        own_home_smd: str = '',
    ) -> None:
        """
        Собирает модель для остальных классов мультиклассовой шапки при замене модели

        Основная сборка компилирует модель только одного класса. У мультиклассовых
        шапок каждый класс - отдельная MDL со СВОИМ скелетом (bonemerge), поэтому
        просто скопировать модель одного класса на путь другого нельзя (съедет). Для
        каждого ОСТАЛЬНОГО класса декомпилируем его MDL, вставляем геометрию
        пользователя (скелет берём класса), компилируем и кладём в VPK по его
        $modelname

        Источник списка путей:
          • target_mdl_paths - явные MDL-пути остальных классов (model_player_per_class
            с произвольными путями, основной режим - выбор классов в UI);
          • иначе - legacy %s-шаблон в hat_mdl_path, раскрытый по всем классам

        Ошибки одного класса не валят сборку - этот класс просто останется с
        оригинальной игровой моделью

        Свои материалы частей (part_specs) выбирали на модели основного класса
        (part_source_qc, уже с ними): на модель класса они переносятся по
        участкам текстуры (part_materials.specs_for_other_model). VMT частей
        общие и уже записаны, поэтому имя, которого у основной модели нет
        (part_names), значит другую раскладку скинов - о нём предупреждаем
        """
        # Модель класса пересобирается ВСЕГДА, даже когда пользователь менял
        # только текстуру: путь к материалам в модели переписывается на папку
        # обхода sv_pure, и класс, чью модель не тронули, продолжает грузить
        # ОРИГИНАЛЬНУЮ текстуру игры. Поэтому заходим сюда и без замены
        # геометрии, иначе мод «работает только на одном классе»
        has_geometry = bool(replace_model_smd_path
                            and os.path.exists(replace_model_smd_path))
        use_explicit = bool(target_mdl_paths)
        if not use_explicit and (not hat_mdl_path or "%s" not in hat_mdl_path):
            return

        from src.data.tf2_classes import class_of_model as _cls_of
        from src.services.tf2_paths import build_hat_mdl_candidates

        to_build: list = []
        failed: list = []
        seen = set()
        if use_explicit:
            # Явные пути остальных классов (основной класс уже собран primary-сборкой).
            # Пути из model_player_per_class авторитетны - берём как есть, без
            # суффиксной экспансии (она могла бы подставить модель другого класса)
            for cand in target_mdl_paths:
                norm = game_path(cand)
                if not norm or norm in seen:
                    continue
                try:
                    if TF2VPKExtractService.check_mdl_exists(tf2_misc_vpk, norm):
                        to_build.append(norm)
                        seen.add(norm)
                    else:
                        logger.warning(f"[HAT MULTI] MDL класса не найден в игре, пропуск: {norm}")
                        failed.append(_cls_of(norm) or Path(norm).stem)
                except Exception as exc:
                    logger.warning(f"[HAT MULTI] {norm}: {exc}", exc_info=True)
                    failed.append(_cls_of(norm) or Path(norm).stem)
        else:
            # Legacy %s: один существующий MDL на класс (исключая уже собранный)
            built_cls = _cls_of(built_mdl_path or '')
            seen_cls = {built_cls} if built_cls else set()
            for cand in build_hat_mdl_candidates(hat_mdl_path):
                cls = _cls_of(cand)
                if not cls or cls in seen_cls:
                    continue
                try:
                    if TF2VPKExtractService.check_mdl_exists(tf2_misc_vpk, cand):
                        to_build.append(cand)
                        seen_cls.add(cls)
                except Exception:
                    continue

        logger.info(
            f"[HAT MULTI] доп. классы для замены модели: "
            f"{[(_cls_of(p) or Path(p).stem) for p in to_build]}"
        )

        def one(mdl_rel: str) -> Optional[Tuple[str, List[str]]]:
            if ctx.cancelled():
                return None
            label = _cls_of(mdl_rel) or Path(mdl_rel).stem
            try:
                return VpkModelPipeline._class_hat_model(
                    ctx, mdl_rel, label,
                    replace_model_smd_path if has_geometry else None,
                    keep_user_materials, tf2_misc_vpk, studiomdl_exe, tf_dir,
                    bypass_prefix, part_specs, part_source_qc, part_names, style_cells,
                    own_home_smd)
            except Exception as exc:
                logger.warning(
                    f"[HAT MULTI] класс {label}: ошибка сборки модели - класс останется "
                    f"с оригинальной моделью: {exc}", exc_info=True
                )
                return None

        other: list = []
        # Предупреждения (build_notes) живут в контексте потока сборки
        context = contextvars.copy_context()
        # Время классов уходит в studiomdl, а он однопоточный. Больше четырёх
        # сразу не быстрее
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="hatcls") as pool:
            for mdl_rel, built in zip(to_build, pool.map(
                    lambda mdl: context.copy().run(one, mdl), to_build)):
                label = _cls_of(mdl_rel) or Path(mdl_rel).stem
                emit_sub(-1, tr(language, 'build_sub_class_model', name=label))
                if not built:
                    failed.append(label)
                elif VpkModelPipeline._class_own_materials(
                        ctx, *built, bypass_prefix, textures_vpk, tf2_misc_vpk, strip_paints):
                    other.append(label)
        if ctx.cancelled():
            return
        if other:
            ctx.warn(f"На этих классах у шапки свой материал, и он останется игровым: {', '.join(other)}. "
                     "Для них соберите отдельный мод: оставьте в окне сборки только этот класс")
        if failed:
            ctx.warn(f"На этих классах шапка останется игровой: {', '.join(failed)}. "
                     "Их модели не собрались, причина в журнале")

    @staticmethod
    def _class_hat_model(
        ctx, mdl_rel: str, label: str, replace_smd: Optional[str],
        keep_user_materials: bool, tf2_misc_vpk: str, studiomdl_exe: str, tf_dir: str,
        bypass_prefix: str, part_specs: Optional[list], part_source_qc: str,
        part_names: Iterable[str], style_cells: Optional[dict], own_home_smd: str = '',
    ) -> Tuple[str, List[str]]:
        """Модель одного класса шапки: распаковать, поправить, собрать, положить
        в мод. Возвращает её QC и игровые папки материалов. Классы собираются одновременно, у каждого своя папка: имя файла
        у них бывает одно на всех (items/<класс>/summer_shades.mdl)"""
        from src.services.material_plan import apply_style_cells

        wk = Path(mdl_rel).stem
        cls_root = Path(tempfile.mkdtemp(prefix="hatcls_", dir=ctx.temp_dir))
        decomp_d = cls_root / "decompile"
        comp_d = cls_root / "compile"
        ensure_directory_exists(comp_d)

        qc_p = mds.decompile_into(wk, tf2_misc_vpk, [mdl_rel], str(decomp_d))
        if not qc_p or not os.path.exists(qc_p):
            raise FileNotFoundError("QC file not found")
        cds = ModelBuildService.extract_all_cdmaterials_paths_from_qc(qc_p)

        # Вставляем геометрию пользователя в reference SMD ЭТОГО класса
        # (скелет/кости - класса, иначе bonemerge съедет). Без своей
        # геометрии просто перекомпилируем модель класса как есть -
        # ради пути к материалам
        ref_smd = None
        if replace_smd:
            ref_smd = VpkModelPipeline._find_decompiled_reference_smd(qc_p, wk, decomp_d)
            if not ref_smd:
                raise FileNotFoundError("reference SMD not found")
            SMDService.replace_model_sections(
                class_place.placed(replace_smd, own_home_smd, ref_smd, str(cls_root)),
                ref_smd, ref_smd,
                keep_user_materials=keep_user_materials, qc_path=qc_p,
            )
            if keep_user_materials:
                ModelBuildService.define_missing_bones(qc_p, ref_smd)
                own_skin_table(qc_p, ref_smd)

        # Строки стилей - как у основной модели: стиль шапки один на все классы
        apply_style_cells(qc_p, style_cells, part_source_qc)
        if part_specs and part_source_qc:
            try:
                VpkModelPipeline._class_part_materials(
                    ctx, part_specs, part_source_qc, qc_p, part_names, label,
                    own_mesh=ref_smd)
            except Exception as exc:   # noqa: BLE001 - модель класса важнее частей
                logger.warning(f"[HAT MULTI] {label}: части не перенесены: {exc}",
                               exc_info=True)
                ctx.warn(f"Свои материалы частей не перенесены на модель класса {label}")

        # Патчим cdmaterials в ту же папку обхода, что и основная модель -
        # чтобы модель класса нашла нашу текстуру по тому же пути
        ModelBuildService.patch_qc_file(qc_p, bypass_prefix)
        if ref_smd and keep_user_materials:
            same_materials(qc_p, part_source_qc)
            cds = []        # файлы материалов уже положила основная модель
        ModelBuildService.compile(qc_p, str(comp_d), studiomdl_exe, tf_dir)

        # Копируем скомпилированные файлы в VPK по $modelname этого класса
        _sub = type('SubCtx', (), {'compile_dir': comp_d, 'vpkroot_dir': ctx.vpkroot_dir})()
        ModelService.copy_compiled_models_to_vpkroot(_sub, qc_p)
        logger.info(f"[HAT MULTI] модель класса {label} собрана и добавлена в мод")
        return qc_p, cds

    @staticmethod
    def _class_own_materials(ctx, qc_path: str, cds: List[str], bypass_prefix: str,
                             textures_vpk: Optional[str], misc_vpk: str, strip_paints: bool) -> bool:
        """Материалы, которых у основной модели нет (кроссовки подрывника и
        скаута лежат в разных папках), - игровым VMT, иначе они фиолетовые.
        True, если таков главный материал"""
        if not cds:
            return False
        patched = ModelBuildService.apply_cdmaterials_prefix(cds[0], bypass_prefix)
        vtf_dir = ctx.vpkroot_dir / "materials" / patched.replace("\\", "/").strip("/")
        kept = VpkModelPipeline.keep_untouched_materials(
            qc_path, cds, vtf_dir, textures_vpk, misc_vpk,
            str(Path(qc_path).parent / "orig_vmt"))
        if strip_paints:
            for name in kept:
                VMTService.remove_paint_proxies(str(vtf_dir / f"{name}.vmt"))
        return ModelBuildService.extract_texturegroup_filename(qc_path) in kept

    @staticmethod
    def _class_part_materials(ctx, part_specs, source_qc, qc_p, known, label,
                              own_mesh: Optional[str] = None) -> None:
        """Свои материалы частей - на модель класса мультиклассовой шапки

        own_mesh - reference-SMD класса со своей моделью человека: она легла
        в каждый класс та же и тем же порядком, и номера частей переносятся
        как есть (сверку `total` делает apply_to_model). Без своей модели
        сетки классов разные - переносим по UV (specs_for_other_model)
        """
        from src.services import part_materials as _pm

        if own_mesh:
            specs, missed = [{**s, 'sources': [os.path.basename(own_mesh)]}
                             for s in part_specs], []
        else:
            specs, missed = _pm.specs_for_other_model(
                part_specs, os.path.dirname(source_qc), qc_p)
        variants = _pm.apply_to_model(qc_p, specs, missed.append) if specs else {}
        stray = sorted(set(variants) - {n.lower() for n in known})
        if stray:
            logger.warning(f"[HAT MULTI] {label}: у частей имена без VMT: {stray}")
        if missed or stray:
            ctx.warn(f"Свои материалы частей не перенесены на модель класса {label}")

    @staticmethod
    def keep_untouched_materials(
        qc_path: str,
        cdmaterials: List[str],
        vtf_dir: Path,
        textures_vpk: Optional[str],
        misc_vpk: str,
        extract_dir: str,
    ) -> List[str]:
        """
        Материалы $texturegroup без правки - родным VMT по новому пути модели

        Модель собрана заново с $cdmaterials в папке обхода и ищет там все
        свои материалы, а не только правленые. Без копии родного VMT
        нетронутая часть стиля в игре фиолетово-чёрная (у Wanderer's Wool -
        вторая часть «Merry..? - Bloodless», у Критоколы - её стиль: материала
        нет в базовой строке, и сборка оружия о нём не спрашивает). Текстура
        в родном VMT указана игровым путём, поэтому VTF не копируем

        Returns:
            Имена записанных материалов
        """
        kept: List[str] = []
        for name in materials_of(qc_path):
            target = vtf_dir / f"{name}.vmt"
            if target.exists():
                continue
            for cd in qc_skin_parser.resolve_cdmaterials(cdmaterials):
                src = game_source.extract_original_vmt(
                    cd, name, textures_vpk, misc_vpk, extract_dir)
                if src and os.path.exists(src):
                    ensure_directory_exists(vtf_dir)
                    copy_file_safe(src, str(target))
                    kept.append(name)
                    break
            else:
                logger.warning(f"нет родного VMT материала {name}")
        return kept

    @staticmethod
    def _copy_precompiled_model(
        model_ready_path: str,
        qc_path: str,
        weapon_key: str,
        ctx,
        language: str,
        emit_sub,
    ) -> None:
        """
        Копирует pre-compiled модель (.mdl/.vvd/.vtx/.phy) в compile_dir,
        переименовывая под $modelname из QC (а не под имя пользовательского
        файла) - иначе все файлы мода получат чужое имя. studiomdl не нужен
        """
        emit_sub(-1, tr(language, 'build_sub_copying_ready'))
        try:
            ready_dir   = os.path.dirname(model_ready_path)
            ready_stem  = os.path.splitext(os.path.basename(model_ready_path))[0]
            model_exts  = ('.mdl', '.vvd', '.vtx', '.phy', '.dx80.vtx', '.dx90.vtx', '.sw.vtx')
            # Целевое имя: $modelname из QC (совпадает с weapon_key).
            # Запрещено падать обратно на ready_stem (имя пользовательского файла) -
            # это приводит к тому, что все файлы мода переименовываются в имя
            # загруженной модели вместо оригинального имени шапки/оружия
            qc_modelname = ModelBuildService.extract_modelname_path(qc_path)
            if qc_modelname:
                target_stem = os.path.splitext(os.path.basename(qc_modelname))[0]
            else:
                # Fallback на weapon_key (оригинальное имя из игры), а не на ready_stem
                target_stem = weapon_key
                logger.warning(
                    f"[MODEL READY] $modelname не найден в QC, используем weapon_key={weapon_key!r} "
                    f"вместо ready_stem={ready_stem!r}"
                )
            logger.info(
                f"[MODEL READY] ready_stem={ready_stem!r} → target_stem={target_stem!r}"
            )
            ensure_directory_exists(ctx.compile_dir)
            copied = 0
            for fname in os.listdir(ready_dir):
                base, ext = os.path.splitext(fname)
                # Простые расширения (os.path.splitext возвращает с точкой: '.mdl')
                if base == ready_stem and ext.lower() in ('.mdl', '.vvd', '.phy'):
                    dst_name = target_stem + ext
                    copy_file_safe(
                        os.path.join(ready_dir, fname),
                        str(ctx.compile_dir / dst_name)
                    )
                    copied += 1
                elif fname.startswith(ready_stem + '.') and any(fname.endswith(e) for e in model_exts):
                    # Составные расширения: .dx90.vtx, .sw.vtx и т.п.
                    suffix  = fname[len(ready_stem):]
                    dst_name = target_stem + suffix
                    copy_file_safe(
                        os.path.join(ready_dir, fname),
                        str(ctx.compile_dir / dst_name)
                    )
                    copied += 1
            if copied == 0:
                logger.warning(
                    f"Не найдено ни одного файла модели рядом с {model_ready_path}. "
                    "Попробуем всё равно продолжить."
                )
            logger.info(f"Готовая модель: скопировано {copied} файлов в {ctx.compile_dir}")
        except Exception as _e:
            logger.error(f"Ошибка копирования готовой модели: {_e}", exc_info=True)

    @staticmethod
    def _start_model_compile(
        model_ready_path: Optional[str],
        qc_path: str,
        weapon_key: str,
        ctx,
        studiomdl_exe: str,
        tf_dir: str,
        debug_mode: bool,
        language: str,
        emit_sub,
    ) -> Tuple[threading.Thread, list]:
        """
        Запускает (в фоне) получение скомпилированной модели и возвращает
        (compile_thread, compile_exc). Вызывающий код делает join() и, если
        compile_exc[0] не None, поднимает исключение

        Сценарии:
          • model_ready = .smd -> заменяем reference SMD и компилируем studiomdl;
          • model_ready = .mdl -> копируем pre-compiled файлы (без studiomdl);
          • обычная сборка -> компилируем декомпилированный QC.
        Компиляция идёт в фоне параллельно генерации VTF/VMT в главном потоке
        """
        compile_exc: list = [None]

        def _do_compile() -> None:
            try:
                emit_sub(-1, tr(language, 'build_compiling'))
                ModelBuildService.compile(qc_path, ctx.compile_dir, studiomdl_exe, tf_dir)
                if debug_mode:
                    DebugService.save_compiled_stage(ctx, ctx.compile_dir)
            except Exception as _e:
                compile_exc[0] = _e

        if model_ready_path and os.path.exists(model_ready_path):
            if model_ready_path.lower().endswith('.smd'):
                # SMD: заменяем reference SMD оригинала и компилируем через studiomdl
                emit_sub(-1, tr(language, 'build_sub_replacing_smd'))
                try:
                    original_smd_path = VpkModelPipeline._find_decompiled_reference_smd(
                        qc_path, weapon_key, ctx.decompile_dir
                    )
                    if original_smd_path:
                        logger.info(f"[MODEL READY SMD] Копируем {model_ready_path} → {original_smd_path}")
                        copy_file_safe(model_ready_path, original_smd_path)
                    else:
                        logger.warning(
                            f"[MODEL READY SMD] Не найден reference SMD для {weapon_key}, "
                            f"копируем в decompile_dir как {weapon_key}_reference.smd"
                        )
                        copy_file_safe(model_ready_path, str(ctx.decompile_dir / f"{weapon_key}_reference.smd"))
                except Exception as _e:
                    logger.error(f"Ошибка замены SMD модели: {_e}", exc_info=True)
                thread = threading.Thread(target=_do_compile, daemon=True)
            else:
                # MDL: копируем готовые pre-compiled файлы, studiomdl не нужен
                VpkModelPipeline._copy_precompiled_model(
                    model_ready_path, qc_path, weapon_key, ctx, language, emit_sub
                )
                thread = threading.Thread(target=lambda: None, daemon=True)
        else:
            # Обычная сборка: компилируем декомпилированный QC
            thread = threading.Thread(target=_do_compile, daemon=True)

        thread.start()
        return thread, compile_exc
