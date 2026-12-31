import logging
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from src.shared.constants import ToolPaths, ToolTimeouts
from src.shared.file_utils import ensure_directory_exists, replace_busy
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class PackagingService:

    #: Предел длины пути у vpk.exe (Win32 MAX_PATH, с нулём в конце)
    MAX_PATH = 260

    @staticmethod
    def longest_path(folder: Path) -> str:
        """Самый длинный абсолютный путь среди файлов папки ('' - пусто)"""
        root = Path(os.path.abspath(folder))
        return max((str(p) for p in root.rglob('*') if p.is_file()), key=len, default='')

    @staticmethod
    def create_vpk_file(ctx, filename: str, export_folder: str = "export", language: str = "en") -> str:
        """Создаёт VPK из ctx.vpkroot_dir и перемещает в export_folder/filename"""
        from src.services.texture_build import ready_frames

        if not ctx.vpkroot_dir.exists():
            logger.warning(f"vpkroot_dir не существует: {ctx.vpkroot_dir}")
        elif logger.isEnabledFor(logging.DEBUG):
            # Дамп дерева vpkroot - только когда debug-лог реально включён,
            # чтобы не обходить всё дерево впустую на обычных сборках
            logger.debug(f"Создание VPK из: {ctx.vpkroot_dir}")
            for root, _dirs, files in os.walk(ctx.vpkroot_dir):
                level = root.replace(str(ctx.vpkroot_dir), '').count(os.sep)
                logger.debug(f"{'  ' * level}{os.path.basename(root)}/")
                for file in files:
                    logger.debug(f"{'  ' * (level + 1)}{file}")

        ready_frames.animate(ctx.vpkroot_dir / "materials")
        return PackagingService.pack_directory(
            vpkroot_dir=ctx.vpkroot_dir,
            filename=filename,
            export_folder=export_folder,
            language=language,
        )

    @staticmethod
    def pack_directory(
        vpkroot_dir: Path,
        filename: str,
        export_folder: str = "export",
        language: str = "en",
    ) -> str:
        """
        Запускает vpk.exe -v <vpkroot_dir>, перемещает результат в export_folder/filename

        Это единственное место в проекте где вызывается vpk.exe.
        CustomVPKService идёт через этот же метод

        Args:
            vpkroot_dir:   Директория с содержимым мода (любое имя; vpk.exe
                           создаст рядом <имя_папки>.vpk)
            filename:      Имя выходного .vpk файла (например, "my_mod.vpk")
            export_folder: Куда переместить готовый файл
            language:      Язык для сообщений об ошибках

        Returns:
            Абсолютный путь к созданному VPK файлу

        Raises:
            VPKCreationError:         vpk.exe вернул ненулевой код
            RequiredFileMissingError: vpk.exe не создал файл
        """
        from src.data.translations import TRANSLATIONS
        from src.shared.exceptions import RequiredFileMissingError, VPKCreationError

        t = TRANSLATIONS.get(language, TRANSLATIONS['en'])

        # Маски своих узоров блеска, на которые ссылаются VMT мода: файл
        # задаётся именем и строится здесь - через это место идут все сборки.
        # Не вышло - сборка падает: без маски на оружии была бы «шахматка»
        from src.services import sheen_patterns, vmt_first
        vmt_first.in_mod(Path(vpkroot_dir))
        # Своя подпапка по имени мода: два мода не делят один путь маски
        sheen_patterns.materialize(Path(vpkroot_dir), namespace=Path(filename).stem)

        # vpk.exe не умеет путей длиннее 260 символов: на таком он падает с
        # «error opening required file …» и обрезанным именем, из которого
        # причину не понять. Говорим её сами, до запуска
        longest = PackagingService.longest_path(vpkroot_dir)
        if len(longest) >= PackagingService.MAX_PATH:
            raise VPKCreationError("", f"path too long: {len(longest)} > "
                                       f"{PackagingService.MAX_PATH - 1}: {longest}")

        vpkroot_parent = vpkroot_dir.parent
        # vpk.exe называет результат по имени упакованной папки (<dir>.vpk),
        # поэтому имя папки может быть любым - не только "vpkroot"
        temp_vpk_path = vpkroot_parent / f"{vpkroot_dir.name}.vpk"

        if temp_vpk_path.exists():
            try:
                temp_vpk_path.unlink()
            except OSError as exc:
                raise PackagingService._locked(temp_vpk_path, exc, language) from exc

        # vpk.exe берётся из bin установленной TF2 (или из бандла). Если ни того,
        # ни другого нет - сразу понятная ошибка «укажите папку TF2», а не сырой
        # FileNotFoundError из subprocess. У упаковки python-fallback'а нет
        vpk_tool = ToolPaths.get_vpk_tool()
        if not Path(vpk_tool).exists():
            msg = t.get('error_vpk_tool_not_found', 'vpk.exe tool not found')
            logger.error(msg)
            raise RequiredFileMissingError(str(vpk_tool), msg)

        logger.info("Запуск vpk.exe для создания VPK...")
        try:
            result = subprocess.run(
                [str(vpk_tool), "-v", str(vpkroot_dir.resolve())],
                cwd=str(vpkroot_parent),
                capture_output=True,
                text=True, errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=ToolTimeouts.VPK,
            )
        except subprocess.TimeoutExpired:
            raise VPKCreationError(
                "", f"vpk.exe timed out after {ToolTimeouts.VPK}s"
            )

        logger.debug(f"vpk.exe завершился с кодом: {result.returncode}")
        if result.stdout:
            logger.debug(f"STDOUT: {result.stdout}")
        if result.stderr:
            logger.debug(f"STDERR: {result.stderr}")

        if result.returncode != 0:
            error_msg = t.get('error_vpk_creation_failed', 'VPK creation failed').format(
                stdout=result.stdout, stderr=result.stderr,
            )
            logger.error(f"Ошибка создания VPK: {error_msg}")
            raise VPKCreationError(result.stdout, result.stderr)

        if not temp_vpk_path.exists():
            error_msg = t.get('error_vpkroot_not_found', 'VPK file not found after creation').format(
                path=vpkroot_parent,
            )
            logger.error(error_msg)
            raise RequiredFileMissingError(str(temp_vpk_path), error_msg)

        final_output = Path(export_folder) / filename
        PackagingService.publish(temp_vpk_path, final_output, language)
        logger.info(f"VPK успешно создан: {final_output}")
        return str(final_output)

    @staticmethod
    def publish(made: Path, final_output: Path, language: str = "en") -> None:
        """Ставит готовый архив на место прежнего. Прежний мод заменяем, только
        когда новый целиком лежит рядом: папка сборки бывает на другом диске, и
        копирование может оборваться"""
        try:
            ensure_directory_exists(final_output.parent)
        except OSError as exc:
            from src.data.translations import TRANSLATIONS
            t = TRANSLATIONS.get(language, TRANSLATIONS['en'])
            raise OSError(t['error_export_folder'].format(path=final_output.parent)) from exc
        ready = final_output.with_name(f"{final_output.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            shutil.move(str(made), str(ready))
            try:
                replace_busy(ready, final_output)
            except OSError as exc:
                raise PackagingService._locked(final_output, exc, language) from exc
        finally:
            ready.unlink(missing_ok=True)

    @staticmethod
    def _locked(path: Path, exc: OSError, language: str) -> Exception:
        """Понятная ошибка вместо сырого WinError 32

        Файл держит запущенная игра с примонтированным модом, GCFScape или
        проводник с превью - самый частый сценарий повторной сборки. Из
        системного сообщения не следует, что делать
        """
        from src.data.translations import TRANSLATIONS
        from src.shared.exceptions import FileLockedError

        t = TRANSLATIONS.get(language, TRANSLATIONS['en'])
        msg = t.get('error_vpk_locked',
                    'The file {path} is in use by another process.').format(path=path)
        logger.error(f"{msg} ({exc})")
        return FileLockedError(str(path), msg)
