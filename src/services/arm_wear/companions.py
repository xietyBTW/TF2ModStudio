"""Модели, где игра показывает руку класса, но не из модели рук

У часов шпиона и набора маскировки рука своя, с теми же костями и той же
перчаткой, а с Ганслингером у инженера другие обе. Одежда и голая кожа на модели
рук до них не доходят, поэтому каждая одевается так же и кладётся в мод рядом
"""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, Optional, Sequence, Tuple

from src.data.viewmodel_anims import ROBOT_ARMS, VIEWMODEL_ONLY, animations_mdl, arms_mdl
from src.services import build_notes
from src.services.arm_wear import garment
from src.services.arm_wear.build import View
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

MODELS: Dict[str, Tuple[str, ...]] = {
    "spy": (*VIEWMODEL_ONLY.values(), "models/weapons/v_models/v_pda_spy.mdl"),
    "engineer": (ROBOT_ARMS,),
}
_AT_ONCE = 3


def view(mdl: str, tf2_class: str, reader) -> View:
    """Анимации у такой модели свои, а всё, чего нет у модели рук, лежит в руке"""
    if mdl == ROBOT_ARMS:
        return View(animations_mdl(tf2_class))
    hands = {m.lower() for m in garment.read(reader, arms_mdl(tf2_class)).materials}
    held = frozenset(m.lower() for m in garment.read(reader, mdl).materials) - hands
    watch = "l" if mdl in VIEWMODEL_ONLY.values() else ""
    return View(mdl, held, watch, "" if mdl == VIEWMODEL_ONLY["c_pocket_watch"] else watch)


def build(ctx, tf2_class: str, reader, tools, dress: Callable[[str, str, View], bool]) -> None:
    """Все модели класса в мод. `dress(QC, ключ, вид)` правит разборку, False -
    вещи этой руки не касаются, и модель остаётся игровой"""
    # Меши правятся по одному: читалка архива общая. Ждать стоит только studiomdl
    ready = [qc for mdl in MODELS.get(tf2_class, ())
             if (qc := _dressed(ctx, mdl, view(mdl, tf2_class, reader), tools.tf2_misc_vpk, dress))]
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        list(pool.map(lambda qc: _compile(ctx, qc, tools), ready))


def _dressed(ctx, mdl: str, seen: View, misc_vpk: str, dress) -> Optional[Path]:
    from src.services import model_decompile_service as mds

    key = Path(mdl).stem
    work = Path(ctx.temp_dir) / f"arm_{key}"
    qc = mds.decompile_into(f"__vm_{key}", misc_vpk, [mdl], str(work / "decompile"))
    if not qc:
        build_notes.warn(f"Рука в модели {key} осталась прежней: модель не разобрана")
        return None
    if dress(qc, key, seen):
        return Path(qc)
    shutil.rmtree(work, ignore_errors=True)
    return None


def _compile(ctx, qc: Path, tools) -> None:
    from src.services.model_build_service import ModelBuildService
    from src.services.model_service import ModelService

    out = qc.parent.parent / "compile"
    ModelBuildService.compile(str(qc), str(out), tools.studiomdl_exe, tools.tf_dir)
    ModelService.copy_compiled_models_to_vpkroot(
        SimpleNamespace(compile_dir=out, vpkroot_dir=ctx.vpkroot_dir), str(qc))
    logger.info(f"[руки] {qc.stem} в моде")
