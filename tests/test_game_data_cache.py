"""Разбор файлов игры: запас на диске, каталог VPK из памяти, скобки items_game"""

import json
import struct

import pytest
import vpk

from src.data.items_game_kv import skip_to_close_brace
from src.services import game_data_cache, preview_disk_cache, vpk_cache


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    monkeypatch.setattr(preview_disk_cache, "DIR", folder)
    return folder


def test_built_once_until_source_or_code_changes(tmp_path, cache_dir, monkeypatch):
    source = tmp_path / "items.txt"
    source.write_text("a")
    built = []

    def ask():
        return game_data_cache.remembered(
            "t", [source], lambda: built.append(1) or {"n": len(built)})

    assert ask() == ask() == {"n": 1}
    source.write_text("bb")
    assert ask() == {"n": 2}
    monkeypatch.setattr(game_data_cache, "_code_stamp", lambda: "new code")
    assert ask() == {"n": 3}


def test_empty_and_refused_results_are_not_stored(cache_dir):
    game_data_cache.remembered("t", [], list)
    game_data_cache.remembered("t", [], lambda: [1], keep=lambda: False)
    assert not [p for p in cache_dir.rglob("*") if p.is_file()]


def test_broken_record_is_rebuilt(cache_dir):
    game_data_cache.remembered("t", [], lambda: [1])
    record = next(p for p in cache_dir.rglob("*") if p.is_file())
    record.write_bytes(b"[1")
    assert game_data_cache.remembered("t", [], lambda: [2]) == [2]
    assert json.loads(record.read_bytes()) == [2]


def test_vpk_index_same_as_library(tmp_path):
    source = tmp_path / "src"
    for rel in ("root.txt", "materials/a.vmt", "materials/deep/b.vmt", "models/c.mdl"):
        path = source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(rel.encode() * 5)
    packed = str(tmp_path / "mod.vpk")
    vpk.new(str(source)).save(packed)
    library = vpk.open(packed)
    library.read_index()
    ours = vpk.open(packed)
    vpk_cache._read_index(ours)
    assert ours.tree == library.tree and len(ours.tree) == 4
    assert ours["materials/a.vmt"].read() == b"materials/a.vmt" * 5


def test_vpk_index_preload_and_archives():
    entry = struct.pack("<IHHIIH", 7, 3, 2, 40, 50, 0xffff) + b"abc"
    data = b"vmt\0 \0one\0" + entry + b"\0\0\0"
    assert vpk_cache._parse_tree(data, 1000) == {"one.vmt": (b"abc", 7, 3, 2, 40, 50)}
    with pytest.raises((ValueError, struct.error)):
        vpk_cache._parse_tree(data[:20], 1000)


@pytest.mark.parametrize("text, end", [
    ('{ "a" "1" } tail', 11),
    ('{ "a" { "b" "}" } } tail', 19),
    ('{ // }\n } tail', 9),
    ('{ "q\\"}" } tail', 10),
    ('{ a/b } tail', 7),
])
def test_close_brace(text, end):
    assert skip_to_close_brace(text, 0) == end


@pytest.mark.parametrize("text", ['{', '{ "a', '{ { }', '{ // }'])
def test_unclosed_block_goes_to_the_end(text):
    assert skip_to_close_brace(text, 0) == len(text)
