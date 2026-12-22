"""
Сервис для генерации UV разметки из SMD файлов
"""

import os
import re
from pathlib import Path
from typing import List, Sequence, Tuple
from PIL import Image, ImageDraw

from src.services import smd_mesh
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


class UVLayoutService:
    """Сервис для создания UV разметки из SMD файлов"""
    
    @staticmethod
    def draw_uv_layout(
        uv_coords: Sequence[Sequence[float]],
        output_path: str,
        image_size: Tuple[int, int] = (1024, 1024),
        line_color: str = "red",
        line_width: int = 1,
        point_size: int = 0,
        caption: str = ""
    ) -> None:
        """
        Рисует UV разметку на изображении
        
        Args:
            uv_coords: Пары (u, v), по три на треугольник
            output_path: Путь для сохранения изображения
            image_size: Размер выходного изображения
            line_color: Цвет линий
            line_width: Толщина линий
            point_size: Радиус точек на вершинах. По умолчанию 0 - только линии
                        (точки мешают при рисовании текстуры по разметке)
        """
        if not uv_coords:
            raise ValueError("Нет UV координат для отрисовки")

        # Создаем изображение
        w, h = image_size
        img = Image.new('RGB', image_size, color='white')
        draw = ImageDraw.Draw(img)

        # UV -> пиксель в ТЕКСТУРНОМ пространстве: всё поле [0,1]² соответствует
        # всей картинке - ровно так же, как игра семплит текстуру. НИКАКОЙ
        # нормализации по bounding box и НИКАКИХ отступов: иначе разметка
        # масштабируется/смещается и не ложится на текстуру (это и был баг).
        # V инвертируем: в UV V растёт вверх, в изображении Y - вниз.
        # UV вне [0,1] (тайлинг) прижимаем к границам кадра
        def uv_to_pixel(u: float, v: float) -> Tuple[int, int]:
            x = int(round(u * w))
            y = int(round((1.0 - v) * h))
            x = max(0, min(w - 1, x))
            y = max(0, min(h - 1, y))
            return x, y

        # Рисуем треугольники (по 3 вершины подряд)
        for i in range(0, len(uv_coords) - 2, 3):
            p1 = uv_to_pixel(uv_coords[i][0],     uv_coords[i][1])
            p2 = uv_to_pixel(uv_coords[i + 1][0], uv_coords[i + 1][1])
            p3 = uv_to_pixel(uv_coords[i + 2][0], uv_coords[i + 2][1])

            # Рисуем треугольник (три линии)
            draw.line([p1, p2], fill=line_color, width=line_width)
            draw.line([p2, p3], fill=line_color, width=line_width)
            draw.line([p3, p1], fill=line_color, width=line_width)

            # Рисуем точки вершин
            if point_size > 0:
                for point in (p1, p2, p3):
                    draw.ellipse(
                        [point[0] - point_size, point[1] - point_size,
                         point[0] + point_size, point[1] + point_size],
                        fill=line_color
                    )
        
        # Имя материала прямо на картинке: файлов у многоматериальной модели
        # несколько, и без подписи они различаются только именем в проводнике
        if caption:
            draw.text((6, 4), caption, fill="black")

        # Сохраняем изображение
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        img.save(output_path)
    
    @staticmethod
    def _material_file(output_path: str, material: str) -> str:
        """Имя файла разметки для материала: «..._uv_layout__<материал>.png»"""
        safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', material).strip('_') or 'material'
        base = Path(output_path)
        return str(base.with_name(f"{base.stem}__{safe}{base.suffix}"))

    @staticmethod
    def generate_uv_layout_from_smd(
        smd_path: str,
        output_path: str,
        image_size: Tuple[int, int] = (1024, 1024)
    ) -> List[str]:
        """
        Рисует UV-разметку модели: по файлу на КАЖДЫЙ материал

        У одноматериальной модели файл один и называется как просили. У
        многоматериальной к имени добавляется материал: развёртки материалов
        живут в одних и тех же координатах [0,1]², на общей картинке ложатся
        друг на друга, и рисовать по такой разметке нельзя

        Args:
            smd_path: Путь к SMD файлу
            output_path: Путь (одноматериальная модель) или основа имени
            image_size: Размер выходного изображения

        Returns:
            Список записанных файлов, пустой - рисовать было нечего
        """
        try:
            logger.info(f"Начинаем генерацию UV разметки из SMD файла: {smd_path}")
            by_material = smd_mesh.read(smd_path)
            if not by_material:
                logger.warning(f"Не найдено UV координат в SMD файле: {smd_path}")
                return []

            written: List[str] = []
            single = len(by_material) == 1
            for material, tris in by_material.items():
                target = (output_path if single
                          else UVLayoutService._material_file(output_path, material))
                UVLayoutService.draw_uv_layout(tris.uv.tolist(), target, image_size,
                                               caption='' if single else material)
                written.append(target)
                logger.info(f"UV разметка успешно создана: {target}")
            return written
        except Exception as e:
            logger.error(f"Ошибка при создании UV разметки: {e}", exc_info=True)
            return []

