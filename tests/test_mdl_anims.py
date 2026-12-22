"""Анимации прямо из MDL: маленькая модель собирается здесь по байтам"""

import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.services import decompile_cache, mdl_anims, smd_pose
from src.services import model_decompile_service as mds
from src.services import weapon_anim_catalog as cat


def _model(block=0):
    """Две кости и анимация `idle` на три кадра с шагом куска в два кадра"""
    out = bytearray(408)
    strings = []

    def text(owner, field, value):
        strings.append((owner, field, value))

    def put(fmt, at, *values):
        struct.pack_into(fmt, out, at, *values)

    out[:4] = b"IDST"
    put("<i", 4, 48)
    bones = len(out)
    out.extend(bytes(2 * 216))
    for i, (name, parent, pos) in enumerate((("root", -1, (1, 2, 3)), ("hand", 0, (4, 5, 6)))):
        at = bones + i * 216
        text(at, 0, name)
        put("<i", at + 4, parent)
        put("<3f", at + 32, *pos)
        put("<3f", at + 32 + 40, 0.5, 0.5, 0.5)      # шаг смещения
        put("<3f", at + 32 + 52, 0.1, 0.1, 0.1)      # шаг угла
    anim = len(out)
    out.extend(bytes(100))
    text(anim, 4, "@idle")
    put("<f", anim + 8, 24.0)
    put("<i", anim + 16, 3)
    sections = len(out)
    out.extend(bytes(16))
    put("<2i", anim + 80, sections - anim, 2)
    for i, track in enumerate((
            # Кадры 0 и 1 записаны, во втором куске одно значение
            struct.pack("<BBh", 2, 2, 10) + struct.pack("<h", 20),
            struct.pack("<BBh", 1, 2, 30))):
        at = len(out)
        put("<2i", sections + i * 8, block, at - anim)
        # Кость 1, дорожка смещения (4): меняется только ось Y
        out.extend(struct.pack("<BBh3h", 1, 4, 0, 0, 6, 0) + track)
    seq = len(out)
    out.extend(bytes(212))
    text(seq, 4, "idle")
    text(seq, 8, "ACT_VM_IDLE")
    event = len(out)
    out.extend(bytes(80))
    put("<fii", event, 0.5, 0, 1 << 10)
    text(event, 76, "AE_WPN_HIDE")
    blend = len(out)
    out.extend(struct.pack("<h", 0))
    put("<i", seq + 12, 1)
    put("<4i", seq + 20, 1, 1, event - seq, 0)
    put("<2i", seq + 56, 1, blend - seq)
    put("<2i", 156, 2, bones)
    put("<4i", 180, 1, anim, 1, seq)
    for owner, field, value in strings:
        put("<i", owner + field, len(out) - owner)
        out.extend(value.encode() + b"\0")
    return bytes(out)


class MdlAnimsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_folder_reads_like_a_crowbar_one(self):
        mdl_anims.write_folder(_model(), "x_animations", str(self.root))
        sequence = cat.load(str(self.root)).by_activity["ACT_VM_IDLE"]
        self.assertEqual((sequence.name, sequence.fps, sequence.loop, sequence.hide_events),
                         ("idle", 24.0, True, ((1, True),)))
        self.assertFalse(Path(sequence.smd_path).exists())
        self.assertTrue(sequence.exists)
        self.assertEqual(smd_pose.parse_node_table(sequence.smd_path),
                         {0: ("root", -1), 1: ("hand", 0)})
        frames = smd_pose.parse_frames(sequence.smd_path)
        # 5 + 0.5 * (10, 20, 30); корень довёрнут на -90 градусов, как у Crowbar
        self.assertEqual([f[1][0] for f in frames],
                         [(4.0, 10.0, 6.0), (4.0, 15.0, 6.0), (4.0, 20.0, 6.0)])
        self.assertEqual(frames[0][0], ((2.0, -1.0, 3.0), (0.0, 0.0, -1.570796)))

    def test_unknown_sequence_does_not_exist(self):
        mdl_anims.write_folder(_model(), "x_animations", str(self.root))
        missing = cat.AnimSequence("no", str(self.root / "x_animations_anims" / "no.smd"))
        self.assertFalse(missing.exists)

    def test_unreadable_models_are_left_to_crowbar(self):
        for data in (b"", b"IDST" + bytes(50), _model()[:600], _model(block=1)):
            with self.assertRaises(mdl_anims.Unsupported):
                mdl_anims.MdlAnims(data)

    def test_quaternions_turn_into_smd_angles(self):
        angles = np.array([0.3, -0.7, 1.1])
        sx, sy, sz = np.sin(angles / 2)
        cx, cy, cz = np.cos(angles / 2)
        q = (sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
             cx * cy * sz - sx * sy * cz)
        packed = struct.pack("<3H", *(round(v * 32768) + 32768 for v in q[:2]),
                             round(q[2] * 16384) + 16384)
        np.testing.assert_allclose(mdl_anims._euler(mdl_anims._quat48(packed, 0)), angles,
                                   atol=3e-4)
        bits = sum((round(v * 1048576.5) + 1048576) << (21 * i) for i, v in enumerate(q))
        np.testing.assert_allclose(
            mdl_anims._euler(mdl_anims._quat64(struct.pack("<Q", bits), 0)), angles, atol=1e-5)


class UnpackTests(unittest.TestCase):
    """Кому достаётся модель: читателю анимаций или Crowbar"""

    def unpack(self, key, rel, data):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "misc.vpk").write_bytes(b"x")
        (root / "crowbar.exe").write_bytes(b"")
        crowbar = []

        def extract(_vpk, mdl_rel, target):
            path = Path(target) / Path(mdl_rel).name
            path.write_bytes(data)
            return [str(path)]

        def decompile(mdl, out, _exe):
            crowbar.append(Path(mdl).name)
            (Path(out) / "x.qc").write_text("$modelname x")

        with patch.object(decompile_cache, "_CACHE_DIR", root / "cache"), \
                patch.object(decompile_cache, "enforce_cache_limit", lambda *a: 0), \
                patch.object(mds.TF2Paths, "get_crowbar_path",
                             staticmethod(lambda: str(root / "crowbar.exe"))), \
                patch.object(mds, "_first_existing", lambda _vpk, cands, _stop: cands[0]), \
                patch.object(mds.TF2VPKExtractService, "extract_file_set", extract), \
                patch.object(mds.ModelBuildService, "decompile", decompile):
            got = mds.ensure_decompiled(key, str(root / "misc.vpk"), [rel])
            sequences = cat.load(got.directory)
        return crowbar, sequences

    def test_animation_models_do_without_crowbar(self):
        crowbar, catalog = self.unpack("__anims_x", "models/x_animations.mdl", _model())
        self.assertEqual(crowbar, [])
        self.assertIn("idle", catalog.by_name)

    def test_crowbar_takes_everything_else(self):
        for key, rel, data in (("__anims_x", "models/x_animations.mdl", b"broken"),
                               ("x_animations", "models/x_animations.mdl", _model()),
                               ("__prop_x", "models/x.mdl", _model())):
            self.assertEqual(len(self.unpack(key, rel, data)[0]), 1, (key, rel))


if __name__ == "__main__":
    unittest.main()
