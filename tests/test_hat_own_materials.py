"""Своя модель шапки «со своими материалами» одинакова у классов, команд и стилей"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.services import hat_style_build, qc_skin_parser
from src.services import vpk_model_pipeline as pipeline
from src.shared.constants import Team

GAME_QC = """$modelname "items/hat_{0}.mdl"
$body body "hat_ref.smd"
$cdmaterials "models/items/{0}"
$texturegroup "skinfamilies"
{{
\t{{ "hat" "hat_lens" }}
\t{{ "hat_blue" "hat_lens" }}
}}
"""
MAIN_QC = '$modelname "items/hat_a.mdl"\n$cdmaterials "console\\x\\models/items/a/"\n$cdmaterials ""\n'


def smd(path, *materials):
    corner = "0 {} {} 0 0 0 1 0 0\n"
    path.write_text('version 1\nnodes\n0 "bip_head" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
                    "triangles\n" + "".join(
                        f"{m}\n" + corner.format(0, 0) + corner.format(1, 0) + corner.format(0, 1)
                        for m in materials) + "end\n", encoding="utf-8")
    return str(path)


def decompile(key, _vpk, _candidates, target):
    folder = Path(target)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.qc").write_text(GAME_QC.format(key[-1]), encoding="utf-8")
    smd(folder / "hat_ref.smd", "hat", "hat_lens")
    return str(folder / f"{key}.qc")


def test_every_class_wears_the_same_table_and_folders(tmp_path):
    """Игровая строка BLU вернула бы синим игровую картинку, а в папке своего
    класса (Кепка Эллиса) картинок мода нет"""
    main = tmp_path / "hat_a.qc"
    main.write_text(MAIN_QC, encoding="utf-8")
    ctx = SimpleNamespace(temp_dir=tmp_path, vpkroot_dir=tmp_path / "root", warn=print)
    with patch.object(pipeline.mds, "decompile_into", side_effect=decompile), \
            patch.object(pipeline.ModelBuildService, "compile"), \
            patch.object(pipeline.ModelService, "copy_compiled_models_to_vpkroot"):
        qc, folders = pipeline.VpkModelPipeline._class_hat_model(
            ctx, "models/items/hat_b.mdl", "b", smd(tmp_path / "own.smd", "hat", "strap"), True,
            "misc", "studiomdl", "tf", "console\\x", None, str(main), (), None)
    text = Path(qc).read_text(encoding="utf-8")
    assert qc_skin_parser.parse_texturegroup_rows(qc) == [["hat", "strap"]]
    assert "items/b" not in text and 'items/a/"' in text and '$cdmaterials ""' in text
    assert folders == []


def test_style_writes_pictures_for_the_materials_of_the_mesh(tmp_path):
    warned, written = [], {}
    ctx = SimpleNamespace(temp_dir=tmp_path, vpkroot_dir=tmp_path / "root", game_textures={},
                          warn=warned.append, cancelled=lambda: False)
    picture = tmp_path / "strap.png"
    picture.write_bytes(b"x")

    def render(name, img, folder, *_a):
        written[name] = Path(img).name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.vmt").write_text("")
        return True
    entry = {"mdl_paths": ["models/items/hat_b.mdl"], "keep_materials": True,
             "replace_smd": smd(tmp_path / "own.smd", "body", "strap", "gem"),
             "image_path": str(picture), "textures": {Team.RED: {"strap": str(picture)}}}
    with patch.object(pipeline.mds, "decompile_into", side_effect=decompile), \
            patch.object(pipeline.TF2VPKExtractService, "check_mdl_exists", return_value=True), \
            patch.object(pipeline.ModelBuildService, "compile"), \
            patch.object(pipeline.ModelService, "copy_compiled_models_to_vpkroot"), \
            patch.object(pipeline.VpkModelPipeline, "keep_untouched_materials", return_value=[]), \
            patch.object(hat_style_build.panel_extras, "render_extra_texture", side_effect=render):
        hat_style_build.build_extra_styles(
            ctx, [entry], "misc", "studiomdl", "tf", "ru", lambda *a: None, (64, 64), "DXT5",
            [], {}, Path("base.vmt"))
    assert set(written) == {"body", "strap"}
    assert warned == ["У материала gem нет картинки: в игре он будет фиолетовым"]
