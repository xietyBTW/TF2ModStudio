"""
Текстуры дополнительных стилей шапки при сборке

Стиль, который пользователь правил, но не оставил активным, собирается
отдельной веткой (`_build_extra_style_models`). Она пишет все текстуры
стиля, а не одну главную: иначе пер-материальные и командные правки молча
терялись бы, и только в игре было бы видно, что заменена лишь часть шапки
"""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.services.vpk_model_pipeline import VpkModelPipeline, texture_slot_key
from src.services.texture_build import panel_extras
from src.shared.constants import Team

BS = chr(92)

QC_MULTI = """
$modelname "hat_style2.mdl"
$cdmaterials "models{bs}workshop{bs}player{bs}items{bs}heavy{bs}hat_style2{bs}"

$texturegroup "skinfamilies"
{{
	{{ "hat_style2"      "hat_style2_1"      "hat_style2_blue" "hat_style2_1_blue" }}
	{{ "hat_style2_blue" "hat_style2_1_blue" "hat_style2_blue" "hat_style2_1_blue" }}
}}
""".format(bs=BS)

QC_SINGLE = """
$modelname "hat_style2.mdl"
$cdmaterials "models{bs}workshop{bs}player{bs}items{bs}heavy{bs}hat_style2{bs}"

$texturegroup "skinfamilies"
{{
	{{ "hat_style2" }}
}}
""".format(bs=BS)


class StyleTexturesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.calls = []
        self._orig = panel_extras.render_extra_texture

        def spy(name, img, *a, **kw):
            self.calls.append((name, os.path.basename(img)))
            return True

        panel_extras.render_extra_texture = spy

    def tearDown(self):
        panel_extras.render_extra_texture = self._orig
        self._tmp.cleanup()

    def _qc(self, text: str) -> str:
        path = self.dir / "hat_style2.qc"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def _img(self, name: str) -> str:
        path = self.dir / name
        path.write_bytes(b"x")
        return str(path)

    def _write(self, qc: str, entry: dict, main_img=None,
               main_tex="hat_style2", **kw) -> int:
        return VpkModelPipeline._write_style_textures(
            qc, entry, main_img, main_tex, self.dir, self.dir / "base.vmt",
            "console/models/hat", (512, 512), "DXT5", [], {}, **kw)

    def test_every_material_and_team_variant_is_written(self):
        """Правки по материалам и по командам доходят до мода целиком"""
        entry = {"textures": {
            Team.RED: {"hat_style2": self._img("body.png"),
                       "hat_style2_1": self._img("lens.png")},
            Team.BLU: {"hat_style2": self._img("body_blu.png")},
        }}
        written = self._write(self._qc(QC_MULTI), entry)

        self.assertEqual(written, 3, self.calls)
        self.assertIn(("hat_style2", "body.png"), self.calls)
        self.assertIn(("hat_style2_1", "lens.png"), self.calls)
        # Синяя картинка пишется под ИМЕНЕМ КОМАНДНОЙ ПАРЫ материала
        self.assertIn(("hat_style2_blue", "body_blu.png"), self.calls)

    def test_shared_columns_do_not_get_a_blu_copy(self):
        """Столбцы, одинаковые в обеих строках, командной пары не имеют"""
        entry = {"textures": {
            Team.RED: {"hat_style2_blue": self._img("always_blue.png")},
        }}
        self._write(self._qc(QC_MULTI), entry)
        names = [n for n, _ in self.calls]
        self.assertEqual(names.count("hat_style2_blue"), 1, self.calls)

    def test_single_image_goes_to_the_main_material(self):
        """Общая картинка стиля (старое поведение) достаётся главному материалу"""
        written = self._write(self._qc(QC_MULTI), {}, main_img=self._img("one.png"))
        self.assertEqual(written, 1)
        self.assertEqual(self.calls, [("hat_style2", "one.png")])

    def test_per_material_edit_wins_over_the_common_image(self):
        entry = {"textures": {Team.RED: {"hat_style2": self._img("card.png")}}}
        self._write(self._qc(QC_MULTI), entry, main_img=self._img("common.png"))
        self.assertEqual(self.calls, [("hat_style2", "card.png")])

    def test_nothing_to_write(self):
        self.assertEqual(self._write(self._qc(QC_MULTI), {}), 0)
        self.assertEqual(self.calls, [])

    def test_missing_files_are_skipped(self):
        entry = {"textures": {Team.RED: {"hat_style2": str(self.dir / "нет.png")}}}
        self.assertEqual(self._write(self._qc(QC_MULTI), entry), 0)

    def test_single_material_style(self):
        entry = {"textures": {Team.RED: {"hat_style2": self._img("body.png")}}}
        self.assertEqual(self._write(self._qc(QC_SINGLE), entry), 1)

    def test_single_card_blue_goes_to_the_team_pair(self):
        """У одноматериальной шапки синяя лежит под служебным ключом"""
        entry = {"textures": {Team.BLU: {"__single__": self._img("blu.png")}}}
        self._write(self._qc(QC_MULTI), entry)
        self.assertEqual(self.calls, [("hat_style2_blue", "blu.png")])

    def test_skin_row_images_are_written(self):
        """Картинка строки скина идёт материалу этой строки, а не базовому"""
        head, _, tail = QC_MULTI.rpartition('}')
        qc = head + '{ "hat_clown" "hat_1_clown" "x" "y" }' + '}' + tail
        entry = {"skin_rows": {"2": {"__single__": self._img("a.png"),
                                     "hat_style2_1": self._img("b.png")},
                               "9": {"hat_style2": self._img("c.png")}}}
        self.assertEqual(self._write(self._qc(qc), entry), 2)
        self.assertEqual(sorted(self.calls), [("hat_1_clown", "b.png"), ("hat_clown", "a.png")])

    def test_opened_style_wins_a_shared_material(self):
        entry = {"textures": {Team.RED: {"hat_style2": self._img("other.png")}}}
        taken = {texture_slot_key("console/models/hat", "hat_style2"): ""}
        self._write(self._qc(QC_MULTI), entry, written_textures=taken)
        self.assertEqual(self.calls, [])

    def test_material_names_are_matched_case_insensitively(self):
        """Панель отдаёт имена в нижнем регистре, QC - как автор написал"""
        entry = {"textures": {Team.RED: {"HAT_STYLE2_1": self._img("lens.png")}}}
        self._write(self._qc(QC_MULTI), entry)
        self.assertIn(("hat_style2_1", "lens.png"), self.calls)

    def test_broken_qc_still_writes_the_main_texture(self):
        """QC не читается - хотя бы главный материал должен уехать в мод"""
        qc = str(self.dir / "нет-такого.qc")
        written = self._write(qc, {}, main_img=self._img("one.png"))
        self.assertEqual(written, 1)
        self.assertEqual(self.calls, [("hat_style2", "one.png")])


class SharedMaterialWarningTests(StyleTexturesTests):
    """
    63 шапки в стоке (Barnstormer, «Gem Only»-серия) держат все стили на ОДНОМ
    материале: стили различаются только геометрией. Разные текстуры для них
    физически невозможны - в мод уедет записанная последней. Молча это делать
    нельзя, иначе выглядит как баг приложения
    """

    def setUp(self):
        super().setUp()
        self.warnings = []
        self.ctx = type("Ctx", (), {"warn": lambda _s, m: self.warnings.append(m)})()

    def test_second_style_on_the_same_material_warns(self):
        seen = {}
        self._write(self._qc(QC_SINGLE),
                    {"textures": {Team.RED: {"hat_style2": self._img("up.png")}}},
                    written_textures=seen, ctx=self.ctx)
        self.assertEqual(self.warnings, [])

        self._write(self._qc(QC_SINGLE),
                    {"textures": {Team.RED: {"hat_style2": self._img("down.png")}}},
                    written_textures=seen, ctx=self.ctx)
        self.assertEqual(len(self.warnings), 1, self.warnings)
        self.assertIn("hat_style2", self.warnings[0])

    def test_same_image_twice_is_not_a_conflict(self):
        """Один стиль пишется для каждого класса - это не конфликт"""
        seen, img = {}, self._img("up.png")
        for _ in range(3):
            self._write(self._qc(QC_SINGLE),
                        {"textures": {Team.RED: {"hat_style2": img}}},
                        written_textures=seen, ctx=self.ctx)
        self.assertEqual(self.warnings, [])

    def test_slot_key_ignores_slash_style_and_case(self):
        """Основная сборка отдаёт путь с обратными слэшами, стиль - с прямыми"""
        self.assertEqual(texture_slot_key(chr(92).join(("console", "models", "hat")), "Hat"),
                         texture_slot_key("console/models/hat/", "hat"))

    def test_styles_in_different_material_folders_do_not_clash(self):
        """211 из 273 шапок держат стили в разных папках - им конфликта нет"""
        seen = {}
        for folder, img in (("console/models/a", "up.png"),
                            ("console/models/b", "down.png")):
            VpkModelPipeline._write_style_textures(
                self._qc(QC_SINGLE),
                {"textures": {Team.RED: {"hat_style2": self._img(img)}}},
                None, "hat_style2", self.dir, self.dir / "base.vmt",
                folder, (512, 512), "DXT5", [], {},
                written_textures=seen, ctx=self.ctx)
        self.assertEqual(self.warnings, [])

    def test_like_red_writes_blue_with_red_picture(self):
        """«Как красная» у стиля: синяя пишется картинкой красной"""
        entry = {"textures": {Team.RED: {"hat_style2_1": self._img("band.png")}},
                 "blu_like_red": ["hat_style2_1"]}
        self._write(self._qc(QC_MULTI), entry, main_img=self._img("body.png"))
        self.assertIn(("hat_style2_1_blue", "band.png"), self.calls)
        # Главная без отметки - синяя остаётся игровой
        self.assertNotIn("hat_style2_blue", [n for n, _ in self.calls])


class UntouchedStyleMaterialsTests(unittest.TestCase):
    """Модель стиля ищет все материалы в папке обхода: нетронутые обязаны
    лечь туда родным VMT, иначе часть стиля в игре фиолетово-чёрная"""

    def test_missing_materials_get_game_vmt_and_edited_stay(self):
        from unittest.mock import patch
        from src.services.texture_build import game_source

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            qc = root / "hat_style2.qc"
            qc.write_text(QC_MULTI, encoding="utf-8")
            out = root / "mat"
            out.mkdir()
            (out / "hat_style2.vmt").write_text("edited")
            asked = []

            def fake(cd, name, tex_vpk, misc_vpk, dest):
                asked.append((cd, name))
                path = Path(dest) / f"{name}.vmt"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("game " + name)
                return str(path)

            with patch.object(game_source, "extract_original_vmt", fake):
                kept = VpkModelPipeline.keep_untouched_materials(
                    str(qc), [f"models{BS}workshop{BS}player{BS}items{BS}heavy{BS}hat_style2{BS}"],
                    out, "tex.vpk", "misc.vpk", str(root / "x"))

            self.assertEqual(kept, ["hat_style2_1", "hat_style2_1_blue", "hat_style2_blue"])
            self.assertEqual((out / "hat_style2.vmt").read_text(), "edited")
            self.assertEqual((out / "hat_style2_1.vmt").read_text(), "game hat_style2_1")
            self.assertEqual(asked[0][0], "models/workshop/player/items/heavy/hat_style2")

    def test_weapon_style_only_material(self):
        """Критокола: материал стиля есть только в строке стиля, сборка о нём
        не спрашивает - он должен лечь игровым VMT"""
        from unittest.mock import patch
        from src.services.texture_build import game_source

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            qc = root / "c_energydrink.qc"
            qc.write_text('$texturegroup "skinfamilies"\n{\n'
                          '\t{ "c_energydrink" }\n\t{ "c_energydrink_blu" }\n'
                          '\t{ "c_energydrink_purp" }\n}\n', encoding="utf-8")
            out = root / "mat"
            out.mkdir()
            for built in ("c_energydrink", "c_energydrink_blu"):
                (out / f"{built}.vmt").write_text("mod")

            def fake(cd, name, tex_vpk, misc_vpk, dest):
                path = Path(dest) / f"{name}.vmt"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("game " + name)
                return str(path)

            with patch.object(game_source, "extract_original_vmt", fake):
                kept = VpkModelPipeline.keep_untouched_materials(
                    str(qc), [f"models{BS}weapons{BS}c_models{BS}c_energydrink{BS}"],
                    out, "tex.vpk", "misc.vpk", str(root / "x"))

            self.assertEqual(kept, ["c_energydrink_purp"])
            self.assertEqual((out / "c_energydrink.vmt").read_text(), "mod")


if __name__ == "__main__":
    unittest.main()
