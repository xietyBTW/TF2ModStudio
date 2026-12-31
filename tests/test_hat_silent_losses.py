"""Шапка: что не попало в мод, о том сборка говорит, а карты стиля не теряет"""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.app.session import AppSession
from src.services import hat_style_build, vmt_parse, vpk_model_pipeline as pipeline
from src.services.build_context import MaterialSlots
from src.services.texture_build import style_maps

PHONG = {"rimlight": {"enabled": True, "$rimlightboost": "3"}}


class FailedModelsAreReported(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.warnings = []
        self.ctx = SimpleNamespace(temp_dir=Path(tmp.name), vpkroot_dir=Path(tmp.name) / "root",
                                   game_textures={}, warn=self.warnings.append,
                                   cancelled=lambda: False)
        for target, value in (("TF2VPKExtractService.check_mdl_exists", {"return_value": True}),
                              ("mds.decompile_into", {"side_effect": RuntimeError("сбой")})):
            p = patch.object(*self._split(target), **value)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def _split(target):
        owner, name = target.split(".")
        return getattr(pipeline, owner), name

    def test_classes(self):
        pipeline.VpkModelPipeline._build_extra_class_hat_models(
            self.ctx, "", None, None, False, "misc.vpk", "studiomdl.exe", "tf", "ru",
            lambda *a: None,
            target_mdl_paths=["models/player/items/all_class/hat_scout.mdl",
                              "models/player/items/all_class/hat_medic.mdl"])
        self.assertEqual(len(self.warnings), 1, self.warnings)
        self.assertIn("scout, medic", self.warnings[0])

    def test_stopped_build_skips_the_other_models(self):
        self.ctx.cancelled = lambda: True
        with patch.object(pipeline.VpkModelPipeline, "_class_hat_model") as one:
            pipeline.VpkModelPipeline._build_extra_class_hat_models(
                self.ctx, "", None, None, False, "misc.vpk", "studiomdl.exe", "tf", "ru",
                lambda *a: None, target_mdl_paths=["models/player/items/all_class/hat_scout.mdl"])
            hat_style_build.build_extra_styles(
                self.ctx, [{"mdl_paths": ["models/hat/style.mdl"], "image_path": "a.png"}],
                "misc.vpk", "studiomdl.exe", "tf", "ru", lambda *a: None, (64, 64), "DXT5",
                [], {}, Path("base.vmt"))
        one.assert_not_called()
        self.assertEqual(self.warnings, [])

    def test_same_file_name_for_every_class(self):
        """Очки лежат как items/<класс>/summer_shades.mdl: общая папка смешала бы
        модели классов, их собирают одновременно"""
        classes = ("scout", "medic", "heavy", "spy")
        gate = threading.Barrier(len(classes), timeout=10)

        def decompile(_key, _vpk, candidates, target):
            Path(target).mkdir(parents=True, exist_ok=True)
            qc = Path(target) / "model.qc"
            qc.write_text(candidates[0], encoding="utf-8")
            gate.wait()
            return str(qc)

        made = {}

        def compiled(sub, qc):
            made[Path(qc).read_text(encoding="utf-8")] = sub.compile_dir
        paths = [f"models/player/items/{c}/summer_shades.mdl" for c in classes]
        with patch.object(pipeline.mds, "decompile_into", side_effect=decompile), \
                patch.object(pipeline.ModelBuildService, "patch_qc_file"), \
                patch.object(pipeline.ModelBuildService, "compile"), \
                patch.object(pipeline.ModelService, "copy_compiled_models_to_vpkroot",
                             side_effect=compiled):
            pipeline.VpkModelPipeline._build_extra_class_hat_models(
                self.ctx, "", None, None, False, "misc.vpk", "studiomdl.exe", "tf", "ru",
                lambda *a: None, target_mdl_paths=paths)
        self.assertEqual(self.warnings, [])
        self.assertEqual(set(made), set(paths))
        self.assertEqual(len(set(made.values())), len(classes))

    def test_styles_that_share_a_material_get_their_own_pictures(self):
        """63 шапки в стоке держат стили на одном материале: в моде осталась
        бы картинка одного. Общий файл только у стилей с одной моделью"""
        root = self.ctx.vpkroot_dir
        hat = "models/player/items/heavy/"
        qcs, folders = {}, []

        def decompile(key, _vpk, _candidates, target):
            Path(target).mkdir(parents=True, exist_ok=True)
            qc = Path(target) / f"{key}.qc"
            qc.write_text('$cdmaterials "models/hat/"\n$texturegroup "skinfamilies"\n{\n\t{ "hat" }\n}\n')
            return str(qc)

        def copied(_sub, qc):
            mdl = root / f"{hat}{Path(qc).stem}.mdl"
            mdl.parent.mkdir(parents=True, exist_ok=True)
            mdl.write_bytes(b"")
            qcs[mdl.stem] = Path(qc).read_text(encoding="utf-8")
        images = [str(Path(self.ctx.temp_dir) / f"{n}.png") for n in range(3)]
        for img in images:
            Path(img).write_bytes(b"x")
        (root / hat).mkdir(parents=True)
        (root / hat / "opened.mdl").write_bytes(b"")
        with patch.object(pipeline.mds, "decompile_into", side_effect=decompile), \
                patch.object(pipeline.ModelBuildService, "compile"), \
                patch.object(pipeline.ModelService, "copy_compiled_models_to_vpkroot", side_effect=copied), \
                patch.object(pipeline.VpkModelPipeline, "keep_untouched_materials", return_value=[]), \
                patch.object(hat_style_build.panel_extras, "render_extra_texture",
                             side_effect=lambda name, img, folder, *a: folders.append(
                                 (folder.relative_to(root).as_posix(), Path(img).stem))):
            hat_style_build.build_extra_styles(
                self.ctx, [{"mdl_paths": [f"{hat}{mdl}.mdl"], "image_path": img}
                           for mdl, img in zip(("style1", "style2", "opened"), images)],
                "misc.vpk", "studiomdl.exe", "tf", "ru", lambda *a: None, (64, 64), "DXT5",
                [], {}, Path("base.vmt"), bypass_prefix="console\\ab12")
        self.assertEqual(self.warnings, [])
        self.assertEqual(folders, [("materials/console/ab12/s1/models/hat", "0"),
                                   ("materials/console/ab12/s2/models/hat", "1"),
                                   ("materials/console/ab12/models/hat", "2")])
        for name, folder in (("style1", "s1\\"), ("style2", "s2\\"), ("opened", "")):
            self.assertIn(f"console\\ab12\\{folder}models", qcs[name].replace("/", "\\"))

    def test_material_of_one_class_gets_its_game_vmt(self):
        """Кроссовки: у подрывника свой материал в своей папке. Без VMT в папке
        мода модель фиолетовая, а человек должен знать, что картинка туда не легла"""
        demo = Path(self.ctx.temp_dir) / "shoes_demo.qc"
        demo.write_text('$texturegroup "skinfamilies"\n{\n\t{ "shoes_demo" }\n}\n')

        def extract(cd, name, *_a):
            path = Path(self.ctx.temp_dir) / f"{name}.vmt"
            path.write_text(cd)
            return str(path)
        with patch.object(pipeline.VpkModelPipeline, "_class_hat_model",
                          return_value=(str(demo), ["models/player/items/demo/"])), \
                patch.object(pipeline.game_source, "extract_original_vmt", side_effect=extract):
            pipeline.VpkModelPipeline._build_extra_class_hat_models(
                self.ctx, "", None, None, False, "misc.vpk", "studiomdl.exe", "tf", "ru",
                lambda *a: None, target_mdl_paths=["models/player/items/demo/shoes_demo.mdl"],
                bypass_prefix="console\\ab12")
        vmt = self.ctx.vpkroot_dir / "materials/console/ab12/models/player/items/demo/shoes_demo.vmt"
        self.assertEqual(vmt.read_text(), "models/player/items/demo")
        self.assertEqual(len(self.warnings), 1)
        self.assertIn("demoman", self.warnings[0])

    def test_vmt_edits_reach_an_unopened_style(self):
        """Синий без своей правки берёт правку красного, как у открытого стиля"""
        root = self.ctx.temp_dir
        qc = root / "hat.qc"
        qc.write_text('$texturegroup "skinfamilies"\n{\n\t{ "hat" }\n\t{ "hat_blue" }\n}\n')
        game = {n: root / f"{n}_game.vmt" for n in ("hat", "hat_blue")}
        slots = MaterialSlots(root, root / "main.vmt", "console/x")
        for name, path in game.items():
            path.write_text(f'"VertexLitGeneric"\n{{\n\t"$basetexture" "x/{name}"\n\t"$own" "{name}"\n}}\n')
            slots.vmt(name).write_bytes(path.read_bytes())
        edit = root / "edit.vmt"
        edit.write_text(game["hat"].read_text().replace("}", '\t"$phongboost" "9"\n}'))
        with patch.object(hat_style_build.game_source, "edited_vmt",
                          side_effect=lambda name: str(edit) if name == "hat" else None), \
                patch.object(hat_style_build.game_source, "find_original_vmt",
                             side_effect=lambda name, *a: str(game[name])):
            hat_style_build._apply_vmt_edits(str(qc), slots, ["hat", "hat_blue"], root)
        docs = {n: vmt_parse.parse(slots.vmt(n).read_text()) for n in game}
        self.assertEqual([d.get("phongboost") for d in docs.values()], ["9", "9"])
        self.assertEqual([d.get("own") for d in docs.values()], ["hat", "hat_blue"])
        self.assertEqual(docs["hat_blue"].get("basetexture"), "x/hat_blue")

    def test_styles(self):
        hat_style_build.build_extra_styles(
            self.ctx, [{"mdl_paths": ["models/player/items/heavy/style2.mdl"] * 9}],
            "misc.vpk", "studiomdl.exe", "tf", "ru", lambda *a: None, (64, 64), "DXT5",
            [], {}, Path("base.vmt"))
        self.assertEqual(len(self.warnings), 1, self.warnings)
        self.assertEqual(self.warnings[0].count("style2"), 1)


class StyleMapsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.vmt = self.dir / "hat.vmt"
        self.vmt.write_text('"VertexLitGeneric"\n{\n\t"$basetexture" "models/hat"\n'
                            '\t"$bumpmap" "models/hat_normal"\n}\n', encoding="utf-8")
        self.warnings, self.done = [], set()

    def _apply(self, maps, shared=()):
        return style_maps.apply_style_maps(
            {"texture_maps": {"": maps}}, "Hat", None, self.dir, "console/models", (64, 64),
            lambda texture: None, self.dir, set(shared), self.done, self.warnings.append)

    def test_maps_without_a_picture_reach_the_vmt(self):
        self.assertEqual(self._apply(PHONG), 1)
        self.assertIn("$rimlightboost", self.vmt.read_text(encoding="utf-8").lower())

    def test_other_class_of_the_style_does_not_write_twice(self):
        self._apply(PHONG)
        self.assertEqual(self._apply(PHONG, shared=["hat"]), 0)
        self.assertEqual(self.warnings, [])

    def test_material_of_another_style_is_left_alone(self):
        self.assertEqual(self._apply(PHONG, shared=["hat"]), 0)
        self.assertEqual(len(self.warnings), 1)

    def test_style_with_maps_only_is_built(self):
        s = AppSession()
        s._hat_style = 0
        s._hat_styles = {1: {"models": {"scout": "a.mdl"},
                             "edits": {"texture_maps": {"": PHONG}}},
                         2: {"models": {"scout": "b.mdl"},
                             "edits": {"texture_maps": {"": {}}}}}
        [build] = s._hat_style_builds()
        self.assertEqual(build["texture_maps"], {"": PHONG})
        self.assertFalse(build["vmt_only"])
        # Правка VMT - на всю шапку: чей она материал, решит сборка по модели
        s.preview.vmt.texts = {"hat_b": "VertexLitGeneric {}"}
        self.assertEqual([b["vmt_only"] for b in s._hat_style_builds()], [False, True])


if __name__ == "__main__":
    unittest.main()
