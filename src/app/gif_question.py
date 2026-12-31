"""
Вопрос перед сборкой: анимацию такой длины игра не прочитает

Гифку сборка сама уменьшает под предел игры (gif_fit), но картинка в моде
выйдет не такой, как просили, поэтому человек решает до сборки. Готовый VTF
идёт в мод как есть, и о нём можно только предупредить
"""

from __future__ import annotations

import os
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.services import gif_fit
from src.services.texture_build import ready_frames

Size = Tuple[int, int]


def item(path: str, size: Size, delays=None,
         native: Optional[Size] = None) -> Optional[Dict[str, Any]]:
    """Что станет с гифкой `path` в текстуре `size`; None - игра её прочитает"""
    if delays is None:
        delays, native = gif_fit.read(path)
    if len(delays) <= gif_fit.max_frames(size):
        return None
    got = gif_fit.fit(delays, native, size)
    return {'name': os.path.basename(path), 'frames': len(delays), 'size': list(size),
            'to_frames': len(got.picks), 'to_size': list(got.size)}


def _moving(path: Optional[str]) -> bool:
    from src.services.texture_compose_service import frame_count

    return bool(path) and os.path.isfile(path) and frame_count(path) > 1


def _sized(images: Any, request: Any) -> Iterator[Tuple[Optional[str], Size]]:
    """(картинка, её размер в моде) по карточкам сборки"""
    for card, path in images.cards():
        size = request.vtf_for(card)[0]
        yield path, (size, size) if isinstance(size, int) else tuple(size)


def baked_sizes(images: Any, plan: Dict[str, Any], request: Any) -> Dict[str, Size]:
    """{склейка частей: размер в моде}: от него зависит, сколько кадров печь.
    Одна склейка на двух карточках печётся под большую"""
    sizes = {full: tuple(request.size) for _, _, full in plan.values()}
    sizes.update(sorted(((path, size) for path, size in _sized(images, request) if path in sizes),
                        key=lambda one: one[1]))
    return sizes


def for_build(images: Any, plan: Dict[str, Any], request: Any) -> List[Dict[str, Any]]:
    """
    Гифки сборки, которые игра не прочитает

    Args:
        plan: склейки частей, которые испечёт воркер (PartsEditor.bake_plan):
              самих файлов ещё нет, кадры считаются по их слоям
    """
    from src.services import texture_compose_service as compose

    baked = {full: (base, layers) for base, layers, full in plan.values()}
    out: List[Dict[str, Any]] = []
    for path, size in _sized(images, request):
        if path in baked:
            base, layers = baked[path]
            gif = compose.longest_animation(layers, base)
            found = item(gif, size, gif_fit.read(gif)[0], gif_fit.read(base)[1])
        else:
            found = item(path, size) if _moving(path) else None
        out.append(found)
    pano = images.sky.get('equirect')
    if _moving(pano):
        delays, (width, _) = gif_fit.read(pano)
        out.append(item(pano, tuple(request.size), delays, (width // 4, width // 4)))
    out += [item(path, tuple(request.size)) for path in (images.sky.get('face_overrides') or {}).values()
            if _moving(path)]
    # Одна картинка у обеих команд - один раз
    return [one for n, one in enumerate(out) if one and one not in out[:n]]


def long_vtfs(images: Any) -> List[Dict[str, Any]]:
    """Готовые VTF сборки, которые игра не прочитает"""
    paths = [path for _, path in images.cards()]
    paths += (images.sky.get('face_overrides') or {}).values()
    out = []
    # Один файл у обеих команд - один раз
    for path in dict.fromkeys(p for p in paths if p and p.lower().endswith('.vtf')):
        width, height, frames = ready_frames.header(path)
        limit = gif_fit.max_frames((width, height))
        if frames > max(1, limit):
            out.append({'name': os.path.basename(path), 'frames': frames,
                        'size': [width, height], 'limit': limit})
    return out
