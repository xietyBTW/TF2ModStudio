"""Битые и чужие файлы: понятная ошибка вместо зависания и падения"""

import json
import struct
import time
from unittest import mock

import pytest

from src.services import mesh_import_service, vmt_applied, vmt_effects, vmt_spread
from src.services.mesh_import_service import MeshImportError
from src.services.particle_editor.hierarchy import flatten_hierarchy, system_hierarchy
from src.services.smd_service import SMDService

TRI = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0)


def _gltf(tmp_path, nodes=None, uri='tri.bin', **accessor):
    (tmp_path / 'tri.bin').write_bytes(TRI)
    (tmp_path / 'my tri.bin').write_bytes(TRI)
    view = {'buffer': 0, 'byteLength': len(TRI)}
    if 'stride' in accessor:
        view['byteStride'] = accessor.pop('stride')
    doc = {'buffers': [{'uri': uri, 'byteLength': len(TRI)}], 'bufferViews': [view],
           'accessors': [{'bufferView': 0, 'componentType': 5126, 'type': 'VEC3',
                          'count': 3, **accessor}],
           'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
           'nodes': nodes or [{'mesh': 0}]}
    path = tmp_path / 'm.gltf'
    path.write_text(json.dumps(doc), encoding='utf-8')
    return str(path)


def test_vmt_line_of_slashes_does_not_hang():
    start = time.perf_counter()
    text = '"VertexLitGeneric"\n{\n"Proxies" ' + '// ' * 2000 + '\n'
    vmt_effects._PROXIES_RE.search(text)
    vmt_applied.changes(text, text)
    vmt_spread._KEY_RE.match('$a' + ' ' * 30_000)
    assert time.perf_counter() - start < 2
    assert vmt_effects._PROXIES_RE.search('"Proxies" // a\n // b\n {')


@pytest.mark.parametrize('broken', [
    {'stride': 32, 'count': 3_000_000}, {'count': '3'}, {'bufferView': None},
    {'nodes': [{'mesh': 0, 'children': [0]}]},
    {'nodes': [{'children': [i + 1, i + 1]} for i in range(40)] + [{'mesh': 0}]},
])
def test_broken_gltf_is_refused(tmp_path, broken):
    with pytest.raises(MeshImportError):
        mesh_import_service.load_mesh(_gltf(tmp_path, **broken))


def test_gltf_file_name_with_a_space_and_child_without_a_scene(tmp_path):
    path = _gltf(tmp_path, uri='my%20tri.bin', nodes=[{'children': [1]}, {'mesh': 0}])
    assert mesh_import_service.load_mesh(path).triangle_count == 1


@pytest.mark.parametrize('data', [b'glTF', b'glTF' + b'\0' * 8, b'[]'])
def test_gltf_stub_is_refused(tmp_path, data):
    for name in ('m.glb', 'm.gltf'):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(MeshImportError):
            mesh_import_service.load_mesh(str(tmp_path / name))


def test_obj_with_bom_and_a_picture_with_a_space(tmp_path):
    (tmp_path / 'Bat Color.png').write_bytes(b'png')
    (tmp_path / 'm.mtl').write_text('newmtl a\nmap_Kd Bat Color.png\n', encoding='utf-8-sig')
    path = tmp_path / 'm.obj'
    path.write_text('v 0 0 0\nv 1 0 0\nv 0 1 0\nmtllib m.mtl\nusemtl a\nf 1 2 3\n',
                    encoding='utf-8-sig')
    mesh = mesh_import_service.load_mesh(str(path))
    assert mesh.triangle_count == 1
    assert [p.endswith('Bat Color.png') for p in mesh.textures.values()] == [True]


def test_picture_on_a_server_is_not_asked_for():
    assert mesh_import_service.beside('C:/m', '\\\\server\\share\\a.png') == ''
    assert mesh_import_service.beside('C:/m', '../a.png') == 'C:/m\\../a.png'


def test_material_library_on_a_server_is_not_asked_for(tmp_path):
    path = tmp_path / 'm.obj'
    path.write_text('mtllib \\\\server\\share\\m.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n',
                    encoding='utf-8')
    asked = []
    real = mesh_import_service.os.path.isfile
    with mock.patch.object(mesh_import_service.os.path, 'isfile',
                           lambda p: asked.append(str(p)) or real(p)):
        mesh_import_service.load_mesh(str(path))
    assert asked and not [p for p in asked if 'server' in p]


def _smd(material):
    return ('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
            f'triangles\n{material}\n' + '0 0 0 0 0 0 1 0 0\n' * 3 + 'end\n')


@pytest.mark.parametrize('encoding', ['utf-8-sig', 'cp1251'])
def test_smd_in_another_encoding_keeps_its_triangles(tmp_path, encoding):
    user, game, out = (tmp_path / n for n in ('u.smd', 'g.smd', 'o.smd'))
    user.write_text(_smd('дерево'), encoding=encoding)
    game.write_text(_smd('gun'), encoding='utf-8')
    SMDService.replace_model_sections(str(user), str(game), str(out))
    assert out.read_text(encoding='utf-8').count('0 0 0 0 0 0 1') == 3


def test_smd_material_with_a_path_becomes_a_name():
    assert SMDService._sanitize_material_name('C:/any\\Evil.001') == 'evil_001'


def test_particle_tree_of_double_links_is_bounded():
    systems = {f's{i}': {'children': [{'childName': f's{i + 1}'}] * 2} for i in range(40)}
    systems['s40'] = {'children': []}
    tree = system_hierarchy(systems)
    names = list(flatten_hierarchy(tree))
    assert set(names) == set(systems) and len(names) < 50_000
