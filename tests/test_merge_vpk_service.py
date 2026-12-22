"""Слияние модов: чей файл побеждает и что остаётся на диске при сбое"""

import pytest
import vpk

from src.services import vpk_cache, vpk_writer
from src.services.merge_vpk_service import MergeVPKService

merge = MergeVPKService.merge_vpk_files


@pytest.fixture(autouse=True)
def fresh_cache():
    vpk_cache.clear_vpk_cache()
    yield
    vpk_cache.clear_vpk_cache()


def _mod(path, files):
    vpk_writer.write(path, [(n, lambda d=d: d) for n, d in files.items()])
    return path


def _files(path):
    pak = vpk.open(str(path))
    return {p: pak[p].read() for p in pak}


def test_nothing_chosen(tmp_path):
    ok, message = merge([], "out.vpk", str(tmp_path))
    assert not ok and message


def test_missing_mod_is_named(tmp_path):
    ok, message = merge([tmp_path / "missing.vpk"], "out.vpk", str(tmp_path))
    assert not ok and "missing.vpk" in message


def test_the_mod_above_keeps_the_common_file(tmp_path):
    first = _mod(tmp_path / "a.vpk", {"models/x.mdl": b"first", "a.txt": b"a"})
    second = _mod(tmp_path / "b.vpk", {"Models/X.mdl": b"second", "b.txt": b"b"})
    ok, message = merge([first, second], "out.vpk", str(tmp_path / "made"))
    assert ok and "out.vpk" in message
    assert _files(tmp_path / "made" / "out.vpk") == {
        "models/x.mdl": b"first", "a.txt": b"a", "b.txt": b"b"}


def test_paths_are_lower_case_as_vpk_exe_writes_them(tmp_path):
    mod = _mod(tmp_path / "a.vpk", {"Materials/Foo/Bar.VMT": b"x"})
    assert merge([mod], "out.vpk", str(tmp_path / "made"))[0]
    assert _files(tmp_path / "made" / "out.vpk") == {"materials/foo/bar.vmt": b"x"}


def test_result_may_replace_one_of_the_sources(tmp_path):
    first = _mod(tmp_path / "a.vpk", {"a.txt": b"a"})
    second = _mod(tmp_path / "b.vpk", {"b.txt": b"b"})
    assert merge([first, second], "a.vpk", str(tmp_path))[0]
    assert _files(first) == {"a.txt": b"a", "b.txt": b"b"}


def test_unsafe_paths_are_left_out(tmp_path):
    bad = _mod(tmp_path / "bad.vpk", {"../../evil.txt": b"x", "c:/evil.txt": b"x", "ok.txt": b"y"})
    assert merge([bad], "out.vpk", str(tmp_path / "made"))[0]
    assert list(_files(tmp_path / "made" / "out.vpk")) == ["ok.txt"]


@pytest.mark.parametrize("spoil", [
    lambda raw: raw[:-60],
    lambda raw: b"not a vpk",
])
def test_broken_mod_is_named_and_the_old_result_stays(tmp_path, spoil):
    good = _mod(tmp_path / "good.vpk", {"a.txt": b"a"})
    bad = _mod(tmp_path / "bad.vpk", {"b.txt": b"b" * 100})
    bad.write_bytes(spoil(bad.read_bytes()))
    made = tmp_path / "made"
    made.mkdir()
    (made / "out.vpk").write_bytes(b"previous")
    ok, message = merge([good, bad], "out.vpk", str(made))
    assert not ok and "bad.vpk" in message
    assert (made / "out.vpk").read_bytes() == b"previous"
    assert [p.name for p in made.iterdir()] == ["out.vpk"]


def test_cancel_in_the_middle_leaves_nothing(tmp_path):
    source = _mod(tmp_path / "a.vpk", {f"{n}.txt": b"x" for n in range(5)})
    asked = iter([False, False, False, True])
    ok, message = merge([source], "out.vpk", str(tmp_path / "made"), language="ru",
                        should_cancel=lambda: next(asked))
    assert not ok and "отменено" in message
    assert not list((tmp_path / "made").iterdir())


def test_old_materials_get_the_key_order_of_new_builds(tmp_path):
    old = b'"VertexLitGeneric"\r\n{\r\n\t"$tf2sg_glow" "0"\r\n}\r\n'
    mod = _mod(tmp_path / "a.vpk", {"materials/a.vmt": old, "materials/b.vmt": b"plain"})
    assert merge([mod], "out.vpk", str(tmp_path / "made"))[0]
    made = _files(tmp_path / "made" / "out.vpk")
    assert made["materials/a.vmt"].index(b"$tf2sg_first") < made["materials/a.vmt"].index(b"$tf2sg_glow")
    assert made["materials/b.vmt"] == b"plain"
