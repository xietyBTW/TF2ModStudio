"""Чья картинка достаётся материалу сборки"""

from pathlib import Path

import pytest

from src.services import material_plan
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL


@pytest.mark.parametrize('image, cards, expected', [
    # Первая карточка - стекло, а главный материал сборки - сам монстр
    ('glass.png', {'glass': 'glass.png', 'monster': 'own.png'}, 'own.png'),
    ('glass.png', {'glass': 'glass.png'}, EXTRA_TEX_USE_GAME_ORIGINAL),
    # Главная карточка в доп. материалы не входит
    ('main.png', {'glass': 'glass.png'}, 'main.png'),
    ('main.png', None, 'main.png'),
    # Одна и та же картинка на обеих карточках
    ('a.png', {'glass': 'a.png', 'Monster': 'a.png'}, 'a.png'),
])
def test_main_image(image, cards, expected):
    assert material_plan.main_image(image, 'monster', ['glass'], cards) == expected


@pytest.mark.parametrize('blu_panel, blu_main, main, expected', [
    ({'Sleeves_Red': 'own'}, None, 'hands', 'own'),
    ({'Sleeves_Red': material_plan.EXTRA_TEX_USE_MAIN}, None, 'hands', 'vm_sleeves_red'),
    (None, 'main', 'sleeves_red', 'main'),
    (None, 'main', 'hands', None),
])
def test_blue_sleeves_take_their_own_card(monkeypatch, tmp_path, blu_panel, blu_main,
                                          main, expected):
    """Синие рукава рук теряли картинку, если рукава не главный материал"""
    files = {}
    for name in ('own', 'main', 'red'):
        files[name] = str(tmp_path / f'{name}.png')
        open(files[name], 'wb').close()
    monkeypatch.setattr(material_plan, '_shoulder_candidates',
                        lambda *a: (None, ['sleeves_red']))
    monkeypatch.setattr(material_plan, '_rename_in_qc_and_smds', lambda *a: None)
    monkeypatch.setattr(material_plan, '_team_promotions', lambda *a: ({}, []))
    iso, _ = material_plan.apply_shoulder_isolation(
        None, 'soldier_hands', 'x.qc', 'soldier_hands', {}, main, None,
        files.get(blu_main), {'sleeves_red': files['red']},
        {k: files.get(v, v) for k, v in (blu_panel or {}).items()}, False)
    assert iso == [('vm_sleeves_red', 'sleeves_red', files['red']),
                   ('vm_sleeves_blue', 'sleeves_blue', files.get(expected, expected))]


def test_blue_sleeves_alone_leave_the_red_ones_in_the_game(monkeypatch, tmp_path):
    blue = tmp_path / 'blue.png'
    blue.write_bytes(b'')
    monkeypatch.setattr(material_plan, '_shoulder_candidates',
                        lambda *a: (None, ['sleeves_red']))
    monkeypatch.setattr(material_plan, '_rename_in_qc_and_smds', lambda *a: None)
    monkeypatch.setattr(material_plan, '_team_promotions', lambda *a: ({}, []))
    iso, _ = material_plan.apply_shoulder_isolation(
        None, 'soldier_hands', 'x.qc', 'soldier_hands', {}, 'hands', None, None,
        {}, {'sleeves_red': str(blue)}, False)
    assert iso == [('vm_sleeves_red', 'sleeves_red', None),
                   ('vm_sleeves_blue', 'sleeves_blue', str(blue))]


def test_untouched_sleeves_keep_the_game_material(monkeypatch):
    """Правка одних кистей оставляла рукава без VMT - фиолетовыми"""
    monkeypatch.setattr(material_plan, '_shoulder_candidates',
                        lambda *a: (None, ['medic_red']))
    rows = [['medic_red', 'medic_hands_red'], ['medic_blue', 'medic_hands_blue']]
    plan = lambda mode: material_plan._untouched_sleeves(
        None, mode, 'x.qc', 'medic_hands', {'all_rows': rows})
    assert plan('medic_hands') == ['medic_red', 'medic_blue']
    assert plan('medic_c_bonesaw') == []


def test_meshes_left_next_to_an_own_model_keep_their_materials(tmp_path):
    """Гильза сигнального пистолета - отдельный меш: со своей моделью пистолета
    она оставалась без материала, фиолетово-чёрной"""
    row = "  0 0 0 0 0 0 1 0 0 1 0 1"
    for name, materials in (("body", ["mine", "shared"]), ("shell", ["c_shell", "Shared"])):
        (tmp_path / f"{name}.smd").write_text(
            "\n".join(["version 1", "triangles", *(x for m in materials for x in (m, row, row, row)), "end", ""]),
            encoding="utf-8")
    qc = tmp_path / "gun.qc"
    qc.write_text('$modelname "gun.mdl"\n$bodygroup "gun"\n{\n\tstudio "body.smd"\n}\n'
                  '$bodygroup "shell"\n{\n\tblank\n\tstudio "shell.smd"\n}\n', encoding="utf-8")
    ctx = type("Ctx", (), {"decompile_dir": tmp_path})
    assert material_plan._other_meshes(ctx, str(qc), "gun") == ["c_shell"]


def test_blue_robot_hand_is_paired_with_the_red_hand_not_the_sleeve(monkeypatch):
    """Строка рук сужена до кисти: по номеру столбца ей доставался рукав, и
    правка VMT с выбором «Как красная» до синей кисти не доходили"""
    from types import SimpleNamespace
    from src.services.texture_build import blu_rows
    rows = {'red_row': ['engineer_red', 'engineer_handL', 'engineer_mech_hand'],
            'blu_row': ['engineer_blue', 'engineer_handL', 'engineer_mech_hand_blue']}
    seen = []
    monkeypatch.setattr(blu_rows, '_team_column', lambda blu, red, *a: seen.append((blu, red)))
    monkeypatch.setattr(blu_rows, '_shared_column', lambda *a: None)
    slots = SimpleNamespace(vtf_output_path=Path('.'))

    def build(blu_row):
        seen.clear()
        blu_rows.build_blu_row_textures(blu_row, rows, 'engineer_mech_hand', 'engineer_mech_hand.vtf',
                                        None, slots, None, None, 'k', None, {})
        return list(seen)

    hand = ('engineer_mech_hand_blue', 'engineer_mech_hand')
    assert build(['engineer_mech_hand_blue']) == [hand]
    assert build(rows['blu_row']) == [('engineer_blue', 'engineer_red'), hand]
