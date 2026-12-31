"""
Уход от предмета (смена раздела) гасит всё, что собиралось для него

Оставшийся воркер сцены досчитывал вид от первого лица и присылал его уже в
чужой раздел: оружие висело в кадре над каталогом шапок
"""

from unittest.mock import Mock, patch

import pytest

from src.app.session import AppSession


def test_stop_preview_stops_model_and_scene_workers():
    session = AppSession.__new__(AppSession)
    workers = ("controller", "skins", "vpk_mod", "skybox", "viewmodel", "taunt", "death")
    for name in (*workers, "decor", "charms"):
        setattr(session, name, Mock())

    assert session.stop_preview() == {"stopped": True}

    for name in workers:
        getattr(session, name).stop.assert_called_once_with()
    session.decor.forget.assert_called_once_with()
    session.charms.forget.assert_called_once_with()


def _open_sky(session, _tmp_path):
    session.load_skybox("sky_upward")


def _open_mod(session, tmp_path):
    path = tmp_path / "mod.vpk"
    path.write_bytes(b"not a vpk")
    assert session.load_vpk_mod(str(path))["started"]


@pytest.mark.parametrize("open_item", (_open_sky, _open_mod))
def test_sky_and_mod_leave_the_last_hat_behind(open_item, tmp_path):
    session = AppSession()
    session._hat_key, session._hat_style, session._hat_id = "hat.mdl", 1, "77"
    session._hat_styles = {0: {"edits": {}, "models": {"": "hat.mdl"}}}
    session._hat_models = {"scout": "hat.mdl"}
    session._bodygroups, session._after_model = {"bottle": 1}, [Mock()]
    session.death._worker = worker = Mock()

    with patch.object(session, "tf2_paths", return_value={
            "root": "C:/tf2", "misc_vpk": "m", "textures_vpk": "t"}), \
            patch.object(session.skybox, "load"), patch.object(session.vpk_mod, "load"), \
            patch.object(session.works, "load"):
        open_item(session, tmp_path)

    worker.cancel.assert_called_once_with()
    item = session._item_id()
    assert session._style_snapshots() == {}
    assert (item["per_class"], item["style"], item["hat_id"]) == ({}, 0, "")
    assert item["key"] != "hat.mdl"
    assert (session._bodygroups, session._after_model) == ({}, [])


def test_edits_of_a_mod_do_not_stay_on_the_item_opened_before_it(tmp_path):
    session = AppSession()
    gun = ("c_scattergun", "scout_c_scattergun")
    session.preview.begin_item(*gun)
    with patch.object(session, "tf2_paths", return_value={
            "root": "C:/tf2", "misc_vpk": "m", "textures_vpk": "t"}), \
            patch.object(session.vpk_mod, "load"), patch.object(session.works, "load"):
        _open_mod(session, tmp_path)
    session.preview.textures.textures.setdefault("red", {})["mod_material"] = "mod.png"

    assert not session.preview.can_force_team()
    session.preview.begin_item(*gun)
    assert not session.preview.has_user_edits()
