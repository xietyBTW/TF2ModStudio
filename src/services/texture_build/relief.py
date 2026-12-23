"""Рельеф (Normal Map) материалов: последним, когда их VMT уже лежат в моде"""

from __future__ import annotations

import filecmp
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from src.services import build_notes, normal_map
from src.services.texture_service import TextureService
from src.services.vmt_service import VMTService
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class Relief:
    """`sides` - {карточка: (картинка красной, картинка синей)}
    (BuildRequest.relief, '' - главный материал), `in_model` - имя карточки ->
    имя материала в собранной модели"""

    def __init__(self, sides: Optional[Dict[str, tuple]], main: str, slots,
                 settings: Callable, stock_ok: bool, in_model: Callable[[str], str],
                 blue_vmt: Callable):
        self._left = {in_model(card or main): (card or main, images)
                      for card, images in (sides or {}).items()}
        self._slots, self._settings, self._stock_ok = slots, settings, stock_ok
        self._blue_vmt = blue_vmt
        #: {материал с рельефом: (имя нормали, частота кадров)}
        self._done: Dict[str, Tuple[str, Optional[float]]] = {}

    def apply(self) -> None:
        """Всем, чей VMT уже записан. Остальные ждут следующего раза: VMT
        частей пишутся последними"""
        for name, (card, images) in list(self._left.items()):
            vmt = self._slots.vmt(name)
            if not vmt.exists():
                continue
            del self._left[name]
            try:
                self._sides(card, images, (vmt, self._blue_vmt(name)))
            except Exception as exc:                          # noqa: BLE001
                logger.warning(f"[{name}] рельеф", exc_info=True)
                build_notes.warn(f"Рельеф материала {name} не собран: {exc}")
        self._copies()

    def _sides(self, card: str, images, vmts) -> None:
        made: Dict[str, Tuple[str, Optional[float]]] = {}
        for vmt, image in zip(vmts, images):
            if not (vmt and image and VMTService.takes_maps(str(vmt))):
                continue
            if image not in made:
                made[image] = self._build(vmt, card, image)
            self._put(vmt, *made[image])

    def _build(self, vmt: Path, card: str, image: str) -> Tuple[str, Optional[float]]:
        slots = self._slots
        text = vmt.read_text(encoding='utf-8', errors='replace')
        size, fmt, _flags, options = self._settings(card)
        options = normal_map.options_for(text, {**(options or {}), 'normal': True})
        stock = (normal_map.stock_normal(text, [slots.tf2_textures_vpk, slots.tf2_misc_vpk])
                 if self._stock_ok else None)
        name = f"{vmt.stem}_normal"
        if TextureService.is_animated_image(image):
            # Те же кадры и та же частота, что у самой текстуры
            return name, TextureService.create_animated_vtf(
                image, str(slots.vtf(name)), size, normal_map.vtf_format(fmt),
                ["NORMAL"], options, stock_normal=stock)
        _still(image, vmt.stem, size, fmt, options, stock, slots.vtf_output_path)
        return name, None

    def _put(self, vmt: Path, normal: str, fps: Optional[float]) -> None:
        VMTService.update_vmt_bumpmap_path(str(vmt), self._slots.patched_cdmaterials_path, normal)
        # С $basemapalphaphongmask игра нормаль не читает: маска блеска уже
        # в альфе нашей нормали (normal_map.options_for), параметр долой
        normal_map.take_phong_mask(vmt)
        if fps:
            VMTService.enable_animated_bumpmap(str(vmt), fps)
        self._done[vmt.stem.lower()] = (normal, fps)

    def _copies(self) -> None:
        """Материалы с той же текстурой (вариант «как главная») - с тем же рельефом"""
        slots = self._slots
        ours = [(slots.vtf(name), made) for name, made in self._done.items()
                if slots.vtf(name).exists()]
        for vmt in sorted(slots.vtf_output_path.glob('*.vmt')):
            vtf = slots.vtf(vmt.stem)
            if vmt.stem.lower() in self._done or not vtf.exists():
                continue
            made = next((m for v, m in ours if filecmp.cmp(v, vtf, shallow=False)), None)
            if made and VMTService.takes_maps(str(vmt)):
                self._put(vmt, *made)


def _still(image: str, name: str, size, fmt: str, options: dict, stock, out: Path) -> None:
    png = out / f"{name}_relief.png"
    try:
        _picture(image, png, size)
        if TextureService.write_normal_vtf(png, out, name, fmt, options, stock) is None:
            raise RuntimeError('VTF не записан')
    finally:
        png.unlink(missing_ok=True)


def _picture(image: str, png: Path, size) -> None:
    """Картинка карточки в PNG размера текстуры: своей бывает и готовый VTF"""
    if not str(image).lower().endswith('.vtf'):
        TextureService.process_image(image, str(png), size)
        return
    from PIL import Image

    rgba = normal_map.rgba_from_vtf(Path(image).read_bytes())
    if rgba is None:
        raise ValueError('VTF не читается')
    Image.fromarray(normal_map.fit(rgba, size[0], size[1], Image.LANCZOS), 'RGBA').save(png)
