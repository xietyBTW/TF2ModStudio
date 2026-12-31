"""Карточки брелков: номера, правки при копировании и снятии, развёртка для них"""

import threading
from types import SimpleNamespace

import numpy as np
import pytest

from src.domain.preview import part_specs, side_cards
from src.domain.preview.session import PreviewSession
from src.services import mesh_parts_service
from src.services.charms import meshes, model, pose, rig, viewer
from src.shared.constants import Team

_LINKS = [("b", 1.0)]


def _meshes():
    def at(z):
        world = np.eye(4)
        world[2, 3] = z
        return world

    for shape in ("cube", "octa", "star"):
        mesh = meshes.Mesh()
        meshes.pendant(mesh, "a", np.eye(4), 0.0, shape, 1.0, _LINKS)
        yield shape, mesh
    for name, draw in (("chain", lambda m: meshes.chain(m, "a", [at(0)], ["b"], [1.0])),
                       ("ring", lambda m: meshes.ring(m, "a", np.eye(4), "b", 1.0)),
                       ("cord", lambda m: meshes.cord(m, "a", [at(i) for i in range(4)], list("abcd"), at(4)))):
        mesh = meshes.Mesh()
        draw(mesh)
        yield name, mesh


@pytest.mark.parametrize("name, mesh", _meshes())
def test_picture_lies_outside_and_unmirrored(name, mesh):
    assert mesh.triangles
    for _material, verts in mesh.triangles:
        p, n, uv = (np.array([v[k] for v in verts], float) for k in range(3))
        face, (a, b) = np.cross(p[1] - p[0], p[2] - p[0]), uv[1:] - uv[0]
        if np.linalg.norm(face) > 1e-9:
            assert face @ n.sum(0) > 0 and a[0] * b[1] - a[1] * b[0] > 0


def test_ids_are_given_once_and_stay():
    raw = [model.Charm(anchor=(0, 0, k)).to_dict() for k in (1, 1, 2)]
    first = model.load_all(raw)
    assert len({c.id for c in first}) == 3
    assert model.load_all(raw) == first == model.load_all([c.to_dict() for c in first])


@pytest.mark.parametrize("material", ["gem", "Gem Red", "Gem", "flag_blue", "очень длинное имя", "x" * 90])
def test_card_name_is_plain_and_given_back_by_its_tail(material):
    charm = model.Charm(anchor=(0, 0, 0), id="00000a", pendant="model", model="own:1")
    card = charm.pendant_card(material)
    assert card.isascii() and len(card) < 80 and card.startswith(charm.cards[1])
    assert charm.pendant_card(card[len(charm.cards[1]):]) == card
    assert charm.pendant_card("other") != card and not card.endswith("_blue")
    assert charm.pendant_card("Gem") != charm.pendant_card("gem")


def test_garland_and_charm_cards_live_together():
    p = PreviewSession()
    side_cards.show(p, side_cards.is_garland, ["deco:x/bulb"], {"deco:x/bulb": "r"}, {"deco:x/bulb": "b"})
    side_cards.show(p, side_cards.is_charm, ["tf2sg_charm_a_cube"], {"tf2sg_charm_a_cube": "c"}, {})
    side_cards.show(p, side_cards.is_garland, [], {}, {})
    assert p.decor_cards == ["tf2sg_charm_a_cube"]
    assert p.textures.decor_stock[Team.RED] == {"tf2sg_charm_a_cube": "c"}


def test_edits_are_copied_with_the_charm_and_go_with_it():
    p = PreviewSession()
    p.textures.textures[Team.RED]["tf2sg_charm_a_cube"] = "own.png"
    p.vmt.texts["tf2sg_charm_a_cube"] = "vmt"
    side_cards.copy_edits(p, "tf2sg_charm_a_", "tf2sg_charm_b_")
    side_cards.forget(p, side_cards.is_charm, ("tf2sg_charm_b_",))
    assert p.vmt.texts == {"tf2sg_charm_b_cube": "vmt"}
    assert list(p.textures.textures[Team.RED]) == ["tf2sg_charm_b_cube"]


def test_brush_counts_the_same_triangles_as_the_viewer(tmp_path):
    charm = model.Charm(anchor=(0, 0, 0), length=4.0, id="00000a")
    mount = rig.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))
    built = rig.build([charm], [mount])
    viewer.write_obj(built, str(tmp_path / "c.obj"))
    parts = mesh_parts_service.load(str(tmp_path / "c.obj"))
    index = {b.name: i for i, b in enumerate(built.bones)}
    shown = [*viewer._meshes(built.mesh.triangles, index, viewer._part_ranges(built)),
             *viewer._meshes(built.parts[0].mesh.triangles, index)]
    assert {m["material"]: len(m["position"]) // 9 for m in shown} == {
        card: len(parts.uv[card]) for card in built.cards}


def test_team_pictures_give_a_figure_its_blue_material():
    charm = model.Charm(anchor=(0, 0, 0), id="00000a")
    mount = rig.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))
    built = rig.build([charm], [mount], apart={charm.pendant_card()})
    assert built.blue == {charm.pendant_card(): charm.pendant_card() + "_blue"}
    assert sorted(built.cards) == sorted([charm.hanger_card, charm.pendant_card()])


def _painted(tmp_path):
    """Работа с брелком, у которого своя картинка и мазки одни на обе команды"""
    p, card = PreviewSession(), "tf2sg_charm_00000a_cube"
    for name in ("red", "blu"):
        (tmp_path / f"{name}.png").write_bytes(b"x")
    side_cards.restock(p, side_cards.is_charm, [card], {card: "stock"}, {card: "stock"})
    p.textures.set_texture(card, str(tmp_path / "red.png"))
    p.part_bases[card] = p.part_colors[card] = {"1": "#ff0000"}
    return p, card


def _restock(p, card):
    side_cards.restock(p, side_cards.is_charm, [card], {card: "stock"}, {card: "stock"})


def test_team_edits_of_a_charm_outlive_its_rebuild(tmp_path):
    p, card = _painted(tmp_path)
    red, blu = str(tmp_path / "red.png"), str(tmp_path / "blu.png")
    p.set_force_team()
    blue = part_specs.slot_key(card, blu=True)
    # Игровой синей у брелка нет, и картинка остаётся у обеих
    assert side_cards.pictures(p, [card]) == {card: {Team.RED: red, Team.BLU: red}} and blue in p.part_bases
    p.textures.active_team = Team.BLU
    p.textures.set_texture(card, blu)
    p.part_colors[blue] = {"1": "#0000ff"}
    _restock(p, card)
    assert side_cards.pictures(p, [card]) == {card: {Team.RED: red, Team.BLU: blu}}
    assert p.part_colors == {card: {"1": "#ff0000"}, blue: {"1": "#0000ff"}}
    p.set_force_team(False)
    assert side_cards.pictures(p, [card]) == {card: {Team.RED: red, Team.BLU: red}} and blue not in p.part_bases


def test_red_picture_does_not_reach_blue_before_the_scene_is_ready(tmp_path):
    p, card = PreviewSession(), "tf2sg_charm_00000a_m1_hat"
    (tmp_path / "red.png").write_bytes(b"x")
    p.textures.textures[Team.RED][card] = str(tmp_path / "red.png")
    assert side_cards.pictures(p, [card]) == {card: {Team.RED: str(tmp_path / "red.png")}}


def test_late_background_save_leaves_another_item_alone(monkeypatch):
    from src.app import works_editor

    saved = []
    monkeypatch.setattr(works_editor.work_keeper, "is_enabled", lambda: True)
    monkeypatch.setattr(works_editor.work_keeper, "save", lambda *a, **k: saved.append(a[1]) or True)
    monkeypatch.setattr(works_editor.work_store, "holds_edits", lambda key: False)
    host = SimpleNamespace(_lock=threading.Lock(), _item_turn=2, preview=None, _work_key=lambda: "new",
                           _style_snapshots=dict, _item_id=dict)
    works = works_editor.WorksEditor(host)
    works._mend = list
    works.autosave(1)
    assert not saved
    works.autosave(2)
    works.autosave()
    assert saved == ["new", "new"]


def test_old_work_pictures_move_to_the_cards():
    from src.app.charms_editor import CharmsEditor

    p = PreviewSession()
    p.charms = [{**model.Charm(anchor=(0, 0, 0), pendant="model", model="own:1").to_dict(),
                 "textures": {"gem": "a.png"}}]
    editor = CharmsEditor(SimpleNamespace(preview=p))
    (item,) = editor._items()
    card = model.from_dict(item).pendant_card("gem")
    assert item["textures"] == {} and p.textures.textures[Team.RED][card] == "a.png"
    assert editor._items() == [item]
