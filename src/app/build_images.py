"""
Свои картинки сборки: какая на каком материале, у какой части и стиля

Сеанс собирает их из состояния превью, а потом дважды подменяет пути:
испечёнными склейками частей (`PartsEditor.baked_path`) и картинками,
исправленными под краску игры (`_fix_tint`). Обход всех мест, где лежит
картинка, - здесь, один раз: с тремя обходами новое место легко добавить в
один и забыть в другом
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple


@lru_cache(maxsize=256)
def _frames(path: str, _mtime: float) -> int:
    from src.services.texture_compose_service import frame_count
    return frame_count(path)


def own_frames(preview: Any, side: int = 512, moving: float = 1) -> float:
    """Сколько кадров side x side своих картинок уйдёт в мод: по ним
    страница оценивает его размер. Своих нет - один, вес одной текстуры.
    `moving` - вес кадра анимации рядом с обычной текстурой: мипов у него нет"""
    from src.services import gif_fit

    def frames(path: str) -> int:
        return _frames(path, os.path.getmtime(path)) if path and os.path.isfile(path) else 0

    def weight(path: str, base: str = '') -> float:
        count = frames(path)
        if count <= gif_fit.max_frames((side, side)):
            return count * moving if count > 1 else count
        native = gif_fit.read(base if frames(base) else path)[1]
        fit = gif_fit.fit(gif_fit.read(path)[0], native, (side, side))
        return moving * len(fit.picks) * fit.size[0] * fit.size[1] / side ** 2

    # Нейтральная картинка лежит у обеих команд, а в моде она одна
    own = {(card, path) for side in preview.textures.textures.values()
           for card, path in side.items()}
    total = sum(weight(path) for _, path in own)
    # Склейка частей на карточке - один кадр, в мод она идёт со всеми
    for slot, parts in preview.part_textures.items():
        base = preview.part_bases.get(slot, '')
        longest = max([base, *(i['path'] for images in parts.values() for i in images)], key=frames)
        total += weight(longest, base) - 1 if any(parts.values()) and frames(longest) > 1 else 0
    return max(1, total)


@dataclass
class BuildImages:
    #: Главная текстура; None - своей нет (сборка возьмёт игровую или её нет вовсе)
    image: Optional[str]
    #: {материал: картинка} доп. материалов (без материалов частей)
    extra: Dict[str, str]
    #: {материал: картинка} синей команды (без материалов частей)
    blu: Dict[str, str]
    #: Правленые гирлянды: {'kind', 'mdl', 'textures': {материал: {команда: картинка}}, ...}
    decor: List[Dict[str, Any]]
    #: Одежда на руках и брелки: {карточка: {команда: картинка}}
    baked: Dict[str, Dict[str, str]]
    #: Спеки материалов частей: 'image', 'image_blu', 'style_images': {строка: картинка}
    parts: List[Dict[str, Any]]
    #: Стили своей модели: 'variant_files': {имя: картинка}; None - их нет
    styles: Optional[Dict[str, Any]]
    #: Небо: 'equirect' (панорама) и 'face_overrides' (грани)
    sky: Dict[str, Any] = field(default_factory=dict)
    #: Своей главной нет, но мод собирается с игровой
    main_from_game: bool = False
    #: Ячейки строк стилей игровой таблицы: {строка: {столбец: материал}}
    style_cells: Dict[int, Dict[int, str]] = field(default_factory=dict)

    def decor_paths(self) -> List[str]:
        return [p for textures in (*(d['textures'] for d in self.decor), self.baked)
                for teams in textures.values() for p in teams.values()]

    def part_paths(self) -> List[str]:
        return [*(s[k] for s in self.parts for k in ('image', 'image_blu') if s[k]),
                *(p for s in self.parts for p in s['style_images'].values())]

    def style_paths(self) -> List[str]:
        return list((self.styles or {}).get('variant_files', {}).values())

    def cards(self) -> Iterator[Tuple[str, Optional[str]]]:
        """(карточка, картинка) оружия: у карточки свои настройки VTF"""
        yield '', self.image
        for by_card in (self.extra, self.blu, (self.styles or {}).get('variant_files', {})):
            yield from by_card.items()
        for s in self.parts:
            for path in (s['image'], s['image_blu'], *s['style_images'].values()):
                yield s['name'], path

    def own_paths(self) -> List[Optional[str]]:
        """Свои картинки оружия (без гирлянд) - их проверяет краска игры"""
        return [self.image, *self.extra.values(), *self.blu.values(),
                *self.part_paths(), *self.style_paths()]

    def remap(self, fn: Callable[[Any], Any], decor: bool = False) -> None:
        """Подменяет каждый путь на fn(путь), гирлянды, одежду и брелки - только с `decor`"""
        self.image = fn(self.image)
        self.extra = {mat: fn(p) for mat, p in self.extra.items()}
        self.blu = {mat: fn(p) for mat, p in self.blu.items()}
        if decor:
            for d in self.decor:
                d['textures'] = _each(d['textures'], fn)
            self.baked = _each(self.baked, fn)
        for s in self.parts:
            s['image'], s['image_blu'] = fn(s['image']), fn(s['image_blu'])
            s['style_images'] = {row: fn(p) for row, p in s['style_images'].items()}
        if self.styles:
            self.styles['variant_files'] = {name: fn(p) for name, p
                                            in self.styles['variant_files'].items()}


def _each(textures: Dict[str, Dict[str, Any]], fn: Callable[[Any], Any]) -> Dict[str, Dict[str, Any]]:
    return {mat: {team: fn(p) for team, p in teams.items()} for mat, teams in textures.items()}
