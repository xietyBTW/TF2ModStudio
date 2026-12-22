"""
Карты материала неоткрытого стиля шапки: та же генерация, что у открытого,
но стиль собирается из снимка правок, без сеанса превью
"""

from pathlib import Path
from typing import Callable, Dict, Optional, Set, Tuple

from src.services.part_materials import model_name
from src.shared.constants import Team
from src.shared.logging_config import get_logger

from . import game_source
from .material_maps import build_material_maps

logger = get_logger(__name__)


def apply_style_maps(
    entry: dict,
    main_tex: str,
    main_img: Optional[str],
    vtf_dir: Path,
    cdmaterials: str,
    size: Tuple[int, int],
    read_texture: Callable[[str], Optional[bytes]],
    work_dir: Path,
    shared: Set[str],
    done: Set[str],
    warn: Callable[[str], None],
) -> int:
    """
    Дописывает карты стиля в VMT, которые уже лежат в моде

    shared - VMT, что были в папке до этого стиля: файл в игре один, и карты
    стиля легли бы и на соседний. done - VMT, где карты этого стиля уже стоят:
    модели классов одного стиля делят материал

    Returns:
        Сколько материалов получили карты
    """
    images = {model_name(k): v for k, v in
              ((entry.get('textures') or {}).get(Team.RED) or {}).items() if v}
    main = model_name(main_tex)
    if main_img:
        images.setdefault(main, main_img)

    store: Dict[str, dict] = {}
    for card, maps in (entry.get('texture_maps') or {}).items():
        name = model_name(card) if card else main
        vmt = vtf_dir / f"{name}.vmt"
        slot = str(vmt).lower()
        if not maps or slot in done or not vmt.exists():
            continue
        if name in shared:
            warn(f"Карты материала '{name}' неоткрытого стиля в мод не попали: "
                 "этот материал у стилей общий")
            continue
        done.add(slot)
        if name not in images:
            maps = _with_game_base(maps, vmt, read_texture, work_dir / f"{name}_game.png")
        store[name] = maps

    build_material_maps(store, vtf_dir, main, vtf_dir / f"{main}.vmt", cdmaterials,
                        size, base_image_path=images.get(main),
                        panel_extra_textures=images, read_texture=read_texture)
    return len(store)


def _with_game_base(maps: dict, vmt: Path, read_texture, png: Path) -> dict:
    """Карте «из текстуры» без своей картинки нужна игровая: её путь в VMT"""
    if not any(s.get('derive') or s.get('rim_mask') == 'auto' for s in maps.values()):
        return maps
    from src.services.vtf_preview_service import vtf_bytes_to_png

    texture = game_source.read_vmt_basetexture(str(vmt))
    base = vtf_bytes_to_png(read_texture(texture), str(png)) if texture else None
    if not base:
        logger.warning(f"[{vmt.stem}] нет игровой текстуры для карт из неё")
        return maps
    return {k: {**s, 'derive_base': base} for k, s in maps.items()}
