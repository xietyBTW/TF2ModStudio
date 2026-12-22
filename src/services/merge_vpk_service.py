"""
Сервис для объединения нескольких VPK файлов в один
"""

import os
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from src.services import vmt_first, vpk_writer
from src.services.vpk_cache import open_vpk_cached
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

try:
    import vpk  # noqa: F401
    VPK_AVAILABLE = True
except ImportError:
    VPK_AVAILABLE = False


class _Cancelled(Exception):
    """Человек передумал"""


class _BadMod(Exception):
    """Мод не читается"""


class MergeVPKService:
    """Сервис для объединения VPK файлов"""

    @staticmethod
    def merge_vpk_files(
        vpk_files: List[Path],
        output_filename: str,
        export_folder: str = "export",
        language: str = "en",
        should_cancel: Optional[Callable[[], bool]] = None
    ) -> Tuple[bool, str]:
        """
        Объединяет несколько VPK файлов в один: содержимое переносится как
        есть, общий файл остаётся за модом, который выше в списке. Правится
        только порядок ключей в материалах модов, собранных до `vmt_first`

        Returns:
            Tuple[success, message]
        """
        from src.data.translations import TRANSLATIONS
        from src.services.packaging_service import PackagingService

        t = TRANSLATIONS.get(language, TRANSLATIONS['en'])
        if not VPK_AVAILABLE:
            return False, t['vpk_library_not_available']
        if not vpk_files:
            return False, t['no_vpk_files_selected']
        for vpk_file in vpk_files:
            if not vpk_file.exists():
                return False, t['vpk_file_not_found'].format(path=vpk_file)

        def check() -> None:
            if should_cancel and should_cancel():
                raise _Cancelled

        output = Path(export_folder) / output_filename
        # Свой черновик рядом с готовым: итоговый файл бывает и среди исходных
        draft = output.with_name(f"{output_filename}.{uuid.uuid4().hex[:8]}.part")
        try:
            os.makedirs(export_folder, exist_ok=True)
            check()
            chosen = MergeVPKService._chosen(vpk_files)
            if not chosen:
                return False, t['error_creating_merged_vpk']
            count = vpk_writer.write(
                draft, [(target, MergeVPKService._reader(source, path, check))
                        for target, (path, source) in chosen.items()])
            check()
            PackagingService.publish(draft, output, language)
        except _Cancelled:
            return False, t['merge_cancelled']
        except _BadMod as exc:
            return False, t['error_extracting_vpk'].format(file=exc)
        except vpk_writer.TooBig:
            return False, t['error_merged_too_big']
        except Exception as exc:                     # noqa: BLE001 - граница
            logger.error(f"Ошибка при объединении VPK: {exc}", exc_info=True)
            return False, t['error_merging_vpk'].format(error=str(exc))
        finally:
            draft.unlink(missing_ok=True)
        logger.info(f"Объединено модов: {len(vpk_files)}, файлов: {count}, {output}")
        return True, t['merge_vpk_success'].format(path=output)

    @staticmethod
    def _chosen(vpk_files: List[Path]) -> Dict[str, Tuple[str, Path]]:
        """{путь для нового архива: (путь в моде, мод)}. Первый в списке
        забирает файл (см. merge_plan.conflicts, там же это видно человеку).
        Регистр нижний, как пишет vpk.exe"""
        chosen: Dict[str, Tuple[str, Path]] = {}
        for source in vpk_files:
            for path in _opened(source):
                clean = path.replace("\\", "/")
                if ".." in clean.split("/") or ":" in clean or clean.startswith("/"):
                    logger.warning(f"{source.name}: недопустимый путь {path!r} пропущен")
                    continue
                chosen.setdefault(clean.lower(), (path, source))
        return chosen

    @staticmethod
    def _reader(source: Path, path: str, check: Callable[[], None]) -> Callable[[], bytes]:
        def read() -> bytes:
            check()
            try:
                with _opened(source)[path] as file:
                    data, size = file.read(), file.length
            except (OSError, KeyError, ValueError) as exc:
                raise _BadMod(source.name) from exc
            # Оборванный архив отдал бы половину файла, и мод собрался бы битым
            if len(data) != size:
                raise _BadMod(source.name)
            return vmt_first.on_top_bytes(data) if path.lower().endswith(".vmt") else data
        return read


def _opened(source: Path):
    try:
        return open_vpk_cached(str(source))
    except Exception as exc:                         # noqa: BLE001 - чужой файл
        logger.error(f"{source.name} не читается: {exc}", exc_info=True)
        raise _BadMod(source.name) from exc
