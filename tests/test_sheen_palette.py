"""
Запись цвета своего узора блеска: любые цвета слоёв доходят до игры

Правило проверено в игре (чёрный блеск на обрезе): непрозрачность прохода -
КРАСНЫЙ канал маски x яркость оттенка, цвет - оттенок x маска
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from src.services import sheen_builder as sb
from src.services import sheen_library as sl
from src.services import sheen_palette as pal
from src.services import sheen_patterns as sp
from src.services import vmt_effects as fx
from tests.test_sheen_patterns import BOUNDS, STOCK


def layer(kind="stripe", **kw):
    return sb.new_layer(kind) | kw


class ClassifyTests(unittest.TestCase):
    def test_colours_choose_the_encoding(self):
        for colours, want in ((["#ffffff", "#ffc93c"], pal.WARM), (["#000000", "#3fa0ff"], pal.COLD),
                              (["#000000", "#ffffff"], pal.MIXED), (["#ff66b3", "#3fd8ff"], pal.MIXED),
                              (["#7a2aff"], pal.MIXED), ([], pal.WARM)):
            self.assertEqual(pal.classify({"layers": [layer(color=c) for c in colours]}), want, colours)

    def test_mask_layers_and_hidden_layers_do_not_vote(self):
        spec = {"layers": [layer(color="#000000"), layer(color="#ffffff", on=False),
                           layer(color="#ffffff", blend="mask")]}
        self.assertEqual(pal.classify(spec), pal.COLD)

    def test_gradient_counts_every_stop(self):
        mixed = layer(fill="space", stops=[[0, "#ff0000"], [1, "#00ffff"]])
        self.assertEqual(pal.classify({"layers": [mixed]}), pal.MIXED)

    def test_picture_votes_by_its_visible_colours(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            for name, colours, want in (("a", ["#000000", "#ff8020"], pal.WARM),      # чёрный фон не в счёт
                                        ("b", ["#000000", "#2060ff"], pal.COLD),
                                        ("c", ["#ff8020", "#2060ff"], pal.MIXED)):
                img = Image.new("RGB", (64, 64), colours[0])
                img.paste(colours[1], (0, 0, 32, 64))
                img.save(Path(tmp) / f"{name}.png")
                spec = {"layers": [layer("image", image=str(Path(tmp) / f"{name}.png"), fill="image")]}
                self.assertEqual(pal.classify(spec), want, name)


def in_game(mask, palette, back):
    """weapon_sheen_pass без HDR: что увидит игрок, линейно (3, h, w)"""
    tint = np.float32(pal.tint(palette, 1))[:, None, None]
    light = pal.linear(mask[..., :3].transpose(2, 0, 1) / 255)
    alpha = np.clip(tint.max() * light[0], 0, 1)
    return alpha * np.clip(tint * light, 0, 1) + (1 - alpha) * back


class MixedTests(unittest.TestCase):
    """Тёмное рядом со светлым: оба слоя видны и своего цвета"""

    def test_every_pair_reaches_the_game(self):
        for top, below in (("#ffffff", "#2a6bff"), ("#ff66b3", "#3fd8ff"), ("#ffc93c", "#000000"),
                           ("#ff2020", "#4dff80"), ("#b366ff", "#3fd8ff")):
            spec = {"layers": [layer(color=top, width=0.4, wave=0, start=0, end=1, blend="over"),
                               layer("fill", color=below, start=0, end=1, fade=0)]}
            self.assertEqual(pal.classify(spec), pal.MIXED)
            pic = sb.render(spec, 21, 3.0, "low", palette=pal.MIXED)[10]
            shown = pal.srgb(in_game(pic, pal.MIXED, 0.05)).reshape(3, -1)
            for colour in (top, below):
                # Верх маски - 0.9 яркости (PEAK), как у остальных записей
                want = np.array([int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)])[:, None] * 0.9
                self.assertLess(np.abs(shown - want).max(axis=0).min(), 0.26, (top, below, colour))

    def test_soft_white_stays_like_the_warm_one(self):
        spec = {"layers": [layer("clouds", color="#ffffff")]}
        for back in (0.02, 0.05, 0.1):
            warm, mixed = (pal.srgb(in_game(sb.render(spec, 21, 3.0, "low", palette=p)[10], p, back))
                           for p in (pal.WARM, pal.MIXED))
            self.assertLess(np.sqrt(((warm - mixed) ** 2).mean()), 0.05, back)

    def test_empty_place_stays_empty(self):
        self.assertEqual(sb.render({"layers": [layer(width=0.1)]}, 21, 3.0, "low", palette=pal.MIXED)[1][..., :3].max(), 0)


class FramesTests(unittest.TestCase):
    def test_cold_frames_keep_a_black_layer_in_the_red_channel(self):
        spec = {"layers": [layer(color="#000000"), layer("sparkle", color="#0080ff", count=40)]}
        warm = np.stack(sb.render(spec, 30, 3.0))
        cold = np.stack(sb.render(spec, 30, 3.0, palette=pal.COLD))
        self.assertEqual(warm[..., 0].max(), 0)          # в тёплой чёрный пропал бы
        self.assertGreater(cold[..., 0].max(), 200)      # форма полосы - в красном
        self.assertGreater(cold[..., 2].max(), 150)      # синие искры - своим цветом
        self.assertTrue((cold[..., 3] == 255).all())     # DXT1 без прозрачности


class EffectAndBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch("src.services.work_store.WORK_DIR", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def _apply(self, pid):
        return fx.apply(fx.SHEEN, {"pattern": pid, "bright": 2, "when": "game"},
                        STOCK, STOCK, BOUNDS)["text"]

    def test_own_cold_pattern_gets_tint_without_red(self):
        pid = sl.save("", "Тень", {"layers": [layer(color="#000000")]}, 2.0)
        out = self._apply(pid)
        self.assertIn('"$tf2sg_sheen" "[0 2 2]"', out)
        self.assertRegex(out, r'tf2sg/sheen/' + pid + r'_a\d+k_\d+"')
        got = fx.values(fx.SHEEN, out)
        # «Вид» - поле шаблонов, служебный оттенок своего узора не цвет формы
        self.assertEqual((got["dark"], got["color"]), ("off", "#ffffff"))

    def test_build_follows_the_pattern_repainted_after_the_effect(self):
        pid = sl.save("", "Тень", {"layers": [layer(color="#000000")]}, 2.0)
        out = self._apply(pid)
        sl.save(pid, "Тень", {"layers": [layer(color="#ffffff")]}, 2.0)   # перекрасили
        root = Path(self.tmp.name) / "mod"
        (root / "materials" / "models").mkdir(parents=True)
        vmt = root / "materials" / "models" / "a.vmt"
        vmt.write_text(out, encoding="utf-8")
        sp.materialize(root, "console")
        text = vmt.read_text(encoding="utf-8")
        self.assertIn('"$tf2sg_sheen" "[2 2 2]"', text)
        self.assertNotRegex(text, r'_a\d+k_\d+"')

    def test_mixed_pattern_builds_with_its_own_cube_for_hdr(self):
        pid = sl.save("", "Пара", {"layers": [layer(color="#ffffff"), layer("fill", color="#2a6bff")]}, 2.0)
        out = self._apply(pid)
        self.assertIn('"$tf2sg_sheen" "[2 40 2]"', out)
        root = Path(self.tmp.name) / "mod"
        (root / "materials" / "models").mkdir(parents=True)
        vmt = root / "materials" / "models" / "a.vmt"
        vmt.write_text(out, encoding="utf-8")
        sp.materialize(root, "console")
        text = vmt.read_text(encoding="utf-8")
        self.assertIn('"$sheenmap" "console/tf2sg/sheen/flatm"', text)
        self.assertEqual(fx.values(fx.SHEEN, text)["shine"], "flat")
        folder = root / "materials" / "console" / "tf2sg" / "sheen"
        # Без HDR игра читает 89 через sRGB, с HDR - само число
        plain = (folder / "flatm.vtf").read_bytes()
        hdr = np.frombuffer((folder / "flatm.hdr.vtf").read_bytes()[-8:], np.float16)
        self.assertAlmostEqual(float(pal.linear(np.float32(plain[-4] / 255))), float(hdr[0]), places=2)
        self.assertLess(hdr[1], hdr[0])
        mask = next(folder.glob(f"{pid}_*m_*.vtf")).read_bytes()
        self.assertEqual(int.from_bytes(mask[52:56], "little"), 3)       # BGR888


if __name__ == "__main__":
    unittest.main()
