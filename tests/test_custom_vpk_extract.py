"""Распаковка VPK мода: чужой архив не пишет за пределы своей папки"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import vpk

from src.services.custom_vpk_service import CustomVPKService, _in_materials


class _FakePak(dict):
    """Архив с заданными именами: настоящий VPK с «..» библиотекой не собрать"""

    def __getitem__(self, name):
        data = super().__getitem__(name)
        return type("Entry", (), {"read": lambda self: data})()


class ExtractTests(unittest.TestCase):
    BAD = ("../evil.txt", "materials/../../evil.txt", "..\\evil.txt",
           "C:/evil.txt", "/../evil.txt", "\\\\host\\share\\evil.txt")

    def test_archive_with_outside_path_is_refused_before_any_write(self):
        for name in self.BAD:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / "out"
                pak = _FakePak({"materials/ok.vmt": b"ok", name: b"evil"})
                with patch("vpk.open", return_value=pak):
                    ok = CustomVPKService.extract_vpk_to_dir("mod.vpk", str(out_dir))
                self.assertFalse(ok)
                self.assertEqual([p for p in Path(tmp).rglob("*") if p.is_file()], [])

    def test_ordinary_archive_is_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            self.assertTrue(CustomVPKService.extract_vpk_to_dir(self._mod(tmp), str(out_dir)))
            self.assertEqual((out_dir / "models" / "a.mdl").read_bytes(), b"y" * 5000)

    def test_half_downloaded_archive_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(self._mod(tmp))
            mod.write_bytes(mod.read_bytes()[:-3000])
            self.assertFalse(CustomVPKService.extract_vpk_to_dir(str(mod), str(Path(tmp) / "out")))

    def test_archive_bigger_than_the_limit_is_refused_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("src.services.custom_vpk_service.MAX_TOTAL", 4000):
            out_dir = Path(tmp) / "out"
            self.assertFalse(CustomVPKService.extract_vpk_to_dir(self._mod(tmp), str(out_dir)))
            self.assertEqual([p for p in out_dir.rglob("*") if p.is_file()], [])

    @staticmethod
    def _mod(tmp: str) -> str:
        source = Path(tmp) / "source" / "models"
        source.mkdir(parents=True)
        (source / "a.mdl").write_bytes(b"y" * 5000)
        path = str(Path(tmp) / "mod.vpk")
        vpk.new(str(source.parent)).save(path)
        return path

    def test_texture_path_from_a_vmt_stays_inside_the_mod(self):
        self.assertIsNone(_in_materials(Path("mod"), "../../../victim"))
        self.assertEqual(_in_materials(Path("mod"), "models/a").name, "a.vtf")

    def test_unreadable_archive_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.vpk"
            bad.write_bytes(b"not a vpk")
            self.assertFalse(CustomVPKService.extract_vpk_to_dir(str(bad), str(Path(tmp) / "out")))


if __name__ == "__main__":
    unittest.main()
