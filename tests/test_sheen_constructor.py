"""Слои и отделка конструктора блеска, обмен узорами и библиотека"""

import base64
import json
import zlib

import numpy as np
import pytest
from PIL import Image

from src.services import sheen_builder as sb
from src.services import sheen_library, sheen_share
from src.services.sheen_layers import KINDS, SECTIONS, fields

ASPECT = 3.0
#: Поля, что видны только вместе с другими
WITH = {"bounce": {"repeat": 2}, "wobble_n": {"wobble": 0.2}, "gangle": {"fill": "space"},
        "turns": {"fill": "flow"}, "stops": {"fill": "space"}}
OTHER = {"color": "#ff0000", "stops": [[0, "#00ff00"], [1, "#0000ff"]], "gangle": 90, "turns": 3}


def _frames(*layers, **finish):
    # Узор «Как в игре» читает VPK игры, остальным она не нужна
    return np.stack(sb.render({"layers": list(layers), "quality": "low", "finish": finish}, 24, ASPECT))


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr("src.services.work_store.WORK_DIR", tmp_path)
    return tmp_path


@pytest.mark.parametrize("kind", [k for k in KINDS if k not in ("game", "image")])
def test_every_kind_draws(kind) -> None:
    pics = _frames({**sb.new_layer(kind), "on": True})
    assert pics[..., :3].max() > 60, "слой ничего не рисует"
    assert pics[0].max(initial=0) == 0 or pics[0][..., :3].max() == 0, "кадр 0 игра не рисует"
    assert KINDS[kind].section in SECTIONS
    assert set(KINDS[kind].main) <= {f[0] for f in KINDS[kind].fields}


@pytest.mark.parametrize("field", [f for f in fields.COMMON if f[0] not in ("power", "blend")], ids=lambda f: f[0])
def test_every_common_field_changes_the_picture(field) -> None:
    key, view, default, lo, hi, *_ = field
    base = {**sb.new_layer("rings"), "at_x": 0.3, "at_y": 0.4, **WITH.get(key, {})}
    other = OTHER.get(key) or (next(c for c in lo if c not in (base[key], "image")) if view == "choice"
                               else hi if default != hi else lo)
    assert not np.array_equal(_frames(base), _frames({**base, key: other})), key


@pytest.mark.parametrize("field", fields.FINISH, ids=lambda f: f[0])
def test_every_finish_field_changes_the_picture(field) -> None:
    key, view, default, lo, hi, *_ = field
    layer = {**sb.new_layer("stripe"), "start": 0.1, "end": 0.7, "power": 0.6}
    other = next(c for c in lo if c != default) if view == "choice" else hi
    assert not np.array_equal(_frames(layer), _frames(layer, **{key: other})), key


def test_blend_modes_differ_and_shape_modes_only_cut() -> None:
    # У белых слоёв «поверх» и «осветлить» совпадают по формуле
    top = {**sb.new_layer("rays"), "color": "#ff8040", "power": 0.8}
    under = {**sb.new_layer("fill"), "color": "#60a0ff", "power": 0.5}
    modes = next(f for f in fields.COMMON if f[0] == "blend")[3]
    seen = {mode: _frames({**top, "blend": mode}, under)[..., :3] for mode in modes}
    plain = _frames(under)[..., :3]
    assert len({v.tobytes() for v in seen.values()}) == len(seen)
    assert (seen["mask"] <= plain).all() and (seen["cut"] <= plain).all()


def test_code_carries_pictures_to_another_computer(tmp_path, library) -> None:
    pic = tmp_path / "a.png"
    Image.new("RGB", (12, 6), (255, 128, 0)).save(pic)
    spec = {"layers": [{**sb.new_layer("image"), "image": str(pic)}, sb.new_layer("fire")],
            "finish": {"bloom": 0.5}}
    code = sheen_share.pack(spec, "Мой", 3)
    pic.unlink()
    got = sheen_share.unpack("  " + code[:40] + "\n" + code[40:])
    assert (got["name"], got["length"], got["spec"]["finish"]["bloom"]) == ("Мой", 3.0, 0.5)
    with Image.open(got["spec"]["layers"][0]["image"]) as img:
        assert img.size == (12, 6)
    assert [x["type"] for x in got["spec"]["layers"]] == ["image", "fire"]


def _code(data) -> str:
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return sheen_share.PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode()


FOREIGN = {
    "пусто": lambda: "", "одна метка": lambda: "TF2SHEEN1.", "не base64": lambda: "TF2SHEEN1.!!!!",
    "просто текст": lambda: "просто текст", "не zlib": lambda: sheen_share.PREFIX + "QUJD",
    "не json": lambda: _code(b"[1, 2"), "список": lambda: _code([1, 2]), "строка": lambda: _code("x"),
    "длина словом": lambda: _code({"spec": [], "length": "много"}),
    "глубокий": lambda: _code(b"[" * 200_000), "бомба": lambda: _code(b"0" * (sheen_share._MAX_JSON + 10)),
}


@pytest.mark.parametrize("name", FOREIGN)
def test_foreign_code_is_refused_quietly(name) -> None:
    with pytest.raises(ValueError):
        sheen_share.unpack(FOREIGN[name]())


def test_foreign_pattern_cannot_name_files_here(tmp_path) -> None:
    secret = tmp_path / "secret.png"
    Image.new("RGB", (4, 4)).save(secret)
    layer = sb.new_layer("image")
    for name, body in [(str(secret), ""), ("../../x.png", ""), ("0123456789abcdef.png", "bm90IGFuIGltYWdl")]:
        got = sheen_share.unpack(_code({"spec": {"layers": [{**layer, "image": name}]}, "images": {name: body}}))
        assert got["spec"]["layers"][0]["image"] == ""


@pytest.mark.parametrize("name, safe", [
    ("a/b:c", "a_b_c.gif"), ("..\\..\\x", "_.._x.gif"), ("CON", "_CON.gif"), ("  ", "sheen.gif")])
def test_export_name_stays_in_the_folder(name, safe) -> None:
    assert sheen_share.file_name(name, ".gif") == safe


def test_export_does_not_overwrite(tmp_path) -> None:
    (tmp_path / "a.gif").write_bytes(b"1")
    assert sheen_share.free_path(tmp_path, "a.gif").name == "a (2).gif"


def test_library_rename_favourite_and_copy(library) -> None:
    first = sheen_library.save("", "Б", {"layers": [sb.new_layer("fire")]}, 2)
    second = sheen_library.save("", "А", {"layers": [sb.new_layer("water")]}, 4)
    assert [p["name"] for p in sheen_library.list_patterns()] == ["А", "Б"]
    assert sheen_library.update(first, None, True) and sheen_library.update(second, "Я", None)
    assert [(p["name"], p["fav"]) for p in sheen_library.list_patterns()] == [("Б", True), ("Я", False)]
    # Правка узора избранное не снимает
    sheen_library.save(first, "Б", {"layers": [sb.new_layer("rays")]}, 2)
    assert sheen_library.list_patterns()[0]["fav"]
    copy = sheen_library.duplicate(second, "Я 2")
    assert sheen_library.load(copy)["length"] == 4 and copy != second
    assert not sheen_library.update("../x", "a", None) and not sheen_library.duplicate("нет", "a")


def test_thumbs_are_shared_by_all_weapons(tmp_path, monkeypatch) -> None:
    """Плитка у любого оружия одна: под новое картинки не перерисовываются"""
    from src.app.sheen_editor import SheenEditor
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    editor = SheenEditor(None)
    made = []
    for aspect in (1.5, 6.0):
        monkeypatch.setattr(editor, "_sheen_aspect", lambda a=aspect: (a, True))
        made.append(editor.sheen_spec_thumbs([{"layers": [{"type": "stripe"}]}])["thumbs"])
    assert made[0][0] and made[0] == made[1]
    assert len(list(tmp_path.rglob("*.png"))) == 1
