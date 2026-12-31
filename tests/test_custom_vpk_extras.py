"""Мод из VPK: рельеф и карты материала доходят до VMT мода

Не только заменённая текстура: галка Normal Map и карты тоже доходят
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from src.services.custom_vpk_service import CustomVPKService

VMT = '"VertexLitGeneric"\n{\n\t"$basetexture" "models/w/m9"\n}\n'


class ApplyMaterialExtrasTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.vpkroot = root / 'vpkroot'
        self.temp = root
        folder = self.vpkroot / 'materials' / 'models' / 'w'
        folder.mkdir(parents=True)
        self.textures = []
        for name in ('m9', 'm9_blue'):
            (folder / f'{name}.vtf').write_bytes(b'vtf')
            (folder / f'{name}.vmt').write_text(VMT, encoding='utf-8')
            self.textures.append({'name': name, 'vtf_name': name,
                                  'vtf_path': str(folder / f'{name}.vtf'),
                                  'vmt_path': str(folder / f'{name}.vmt'),
                                  'vmt_dir': str(folder)})
        self.folder = folder

    def tearDown(self):
        self._tmp.cleanup()

    def run_extras(self, maps, opts):
        def fake_normal(image, vtf_dir, mat, *_a, **_k):
            out = Path(vtf_dir) / f'{mat}_normal.vtf'
            out.write_bytes(b'n')
            return out

        settings = lambda tex: ((64, 64), 'DXT5', [], dict(opts))
        with mock.patch('src.services.normal_map.rgba_from_vtf',
                        return_value=np.zeros((4, 4, 4), np.uint8)), \
             mock.patch('src.services.texture_service.TextureService.write_normal_vtf',
                        side_effect=fake_normal), \
             mock.patch('src.services.texture_build.material_maps'
                        '.apply_maps_for_material') as apply_maps:
            problems = CustomVPKService._apply_material_extras(
                self.textures, {}, maps, settings, self.vpkroot, self.temp, 'ru')
        return problems, apply_maps

    def test_normal_from_mod_texture_goes_into_vmt(self):
        problems, _ = self.run_extras({}, {'normal': True})
        self.assertEqual(problems, [])
        text = (self.folder / 'm9.vmt').read_text(encoding='utf-8')
        self.assertIn('"$bumpmap" "models/w/m9_normal"', text)
        self.assertTrue((self.folder / 'm9_normal.vtf').exists())

    def test_phong_mask_moves_from_the_base_so_the_game_reads_the_normal(self):
        """С $basemapalphaphongmask шейдер нормаль не читает: параметр
        снимается, а родная нормаль мода основой не служит"""
        phong = VMT.replace('}', '\t"$phong" "1"\n\t"$basemapalphaphongmask" "1"\n'
                                 '\t"$bumpmap" "models/w/m9_old"\n}')
        (self.folder / 'm9.vmt').write_text(phong, encoding='utf-8')
        (self.folder / 'm9_old.vtf').write_bytes(b'old')
        self.assertIsNone(CustomVPKService._mod_normal(self.textures[0], self.vpkroot))

        problems, _ = self.run_extras({}, {'normal': True})
        self.assertEqual(problems, [])
        text = (self.folder / 'm9.vmt').read_text(encoding='utf-8')
        self.assertIn('"$bumpmap" "models/w/m9_normal"', text)
        self.assertNotIn('basemapalphaphongmask', text)

    def test_maps_go_to_own_vmt_and_blue_inherits(self):
        maps = {'m9': {'rimlight': {'enabled': True}}}
        problems, apply_maps = self.run_extras(maps, {})
        self.assertEqual(problems, [])
        red, blue = apply_maps.call_args_list
        self.assertEqual(red.args[1:3], ('m9', self.folder / 'm9.vmt'))
        self.assertEqual(red.args[5], 'models/w')
        self.assertEqual(blue.args[2], self.folder / 'm9_blue.vmt')
        self.assertTrue(blue.kwargs.get('params_only'))

    def test_no_vmt_is_reported(self):
        self.textures[0]['vmt_path'] = None
        problems, apply_maps = self.run_extras({'m9': {'rimlight': {'enabled': True}}}, {})
        self.assertEqual(len(problems), 1)

    def test_vmt_edit_of_this_mod_replaces_its_vmt(self):
        from src.domain.preview.vmt_edits import VmtEdits
        from src.services.edited_vmt_service import EditedVMTService
        edited = '"VertexLitGeneric"\n{\n\t"$basetexture" "models/w/m9"\n\t"$phong" "1"\n}\n'
        with EditedVMTService.use(VmtEdits()):
            # Правка того же материала игры и другого мода - не про этот мод
            EditedVMTService.save_edited_vmt('m9_blue', edited)
            EditedVMTService.save_edited_vmt(EditedVMTService.mod_key('D:/mods/b.vpk', 'm9_blue'), edited)
            CustomVPKService._apply_vmt_edits('D:/mods/a.vpk', self.textures)
            self.assertEqual((self.folder / 'm9_blue.vmt').read_text(encoding='utf-8'), VMT)

            EditedVMTService.save_edited_vmt(EditedVMTService.mod_key('D:/mods/a.vpk', 'm9'), edited)
            CustomVPKService._apply_vmt_edits('D:/mods/a.vpk', self.textures)
        self.assertEqual((self.folder / 'm9.vmt').read_text(encoding='utf-8'), edited)

    def test_blue_of_the_mod_follows_the_red_edit_until_it_has_its_own(self):
        from src.domain.preview.vmt_edits import VmtEdits
        from src.services.edited_vmt_service import EditedVMTService
        blue = self.folder / 'm9_blue.vmt'
        blue.write_text(VMT.replace('m9"', 'm9_blue"'), encoding='utf-8')

        def save(name, key):
            EditedVMTService.save_edited_vmt(
                EditedVMTService.mod_key('D:/mods/a.vpk', name), VMT.replace('}', f'\t"{key}" "1"\n}}'))
            CustomVPKService._apply_vmt_edits('D:/mods/a.vpk', self.textures)
            return blue.read_text(encoding='utf-8')

        with EditedVMTService.use(VmtEdits()):
            text = save('m9', '$phong')
            self.assertIn('"$phong" "1"', text)
            self.assertIn('"models/w/m9_blue"', text)
            self.assertIn('"$nocull" "1"', save('m9_blue', '$nocull'))


class ReadyVtfTests(unittest.TestCase):
    def test_ready_vtf_goes_into_the_mod_as_is(self):
        """Готовый VTF пережимался: терял кадры, флаги и качество"""
        from src.services import vpk_writer

        packed = {}

        def pack(vpkroot_dir, **_k):
            packed.update((f.name, f.read_bytes()) for f in Path(vpkroot_dir).rglob('*.v*'))
            return str(vpkroot_dir)

        with tempfile.TemporaryDirectory() as d:
            root, own = Path(d), Path(d) / 'own.vtf'
            own.write_bytes(b'VTF\0 ready')
            vpk_writer.write(root / 'mod.vpk', [
                ('materials/models/w/m9.vmt', VMT.encode),
                ('materials/models/w/m9.vtf', lambda: b'VTF\0 old')])
            with mock.patch('src.services.packaging_service.PackagingService.pack_directory',
                            side_effect=pack):
                ok, message = CustomVPKService.build_custom_mod(
                    str(root / 'mod.vpk'), None, (64, 64), export_folder=str(root / 'out'),
                    filename='new.vpk', extra_texture_callback=lambda *_: str(own))
            self.assertTrue(ok, message)
            self.assertEqual(packed['m9.vtf'], own.read_bytes())


if __name__ == '__main__':
    unittest.main()
