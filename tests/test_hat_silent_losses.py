"""Шапка: что не попало в мод, о том сборка говорит, а карты стиля не теряет"""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.app.session import AppSession
from src.services import vpk_model_pipeline as pipeline
from src.services.texture_build import style_maps

PHONG = {"rimlight": {"enabled": True, "$rimlightboost": "3"}}


class FailedModelsAreReported(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.warnings = []
        self.ctx = SimpleNamespace(temp_dir=Path(tmp.name), vpkroot_dir=Path(tmp.name) / "root",
                                   game_textures={}, warn=self.warnings.append)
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

    def test_styles(self):
        pipeline.VpkModelPipeline._build_extra_style_models(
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


if __name__ == "__main__":
    unittest.main()
