"""
Синяя строка скинов с ответом «из игры»

Синяя текстура и так лежит в игре: VMT мода смотрит на неё её путём (как у
золота), а копия VTF в моде была мёртвым весом. Если родной VMT смотрит на
текстуру с другим именем (синий цвет задан в самом VMT), всё по-старому
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.services import vmt_parse
from src.services.texture_build import blu_rows, game_source
from src.services.vpk_texture_builder import VpkTextureBuilder
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL

NL = chr(10)
MAIN_VMT = '"VertexLitGeneric"\n{\n\t"$basetexture" "console/models/x/c_gun"\n}\n'


def _Slots(folder):
    from src.services.build_context import MaterialSlots
    return MaterialSlots(
        vtf_output_path=Path(folder), vmt_path=Path(folder) / "c_gun.vmt",
        patched_cdmaterials_path="console/models/x", original_cdmaterials_paths=["models/x"])


def build(folder, game_texture, red_row=("c_gun",), blu_row=("c_gun_blue",), asked=None):
    slots = _Slots(folder)
    slots.vmt_path.write_text(MAIN_VMT)

    def answer(material, *_):
        if asked is not None:
            asked.append(material)
        return EXTRA_TEX_USE_GAME_ORIGINAL

    copy = game_source.GameVtf(b"VTF-copy", "models/x/c_gun")
    with patch.object(game_source, "game_texture", return_value=game_texture), \
            patch.object(game_source, "find_original_vtf", return_value=copy):
        VpkTextureBuilder._build_blu_row_textures(
            list(blu_row), {"red_row": list(red_row)}, "c_gun", "c_gun.vtf", None, slots, None,
            answer, "c_gun", None, False, {})
    vmt = vmt_parse.parse(slots.vmt("c_gun_blue").read_text()).get("basetexture")
    return vmt, slots.vtf("c_gun_blue").exists()


class BluGameTextureTests(unittest.TestCase):
    def test_game_blue_is_linked_not_copied(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build(d, "models/x/c_gun_blue"), ("models/x/c_gun_blue", False))

    def test_same_blue_in_a_shared_column_is_asked_once(self):
        # Медиган: синий материал стоит и во втором столбце обеих строк
        asked = []
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(
                build(d, "models/x/c_gun_blue", red_row=("c_gun", "c_gun_blue"),
                      blu_row=("c_gun_blue", "c_gun_blue"), asked=asked),
                ("models/x/c_gun_blue", False))
        self.assertEqual(asked, ["c_gun_blue"])

    def test_other_texture_keeps_the_old_copy(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build(d, "models/x/c_gun"), ("console/models/x/c_gun_blue", True))


class BluSourceTests(unittest.TestCase):
    def test_without_red_vmt_blue_takes_its_own(self):
        """Второй материал рук со своей картинкой: красный VMT к этому времени
        не записан, и синий выходил из одной строки $basetexture"""
        with tempfile.TemporaryDirectory() as d:
            slots, own = _Slots(d), Path(d) / "game" / "hands_blue.vmt"
            red = slots.vmt("hands_red")
            with patch.object(game_source, "find_original_vmt", return_value=str(own)):
                self.assertEqual(blu_rows._own_look("hands_blue", red, None, slots), own)
                red.write_text(MAIN_VMT)
                self.assertEqual(blu_rows._own_look("hands_blue", red, None, slots), red)


class BluOwnEditTests(unittest.TestCase):
    """Правка синего из редактора (на синей команде) - вместо копии красного"""

    def _build(self, d, game_texture):
        edit = Path(d) / "edit.vmt"
        edit.write_text('"VertexLitGeneric"' + NL + '{' + NL + '"$basetexture" "models/x/c_gun_blue"' + NL + '"$phongboost" "9"' + NL + '}' + NL)
        own = {"c_gun_blue": str(edit)}
        with patch.object(game_source, "edited_vmt", side_effect=lambda n: own.get(n.lower())), \
                patch.object(game_source, "find_original_vmt", return_value=None):
            build(d, game_texture)
        return vmt_parse.parse(_Slots(d).vmt("c_gun_blue").read_text())

    def test_blue_edit_replaces_the_copy_of_red(self):
        with tempfile.TemporaryDirectory() as d:
            vmt = self._build(d, "models/x/c_gun_blue")
        self.assertEqual(vmt.get("phongboost"), "9")
        # Синяя «из игры» лежит ссылкой: путь правки остаётся игровым
        self.assertEqual(vmt.get("basetexture"), "models/x/c_gun_blue")

    def test_blue_edit_points_at_the_mod_texture(self):
        with tempfile.TemporaryDirectory() as d:
            vmt = self._build(d, "models/x/c_gun")
        self.assertEqual(vmt.get("phongboost"), "9")
        self.assertEqual(vmt.get("basetexture"), "console/models/x/c_gun_blue")


if __name__ == "__main__":
    unittest.main()
