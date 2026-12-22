import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import src.services.tf2_vpk_extract_service as tf2_module
from src.services.tf2_vpk_extract_service import TF2VPKExtractService


class FakeEntry:
    def __init__(self, data: bytes):
        self._data = data

    def read(self) -> bytes:
        return self._data


class FakeVPK:
    def __init__(self, files):
        self._files = files
        #: Как у настоящего vpk: каталог пуст, пока его не разобрали.
        #: Кэш строит его сам, чтобы объект дальше был только для чтения
        self.tree = None

    def read_index(self):
        self.tree = dict.fromkeys(self._files)

    def __contains__(self, key):
        return key in self._files

    def __getitem__(self, key):
        return FakeEntry(self._files[key])

    def close(self):
        return None


class TF2VpkExtractServiceTests(unittest.TestCase):
    def test_check_mdl_exists_not_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            with patch.object(tf2_module, "VPK_AVAILABLE", False):
                self.assertFalse(TF2VPKExtractService.check_mdl_exists(str(vpk_path), "models/test.mdl"))

    def test_check_mdl_exists_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {"models/test.mdl": b"mdl"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    self.assertTrue(TF2VPKExtractService.check_mdl_exists(str(vpk_path), "models/test.mdl"))

    def test_extract_file_set_missing_mdl_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    with self.assertRaises(RuntimeError):
                        TF2VPKExtractService.extract_file_set(str(vpk_path), "models/weapons/c_models/c_test.mdl", str(base))

    def test_extract_file_set_sanitize_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {"../escape.mdl": b"mdl"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    with self.assertRaises(RuntimeError):
                        TF2VPKExtractService.extract_file_set(str(vpk_path), "../escape.mdl", str(base))

    def test_extract_file_set_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            mdl_rel_path = "models/weapons/c_models/c_test.mdl"
            files = {
                "models/weapons/c_models/c_test.mdl": b"mdl",
                "models/weapons/c_models/c_test.dx90.vtx": b"vtx",
                "models/weapons/c_models/c_test.vvd": b"vvd",
                "models/weapons/c_models/c_test.sw.vtx": b"vtx",
                "models/weapons/c_models/c_test.dx80.vtx": b"vtx",
                "models/weapons/c_models/c_test.phy": b"phy",
            }
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    out_dir = base / "out"
                    extracted = TF2VPKExtractService.extract_file_set(str(vpk_path), mdl_rel_path, str(out_dir))
                    for path in extracted:
                        self.assertTrue(Path(path).exists())

    def test_extract_vmt_file_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            rel_path = "materials/models/weapons/c_models/c_test/c_test.vmt"
            files = {rel_path: b"vmt"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    out_dir = base / "out"
                    result = TF2VPKExtractService.extract_vmt_file(str(vpk_path), "models/weapons/c_models/c_test", "c_test", str(out_dir))
                    self.assertTrue(Path(result).exists())

    def test_extract_vmt_file_ignores_qc_case(self):
        """QC пишет имя как придётся (ETF2L_placement_...), а в VPK оно
        строчное: без находки в мод шёл шаблон без фонга и краски"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {"materials/models/player/items/all_class/etf2l_medal.vmt": b"vmt"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    result = TF2VPKExtractService.extract_vmt_file(
                        str(vpk_path), "models/player/items/all_class", "ETF2L_medal", str(base / "out"))
                    self.assertEqual(Path(result).read_bytes(), b"vmt")

    def test_extract_vmt_file_takes_the_material_not_the_folder(self):
        """В папке v_bat рядом лежат v_bat.vmt и v_wooden_bat.vmt: бита
        собиралась с чужим блеском, а стекло жучка теряло прозрачность"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {"materials/models/weapons/v_bat/v_bat.vmt": b"folder",
                     "materials/models/weapons/v_bat/v_wooden_bat.vmt": b"own"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    result = TF2VPKExtractService.extract_vmt_file(
                        str(vpk_path), "\\models\\weapons\\v_bat\\", "v_wooden_bat", str(base / "out"))
                    self.assertEqual(Path(result).read_bytes(), b"own")

    def test_extract_vmt_file_no_materials_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            rel_path = "materials/models/weapons/c_models/c_test/c_test.vmt"
            files = {rel_path: b"vmt"}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    out_dir = base / "out"
                    result = TF2VPKExtractService.extract_vmt_file(str(vpk_path), "models/weapons/c_models/c_test", "c_test", str(out_dir))
                    self.assertTrue(Path(result).exists())

    def test_extract_vmt_file_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vpk_path = base / "tf2_misc_dir.vpk"
            vpk_path.write_bytes(b"data")
            files = {}
            with patch.object(tf2_module, "VPK_AVAILABLE", True):
                with patch.object(tf2_module.vpk, "open", return_value=FakeVPK(files)):
                    result = TF2VPKExtractService.extract_vmt_file(str(vpk_path), "materials/models", "c_test", str(base))
                    self.assertIsNone(result)

    def test_convert_broken_vtf_gives_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vtf_path = base / "c_test.vtf"
            vtf_path.write_bytes(b"vtf")
            result = TF2VPKExtractService._convert_vtf_to_image(str(vtf_path), str(base), "PNG")
            self.assertIsNone(result)

    def test_convert_real_vtf_keeps_alpha(self):
        """Без сторонних пакетов: VTFLib из tools. Альфа (маски игры) цела"""
        from PIL import Image
        from src.services import vtf_writer

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vtf_path = base / "c_test.vtf"
            vtf_writer.write_vtf(Image.new("RGBA", (8, 8), (255, 0, 0, 128)),
                                 vtf_path, "RGBA8888")
            png = TF2VPKExtractService._convert_vtf_to_image(str(vtf_path), str(base), "PNG")
            jpg = TF2VPKExtractService._convert_vtf_to_image(str(vtf_path), str(base), "JPG")
            self.assertEqual(Path(png).name, "c_test.png")
            self.assertEqual(Image.open(png).getpixel((0, 0)), (255, 0, 0, 128))
            self.assertEqual(Image.open(jpg).mode, "RGB")

    def test_convert_keeps_an_earlier_export(self):
        """Извлечение затирало выгруженную под тем же именем текстуру карточки"""
        from PIL import Image
        from src.services import vtf_writer

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "c_test.png").write_bytes(b"mine")
            vtf_path = base / "c_test.vtf"
            vtf_writer.write_vtf(Image.new("RGBA", (8, 8)), vtf_path, "RGBA8888")
            png = TF2VPKExtractService._convert_vtf_to_image(str(vtf_path), str(base), "PNG")
            self.assertEqual(Path(png).name, "c_test_2.png")
            self.assertEqual((base / "c_test.png").read_bytes(), b"mine")


if __name__ == "__main__":
    unittest.main()
