import tempfile
import unittest
from pathlib import Path

from src.services import vmt_tint
from src.services.vmt_service import VMTService


class VMTServiceTests(unittest.TestCase):
    def test_get_weapon_relpaths_special(self):
        rel_path, vmt, vtf = VMTService.get_weapon_relpaths("critHIT")
        self.assertIn("materials", rel_path)
        self.assertEqual(vmt, "crit.vmt")
        self.assertEqual(vtf, "crit.vtf")

    def test_get_weapon_relpaths_normal(self):
        rel_path, vmt, vtf = VMTService.get_weapon_relpaths("scout_c_scattergun")
        self.assertIn("c_models", rel_path)
        self.assertEqual(vmt, "c_scattergun.vmt")
        self.assertEqual(vtf, "c_scattergun.vtf")
    
    def test_get_weapon_relpaths_viewmodel(self):
        rel_path, vmt, vtf = VMTService.get_weapon_relpaths("scout_v_machete")
        self.assertIn("weapons", rel_path)
        self.assertIn("v_machete", rel_path)
        self.assertEqual(vmt, "v_machete.vmt")
        self.assertEqual(vtf, "v_machete.vtf")

    def test_create_vmt_template_from_cdmaterials(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_path = base / "out.vmt"
            VMTService.create_vmt_template_from_cdmaterials(str(out_path), "vgui\\replay\\thumbnails\\models\\c_models", "c_test")
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("$basetexture", content.lower())
            self.assertIn("vgui/replay/thumbnails/models/c_models/c_test", content)
    
    def test_create_vmt_template_special_and_weapon(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            special_path = base / "crit.vmt"
            weapon_path = base / "weapon.vmt"
            VMTService.create_vmt_template(str(special_path), "critHIT")
            VMTService.create_vmt_template(str(weapon_path), "scout_c_scattergun")
            self.assertIn("UnlitGeneric", special_path.read_text(encoding="utf-8"))
            self.assertIn("VertexLitGeneric", weapon_path.read_text(encoding="utf-8"))

    def test_update_vmt_basetexture_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "a.vmt"
            vmt_path.write_text('"VertexLitGeneric"\n{\n\t"$baseTexture" "old/path"\n}', encoding="utf-8")
            VMTService.update_vmt_basetexture_path(str(vmt_path), "vgui\\replay\\thumbnails\\models\\c_models", "c_test")
            content = vmt_path.read_text(encoding="utf-8")
            self.assertIn("vgui/replay/thumbnails/models/c_models/c_test", content)
    
    def test_comment_in_old_russian_encoding(self):
        """У попугая подрывника в игровом VMT комментарий в cp1251"""
        with tempfile.TemporaryDirectory() as tmpdir:
            vmt_path = Path(tmpdir) / "parrot.vmt"
            vmt_path.write_bytes('"VertexLitGeneric"\n{\n"$basetexture" "old"\n// Золотой\n}\n'.encode("cp1251"))
            VMTService.update_vmt_basetexture_path(str(vmt_path), "models/x", "parrot")
            VMTService.remove_paint_proxies(str(vmt_path))
            self.assertIn("parrot", vmt_path.read_text(encoding="utf-8"))

    def test_paint_goes_whole_whatever_the_layout(self):
        """Значения без кавычек (халат медика), два блока подряд, чужой Equals
        (Мушанка: цвет VMT оставался на всей картинке)"""
        select = ('\t\t"SelectFirstIfNonZero"\n\t\t{\n\t\t\t"srcVar1" "$colortint_tmp"\n'
                  '\t\t\t"srcVar2" "$colortint_base"\n\t\t\t"resultVar" "$color2"\n\t\t}\n')
        vmt = ('"VertexLitGeneric"\n{\n\t$blendTintByBaseAlpha 1\n\t$blendTintColorOverBase 0.6 // лён\n'
               '\t"$color2" "{ 85 67 52 }"\n\t"$yellow" "0"\n\t"Proxies"\n\t{\n' + select + select
               + '\t\t"Equals"\n\t\t{\n\t\t\t"srcVar1" "$color2"\n\t\t\t"resultVar" "$phongtint"\n\t\t}\n\t}\n}\n')
        clean = VMTService.without_paint(vmt)
        self.assertNotIn('blendtint', clean.lower())
        self.assertNotIn('selectfirst', clean.lower())
        self.assertIsNone(vmt_tint.preview_tint(clean))
        self.assertEqual(clean.count('{'), clean.count('}'))

    def test_update_vmt_basetexture_insert_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "a.vmt"
            vmt_path.write_text('"VertexLitGeneric"\n{\n\t"$envmap" "env_cubemap"\n}', encoding="utf-8")
            VMTService.update_vmt_basetexture_path(str(vmt_path), "models\\c_models", "c_test")
            content = vmt_path.read_text(encoding="utf-8")
            self.assertIn("$basetexture", content.lower())
            self.assertIn("models/c_models/c_test", content)
    
    def test_update_vmt_basetexture_path_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "missing.vmt"
            VMTService.update_vmt_basetexture_path(str(vmt_path), "models\\c_models", "c_test")
            self.assertFalse(vmt_path.exists())
    
    def test_animated_bumpmap_adds_second_proxy(self):
        """Гифка + normal map: прокси $bumpmap добавляется, $basetexture не теряется"""
        with tempfile.TemporaryDirectory() as tmp:
            vmt_path = Path(tmp) / "a.vmt"
            vmt_path.write_text(
                '"VertexLitGeneric"\n{\n\t"$basetexture" "models/c_test"\n'
                '\t"$bumpmap" "models/c_test_normal"\n}',
                encoding="utf-8")

            VMTService.enable_animated_basetexture(str(vmt_path), 12)
            VMTService.enable_animated_bumpmap(str(vmt_path), 12)
            content = vmt_path.read_text(encoding="utf-8").lower()

            self.assertIn('"animatedtexturevar" "$basetexture"', content)
            self.assertIn('"animatedtexturevar" "$bumpmap"', content)
            self.assertIn('"$frame" "0"', content)
            self.assertIn('"$bumpframe" "0"', content)
            self.assertIn('"animatedtextureframenumvar" "$bumpframe"', content)
            self.assertEqual(content.count('"animatedtexture"'), 2)
            # Оба прокси на одном fps, иначе бамп уедет по фазе от картинки
            self.assertEqual(content.count('"animatedtextureframerate" "12"'), 2)

    def test_animation_joins_the_block_the_game_reads(self):
        """У игровых VMT переводы строк CRLF: анимация уходила во второй
        "Proxies", которого игра не читает. Частота блеска своя"""
        sheen = ('\t\t"AnimatedTexture"\r\n\t\t{\r\n\t\t\t"animatedtexturevar" "$detail"\r\n'
                 '\t\t\t"animatedtextureframerate" "40"\r\n\t\t}\r\n')
        for head in ('"Proxies"', '"Proxies" {', 'proxies // мои'):
            brace = '' if '{' in head else '\r\n\t{'
            text = ('"VertexLitGeneric"\r\n{\r\n\t"$basetexture" "a"\r\n\t'
                    + head + brace + '\r\n' + sheen + '\t}\r\n}\r\n')
            for _ in range(2):
                text = VMTService.add_animated_texture_proxy(text, 12)
            self.assertEqual(text.lower().count('proxies'), 1, head)
            self.assertEqual(text.count('"animatedtexturevar" "$basetexture"'), 1, head)
            self.assertEqual(text.count('"animatedtextureframerate" "40"'), 1, head)
            self.assertEqual(text.count('"animatedtextureframerate" "12"'), 1, head)

    def test_animated_bumpmap_idempotent(self):
        """Повторный вызов не дублирует прокси, только обновляет fps"""
        with tempfile.TemporaryDirectory() as tmp:
            vmt_path = Path(tmp) / "a.vmt"
            vmt_path.write_text(
                '"VertexLitGeneric"\n{\n\t"$bumpmap" "models/c_test_normal"\n}',
                encoding="utf-8")
            VMTService.enable_animated_bumpmap(str(vmt_path), 10)
            VMTService.enable_animated_bumpmap(str(vmt_path), 25)
            content = vmt_path.read_text(encoding="utf-8").lower()
            self.assertEqual(content.count('"animatedtexturevar" "$bumpmap"'), 1)
            self.assertIn('"animatedtextureframerate" "25"', content)
            self.assertNotIn('"animatedtextureframerate" "10"', content)

    def test_update_vmt_bumpmap_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "a.vmt"
            vmt_path.write_text('"VertexLitGeneric"\n{\n\t"$bumpmap" "old/path"\n}', encoding="utf-8")
            VMTService.update_vmt_bumpmap_path(str(vmt_path), "models\\c_models", "c_test_normal")
            content = vmt_path.read_text(encoding="utf-8")
            self.assertIn("models/c_models/c_test_normal", content)
    
    def test_update_vmt_bumpmap_insert_after_basetexture(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "a.vmt"
            vmt_path.write_text('"VertexLitGeneric"\n{\n\t"$basetexture" "path/base"\n}', encoding="utf-8")
            VMTService.update_vmt_bumpmap_path(str(vmt_path), "models\\c_models", "c_test_normal")
            content = vmt_path.read_text(encoding="utf-8")
            self.assertIn("$bumpmap", content)
            self.assertIn("models/c_models/c_test_normal", content)
    
    def test_update_vmt_bumpmap_insert_when_no_basetexture(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vmt_path = base / "a.vmt"
            vmt_path.write_text('"VertexLitGeneric"\n{\n}', encoding="utf-8")
            VMTService.update_vmt_bumpmap_path(str(vmt_path), "models\\c_models", "c_test_normal")
            content = vmt_path.read_text(encoding="utf-8")
            self.assertIn("$bumpmap", content)


if __name__ == "__main__":
    unittest.main()


def test_bumpmap_skips_commented_line(tmp_path):
    """У снайперской винтовки $bumpmap только в комментарии: нужна живая строка"""
    from src.services.vmt_service import VMTService
    vmt = tmp_path / 'c_sniperrifle.vmt'
    vmt.write_text('"VertexLitGeneric"\n{\n\t"$basetexture"\t"models/weapons/c_items/c_sniperrifle"\n'
                   '//\t"$bumpmap" "models/weapons/w_sniperrifle/w_sniperrifle_normal"\n}\n',
                   encoding='utf-8')
    VMTService.update_vmt_bumpmap_path(str(vmt), 'models/weapons/c_items', 'c_sniperrifle_normal')
    VMTService.update_vmt_bumpmap_path(str(vmt), 'models/weapons/c_items', 'c_sniperrifle_normal')
    lines = vmt.read_text(encoding='utf-8').splitlines()
    live = [line for line in lines if '$bumpmap' in line and not line.startswith('//')]
    assert live == ['\t"$bumpmap" "models/weapons/c_items/c_sniperrifle_normal"']
    assert '//\t"$bumpmap" "models/weapons/w_sniperrifle/w_sniperrifle_normal"' in lines


def test_has_live_param_ignores_comments():
    from src.services.vmt_service import VMTService
    text = '"VertexLitGeneric"\n{\n//\t"$bumpmap" "a"\n\t"$bumpmap2" "b"\n}\n'
    assert not VMTService.has_live_param(text, '$bumpmap')
    assert VMTService.has_live_param(text + '\t$BumpMap models/x\n', '$bumpmap')


def test_shader_name_may_go_without_quotes():
    """Так у Valve записаны куртки шпиона и медика: правку было не сохранить"""
    from src.services.vmt_service import VMTService
    body = '{\n\t"$a" "1"\n}\n'
    assert VMTService.validate_vmt_syntax('VertexlitGeneric\n' + body)[0]
    assert not VMTService.validate_vmt_syntax(body)[0]
