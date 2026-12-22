"""Архив без vpk.exe обязан читаться как его собственный"""

import hashlib
import struct

import vpk

from src.services import vpk_cache, vpk_writer

FILES = {
    "materials/models/a.vmt": b"text",
    "materials/models/a.vtf": bytes(range(256)) * 40,
    "materials/models/b.vtf": b"",
    "models/weapons/c_models/c_bat/c_bat.dx80.vtx": b"vtx",
    "readme": b"no extension",
    "info.txt": "кириллица".encode(),
}


def _made(tmp_path, files=FILES):
    path = tmp_path / "mod.vpk"
    assert vpk_writer.write(path, [(n, lambda d=d: d) for n, d in files.items()]) == len(files)
    return path


def _name(path):
    """Файл без расширения формат хранит с пробелом вместо него"""
    return path.removesuffix(". ")


def test_library_and_own_reader_see_the_same_files(tmp_path):
    path = _made(tmp_path)
    pak = vpk.open(str(path))
    assert {_name(p): pak[p].read() for p in pak} == FILES
    assert all(pak[p].verify() for p in pak)
    vpk_cache.clear_vpk_cache()
    ours = vpk_cache.open_vpk_cached(str(path))
    assert {_name(p): ours[p].read() for p in ours} == FILES


def test_header_and_checksums_follow_the_format(tmp_path):
    raw = _made(tmp_path).read_bytes()
    sig, version, tree, data, archive_md5, other_md5, sign = struct.unpack_from("<7I", raw)
    assert (sig, version, archive_md5, other_md5, sign) == (0x55AA1234, 2, 0, 48, 0)
    assert data == sum(map(len, FILES.values()))
    assert len(raw) == 28 + tree + data + 48
    sums = raw[-48:]
    assert sums[:16] == hashlib.md5(raw[28:28 + tree]).digest()
    assert sums[16:32] == hashlib.md5(b"").digest()
    assert sums[32:] == hashlib.md5(raw[:-16]).digest()
