"""
Имена материалов своей модели в сборке

«Material.001» из Blender studiomdl собирает как material_001 (нижний регистр,
точки - в подчёркивания): файлы мода обязаны лечь под тем же именем. Под сырым
именем главный материал получал лишний дубль текстуры, а второй материал -
фиолетовую шашку в игре (VMT лежал мимо модели), и карты с таких карточек
терялись
"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.services.texture_build import material_maps, panel_extras
from src.services.vpk_texture_builder import VpkTextureBuilder

LIT = '"VertexLitGeneric"\n{\n}\n'


class _Slots:
    def __init__(self, folder):
        self.vtf_output_path = Path(folder)
        self.vmt_path = Path(folder) / "material_001.vmt"
        self.patched_cdmaterials_path = "console/x"
        self.original_cdmaterials_paths = []

    def vmt(self, name):
        return self.vtf_output_path / f"{name}.vmt"


def _settings(_name):
    return (256, 256), "DXT5", [], {}


class PanelExtrasNamesTests(unittest.TestCase):
    def test_dotted_cards_render_under_the_model_names(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "material_001.vtf").write_bytes(b"x")    # главный уже собран
            with patch.object(panel_extras, "run_extra_render_jobs") as run:
                VpkTextureBuilder._render_panel_extras(
                    {"Material.001": "a.png", "Paint.002": "b.png"}, set(), None,
                    _Slots(d), _settings)
            self.assertEqual([job[0] for job in run.call_args[0][0]], ["paint_002"])


class MaterialMapsNamesTests(unittest.TestCase):
    def test_maps_of_dotted_cards_reach_their_vmt(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "paint_002.vmt").write_text(LIT)
            (out / "material_001.vmt").write_text(LIT)
            derive = {"selfillum": {"derive": True}}
            with patch.object(material_maps, "apply_maps_for_material") as apply:
                VpkTextureBuilder._build_material_maps(
                    {"Paint.002": derive, "Material.001": derive},
                    out, "material_001", out / "material_001.vmt", "console/x", (256, 256),
                    base_image_path="main.png", panel_extra_textures={"Paint.002": "b.png"})
            seen = {c.args[1]: (c.args[2], c.args[3]) for c in apply.call_args_list}
            self.assertEqual(seen["paint_002"], (out / "paint_002.vmt", "b.png"))
            self.assertEqual(seen["material_001"], (out / "material_001.vmt", "main.png"))

    def test_unlit_material_gets_no_maps(self):
        # Экран «Распорядителя»: карты он не читает, а их файлы лежали в моде
        with tempfile.TemporaryDirectory() as d:
            vmt = Path(d) / "screen.vmt"
            vmt.write_text('"UnlitTwoTexture"\n{\n}\n')
            with patch.object(material_maps, "apply_maps_for_material") as apply:
                skipped = VpkTextureBuilder._build_material_maps(
                    {"screen": {"selfillum": {"derive": True}}}, vmt.parent, "main",
                    vmt.parent / "main.vmt", "console/x", (256, 256))
            self.assertEqual((skipped, apply.called), (["screen"], False))


class SleeveMapsTests(unittest.TestCase):
    """Карты с карточки рукава рук: в модели рукав зовётся vm_*, а синий - как
    в таблице скинов (pyro_red -> pyro_blue), а не pyro_red_blue"""

    def test_sleeve_maps_go_to_both_teams_of_the_model_material(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "materials"
            out.mkdir()
            for name in ("vm_pyro_red", "vm_pyro_blue", "pyro_hands_red"):
                (out / f"{name}.vmt").write_text(LIT)
            detail = {"detail": {"image": "d.png"}}
            slots = SimpleNamespace(
                vtf_output_path=out, vmt_path=out / "pyro_hands_red.vmt",
                vtf=lambda n: out / f"{n}.vtf",
                patched_cdmaterials_path="console/x", original_cdmaterials_paths=[],
                tf2_textures_vpk=None, tf2_misc_vpk=None)
            tex = SimpleNamespace(size=(4, 4), format_type="DXT1", flags=[], vtf_options={},
                                  stock_normal_ok=True)
            with patch.object(material_maps, "apply_maps_for_material") as apply, \
                    patch.object(panel_extras, "render_panel_extras") as extras:
                panel_extras.build_secondary_textures(
                    "c_pyro_arms", {"pyro_red": "mine.png", "Other": "o.png"},
                    SimpleNamespace(vpkroot_dir=Path(d)), slots, tex,
                    {"pyro_red": detail}, "pyro_hands_red", "main.png", False, None, _settings,
                    blu_of={"pyro_red": "pyro_blue"},
                    shoulders=[("vm_pyro_red", "pyro_red", "mine.png"),
                               ("vm_pyro_blue", "pyro_blue", None)])
            self.assertEqual([(c.args[2].name, c.args[3]) for c in apply.call_args_list],
                             [("vm_pyro_red.vmt", "mine.png"), ("vm_pyro_blue.vmt", "mine.png")])
            # Картинка рукава уже лежит под vm_*, второй файл никто не читает
            self.assertEqual(list(extras.call_args.args[0]), ["Other"])


if __name__ == "__main__":
    unittest.main()
