"""
Рельеф (Normal Map) материалов, кроме главного: тот строится вместе со своей
текстурой (main_texture.py), а эти - когда их VMT уже лежат в моде
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Optional, Set

from src.services import build_notes, normal_map
from src.services.texture_service import TextureService
from src.services.vmt_service import VMTService
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class Relief:
    """`images` - {карточка: картинка} (BuildRequest.relief), `in_model` - имя
    карточки -> имя материала в собранной модели"""

    def __init__(self, images: Optional[Dict[str, str]], main: str, slots,
                 settings: Callable, stock_ok: bool, in_model: Callable[[str], str],
                 blue_vmt: Callable):
        self._left = {in_model(card): (card, image) for card, image in (images or {}).items()
                      if card and in_model(card) != in_model(main)}
        self._slots, self._settings, self._stock_ok = slots, settings, stock_ok
        self._blue_vmt = blue_vmt

    def apply(self) -> None:
        """Всем, чей VMT уже записан. Остальные ждут следующего раза: VMT
        частей пишутся последними"""
        done: Set[str] = set()
        for name, (card, image) in self._left.items():
            vmt = self._slots.vmt(name)
            if not vmt.exists():
                continue
            done.add(name)
            if not VMTService.takes_maps(str(vmt)):
                continue
            try:
                self._one(name, card, image, vmt)
            except Exception as exc:                          # noqa: BLE001
                logger.warning(f"[{name}] рельеф", exc_info=True)
                build_notes.warn(f"Рельеф материала {name} не собран: {exc}")
        for name in done:
            del self._left[name]

    def _one(self, name: str, card: str, image: str, vmt: Path) -> None:
        slots = self._slots
        text = vmt.read_text(encoding='utf-8', errors='replace')
        size, fmt, _flags, options = self._settings(card)
        options = normal_map.options_for(text, options)
        stock = (normal_map.stock_normal(text, [slots.tf2_textures_vpk, slots.tf2_misc_vpk])
                 if self._stock_ok else None)
        fps = None
        if TextureService.is_animated_image(image):
            # Те же кадры и та же частота, что у самой текстуры
            fps = TextureService.create_animated_vtf(
                image, str(slots.vtf_output_path / f"{name}_normal.vtf"), size,
                normal_map.vtf_format(fmt), ["NORMAL"], options, stock_normal=stock)
        else:
            _still(image, name, size, fmt, options, stock, slots.vtf_output_path)
        # Синяя сторона делит нормаль с красной
        for path in filter(None, (vmt, self._blue_vmt(name))):
            VMTService.update_vmt_bumpmap_path(
                str(path), slots.patched_cdmaterials_path, f"{name}_normal")
            normal_map.take_phong_mask(path)
            if fps:
                VMTService.enable_animated_bumpmap(str(path), fps)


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
