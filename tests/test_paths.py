"""
Разделение папки установки и папки данных

Смысл разделения - обновление: оно заменяет папку установки целиком, и всё,
что человек сделал, обязано лежать в другом месте. Проверяем обе стороны: в
разработке ничего не изменилось, в собранном приложении данные ушли в
%LOCALAPPDATA%, а папка под прежним именем переезжает и не затирает новую
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.shared import paths


class DevModeTest(unittest.TestCase):
    """Из репозитория пути обязаны остаться прежними - иначе поедут тесты"""

    def test_both_roots_are_the_current_folder(self):
        with patch.object(paths, "is_frozen", return_value=False):
            self.assertEqual(paths.data_dir() / "cache", Path("cache"))
            self.assertEqual(paths.data_dir() / "work", Path("work"))
            self.assertEqual(paths.install_dir() / "tools/VTF",
                             Path("tools/VTF"))


class ExportDirTest(unittest.TestCase):
    """Папка экспорта из настроек: относительная - от папки данных"""

    def _export(self, configured):
        from src.config.app_config import AppConfig
        with patch.object(paths, "data_dir", return_value=Path(r"C:\Data")), \
                patch.object(AppConfig, "get", return_value=configured):
            return paths.export_dir()

    def test_default_lives_in_data_folder(self):
        """«export» считается от папки данных, а не от текущей папки
        процесса"""
        self.assertEqual(self._export("export"), Path(r"C:\Data\export"))
        self.assertEqual(self._export(""), Path(r"C:\Data\export"))

    def test_absolute_folder_is_taken_as_is(self):
        self.assertEqual(self._export(r"D:\Mods"), Path(r"D:\Mods"))


class FrozenModeTest(unittest.TestCase):
    def test_data_goes_to_localappdata(self):
        with patch.object(paths, "is_frozen", return_value=True):
            with patch.dict("os.environ", {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}):
                self.assertEqual(
                    paths.data_dir(),
                    Path(r"C:\Users\x\AppData\Local") / paths.APP_DIR_NAME)

    def test_without_localappdata_falls_back_to_install_dir(self):
        """Урезанное окружение не повод падать - ведём себя как раньше"""
        with patch.object(paths, "is_frozen", return_value=True):
            with patch.object(paths, "install_dir", return_value=Path(r"C:\App")):
                with patch.dict("os.environ", {}, clear=True):
                    self.assertEqual(paths.data_dir(), Path(r"C:\App"))


class MigrationTest(unittest.TestCase):
    """Папка данных под прежним именем приложения переезжает в новую"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.old = self.base / paths._OLD_APP_DIR_NAME
        self.new = self.base / paths.APP_DIR_NAME

    def _migrate(self, frozen=True):
        # Без подмены LOCALAPPDATA тест унёс бы настоящие данные того, кто его запустил
        with patch.object(paths, "is_frozen", return_value=frozen), \
                patch.dict("os.environ", {"LOCALAPPDATA": str(self.base)}):
            paths.migrate_legacy_data()

    def test_old_folder_moves_and_disappears(self):
        (self.old / "work").mkdir(parents=True)
        (self.old / "work" / "item.json").write_text("моя работа", encoding="utf-8")
        self._migrate()
        self.assertEqual((self.new / "work" / "item.json").read_text(encoding="utf-8"),
                         "моя работа")
        self.assertFalse(self.old.exists())

    def test_leftovers_of_a_work_are_brought_later(self):
        """Прошлый запуск перенёс работу не всю: файл правок был занят"""
        for root, name in ((self.old, "edits.json"), (self.new, "files")):
            (root / "work" / "bat").mkdir(parents=True)
            (root / "work" / "bat" / name).write_text(name, encoding="utf-8")
        self._migrate()
        self.assertEqual(sorted(p.name for p in (self.new / "work" / "bat").iterdir()),
                         ["edits.json", "files"])
        self.assertFalse(self.old.exists())

    def test_existing_data_is_never_overwritten(self):
        """Новая папка уже есть (профиль WebView2) - добираем только недостающее"""
        (self.old / "config").mkdir(parents=True)
        (self.old / "config" / "app_config.json").write_text("старое", encoding="utf-8")
        (self.old / "mods").mkdir()
        (self.new / "config").mkdir(parents=True)
        (self.new / "config" / "app_config.json").write_text("новое", encoding="utf-8")
        self._migrate()
        self.assertEqual((self.new / "config" / "app_config.json").read_text(encoding="utf-8"),
                         "новое")
        self.assertTrue((self.new / "mods").is_dir())
        self.assertTrue((self.old / "config").is_dir(), "непереносимое остаётся на месте")

    def test_nothing_to_move_is_fine(self):
        self._migrate()
        self.assertFalse(self.new.exists())

    def test_dev_mode_moves_nothing(self):
        (self.old / "work").mkdir(parents=True)
        self._migrate(frozen=False)
        self.assertTrue((self.old / "work").exists())


if __name__ == "__main__":
    unittest.main()
