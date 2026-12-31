"""
Своя модель мультиклассовой шапки - на месте у каждого класса

Её ставят на модели одного класса, а у другого та же вещь лежит ниже, под
другим углом, а то и в координатах головы вместо тела. Перенос берётся с
игровых моделей: точки с одинаковой развёрткой - одно и то же место вещи
"""

from __future__ import annotations

import os
import tempfile
from typing import Callable, List, Optional, Tuple

import numpy as np

from src.services import smd_mesh
from src.services.mesh_import_service import Fit, _euler_xyz, transform_smd
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Общих точек развёртки, с которых поворот определяется надёжно
_ENOUGH = 12
#: Доля ближайших пар, по которым считается перенос: у класса бывает своя
#: пряжка или примятый край
_KEEP = 0.7


def _spots(pos: np.ndarray, uv: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """(метки развёртки, точки) - только те места развёртки, что на модели
    одни: у зеркальных половин одна метка на две точки"""
    grid = np.round(uv * 4096).astype(np.int64)
    marks, at, count = np.unique(grid[:, 0] * (1 << 32) + grid[:, 1],
                                 return_inverse=True, return_counts=True)
    mean = np.stack([np.bincount(at, pos[:, k]) for k in range(3)], 1) / count[:, None]
    spread = np.zeros(len(marks))
    np.maximum.at(spread, at, np.abs(pos - mean[at]).max(1))
    alone = spread <= 0.005 * float(np.ptp(pos, axis=0).max())
    return marks[alone], mean[alone]


def _rigid(src: np.ndarray, dst: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    a, b = src.mean(0), dst.mean(0)
    u, _s, vt = np.linalg.svd((src - a).T @ (dst - b))
    turn = np.diag([1.0, 1.0, np.sign(np.linalg.det(vt.T @ u.T)) or 1.0])
    rot = vt.T @ turn @ u.T
    return rot, b - rot @ a


def fit_between(home: Tuple[np.ndarray, np.ndarray],
                target: Tuple[np.ndarray, np.ndarray]) -> Fit:
    """Перенос с модели одного класса на модель другого; (точки, развёртка)"""
    (pos, uv), (tpos, tuv) = home, target
    if not len(pos) or not len(tpos):
        return Fit()
    marks, spots = _spots(pos, uv)
    tmarks, tspots = _spots(tpos, tuv)
    _common, i, j = np.intersect1d(marks, tmarks, assume_unique=True, return_indices=True)
    if len(i) < _ENOUGH:
        shift = (tpos.min(0) + tpos.max(0) - pos.min(0) - pos.max(0)) / 2
        return Fit(offset=tuple(float(v) for v in shift))
    src, dst = spots[i], tspots[j]
    rot, off = _rigid(src, dst)
    for _ in range(3):
        miss = np.linalg.norm(src @ rot.T + off - dst, axis=1)
        near = np.argsort(miss)[:max(_ENOUGH, int(len(miss) * _KEEP))]
        rot, off = _rigid(src[near], dst[near])
    return Fit(rotate=_euler_xyz(rot), offset=tuple(float(v) for v in off))


def _points(path: str) -> Tuple[np.ndarray, np.ndarray]:
    mesh = smd_mesh.read(path)
    if not mesh:
        return np.zeros((0, 3)), np.zeros((0, 2))
    whole = smd_mesh.join(list(mesh.values()))
    return whole.pos.astype(np.float64), whole.uv.astype(np.float64)


def _home_qc(model: Optional[str], misc_vpk: str, work_dir: str) -> str:
    """Игровая модель, на которой делали правки, своей копией; пусто - её нет"""
    from src.services.model_decompile_service import decompile_into

    if not model:
        return ''
    key = os.path.splitext(os.path.basename(model))[0]
    try:
        return decompile_into(key, misc_vpk, [model],
                              tempfile.mkdtemp(prefix='own_home_', dir=work_dir)) or ''
    except Exception as exc:                                  # noqa: BLE001
        logger.warning(f'модель {model}, на которой делали правки, не разобрана: {exc}')
        return ''


def home_smd(model: Optional[str], misc_vpk: str, work_dir: str) -> str:
    """Меш игровой модели, по которой человек ставил свою; пусто - её нет"""
    from src.services.model_build_service import ModelBuildService
    from src.services.smd_service import find_reference_smd

    qc = _home_qc(model, misc_vpk, work_dir)
    key = os.path.splitext(os.path.basename(model or ''))[0]
    return qc and (ModelBuildService.extract_main_body_smd(qc, key)
                   or find_reference_smd(os.path.dirname(qc), key)) or ''


def part_specs(specs: List[dict], model: str, misc_vpk: str, work_dir: str,
               target_qc: str, warn: Callable[[str], None]) -> List[dict]:
    """Части, размеченные на модели класса `model`, - для модели другого класса"""
    from src.services import part_materials

    qc = _home_qc(model, misc_vpk, work_dir)
    if not qc:
        return specs
    part_materials.apply_to_model(qc, specs)
    moved, missed = part_materials.specs_for_other_model(specs, os.path.dirname(qc), target_qc)
    if missed:
        label = os.path.splitext(os.path.basename(target_qc))[0]
        warn(f"Свои материалы частей не перенесены на модель класса {label}")
    return moved


def placed(own_smd: str, home_smd: str, target_smd: str, out_dir: str) -> str:
    """Своя модель, поставленная по модели класса `home_smd`, - на месте у
    класса `target_smd`. Без исходной модели или на своём месте - как есть"""
    if not (home_smd and target_smd and os.path.isfile(home_smd)):
        return own_smd
    fit = fit_between(_points(home_smd), _points(target_smd))
    if np.allclose(fit.matrix(), np.eye(3), atol=1e-3) and np.allclose(fit.offset, 0, atol=0.02):
        return own_smd
    os.makedirs(out_dir, exist_ok=True)
    logger.info(f"своя модель переставлена на {os.path.basename(target_smd)}: {fit.to_dict()}")
    return transform_smd(own_smd, os.path.join(out_dir, 'class_placed.smd'), fit)
