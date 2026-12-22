import tempfile
import unittest
from pathlib import Path

from src.services.uv_layout_service import UVLayoutService


class UVLayoutServiceTests(unittest.TestCase):
    def test_a_file_for_every_material(self):
        rows = "0 1 2 3 0 0 1 0.1 0.2\n0 1 2 3 0 0 1 0.3 0.4\n0 1 2 3 0 0 1 0.5 0.6\n"
        with tempfile.TemporaryDirectory() as tmp:
            smd_path = Path(tmp) / "file.smd"
            smd_path.write_text(f"triangles\n// comment\n\nmat\n{rows}end_cap\n{rows}end\n",
                                encoding="utf-8")
            made = UVLayoutService.generate_uv_layout_from_smd(
                str(smd_path), str(Path(tmp) / "uv.png"), image_size=(32, 32))
            self.assertEqual([Path(p).name for p in made], ["uv__mat.png", "uv__end_cap.png"])
            self.assertTrue(all(Path(p).exists() for p in made))

    def test_draw_uv_layout_and_generate(self):
        coords = [(0.1, 0.2, 0, 0, 0, 0, 0, 1), (0.3, 0.4, 0, 0, 0, 0, 0, 1), (0.5, 0.6, 0, 0, 0, 0, 0, 1)]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uv.png"
            UVLayoutService.draw_uv_layout(coords, str(output), image_size=(64, 64))
            self.assertTrue(output.exists())
    
    def test_draw_uv_layout_maps_uv_to_full_texture_space(self):
        # UV [0,1]² должно ложиться на всю картинку без отступов/нормализации:
        # рисуем один «треугольник» в трёх известных UV и проверяем пиксели
        from PIL import Image
        # (0,0)=низ-лево, (1,1)=верх-право, (0.5,0.5)=центр (V инвертируется)
        coords = [
            (0.0, 0.0, 0, 0, 0, 0, 0, 1),
            (1.0, 1.0, 0, 0, 0, 0, 0, 1),
            (0.5, 0.5, 0, 0, 0, 0, 0, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uv.png"
            UVLayoutService.draw_uv_layout(
                coords, str(output), image_size=(64, 64),
                line_color="black", point_size=0,
            )
            im = Image.open(str(output)).convert("RGB")
            w, h = im.size

            def near_black(px):
                return px[0] < 128 and px[1] < 128 and px[2] < 128

            # Угол UV(0,0) -> низ-лево; UV(1,1) -> верх-право, центр UV(0.5,0.5)
            self.assertTrue(near_black(im.getpixel((0, h - 1))))
            self.assertTrue(near_black(im.getpixel((w - 1, 0))))
            self.assertTrue(near_black(im.getpixel((w // 2, h // 2))))
            # Противоположные «пустые» углы должны остаться белыми (нет паддинга,
            # но и разметка туда не заходит) - верх-лево и низ-право
            self.assertFalse(near_black(im.getpixel((0, 0))))
            self.assertFalse(near_black(im.getpixel((w - 1, h - 1))))

    def test_draw_uv_layout_default_has_no_vertex_dots(self):
        # По умолчанию (point_size=0) - только линии, без «жирных» точек на
        # вершинах: пиксель рядом с вершиной, но вне линий, остаётся белым
        from PIL import Image
        coords = [
            (0.1, 0.9, 0, 0, 0, 0, 0, 1),   # -> пиксель (10,10) на 100x100
            (0.9, 0.9, 0, 0, 0, 0, 0, 1),
            (0.5, 0.1, 0, 0, 0, 0, 0, 1),
        ]
        off = (7, 10)   # 3px левее вершины (10,10) - вне всех рёбер треугольника
        with tempfile.TemporaryDirectory() as tmp:
            default_png = Path(tmp) / "d.png"
            dots_png = Path(tmp) / "p.png"
            UVLayoutService.draw_uv_layout(coords, str(default_png),
                                           image_size=(100, 100), line_color="black")
            UVLayoutService.draw_uv_layout(coords, str(dots_png), image_size=(100, 100),
                                           line_color="black", point_size=3)
            d = Image.open(str(default_png)).convert("RGB")
            p = Image.open(str(dots_png)).convert("RGB")
            self.assertFalse(d.getpixel(off)[0] < 128)  # без точек - бело
            self.assertTrue(p.getpixel(off)[0] < 128)   # с точками - закрашено

    def test_draw_uv_layout_no_coords(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uv.png"
            with self.assertRaises(ValueError):
                UVLayoutService.draw_uv_layout([], str(output), image_size=(64, 64))

    def test_generate_uv_layout_no_coords(self):
        content = "version 1\nend\n"
        with tempfile.TemporaryDirectory() as tmp:
            smd_path = Path(tmp) / "file.smd"
            output = Path(tmp) / "uv.png"
            smd_path.write_text(content, encoding="utf-8")
            result = UVLayoutService.generate_uv_layout_from_smd(str(smd_path), str(output))
            self.assertFalse(result)
    
    def test_generate_uv_layout_without_the_file(self):
        self.assertEqual(UVLayoutService.generate_uv_layout_from_smd("missing.smd", "uv.png"), [])


if __name__ == "__main__":
    unittest.main()
