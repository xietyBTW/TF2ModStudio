"""
VTF как обычная картинка для Pillow

Своей картинкой карточки бывает и готовый VTF, а открывают её десятки мест:
рельеф, части, краска, миниатюры. Достаточно один раз импортировать модуль
"""

from io import BytesIO

from PIL import Image, ImageFile

from src.services.vtf_preview_service import vtf_bytes_to_png_bytes


class VtfImage(ImageFile.ImageFile):
    format = 'VTF'
    format_description = 'Valve Texture Format'

    def _open(self) -> None:
        png = vtf_bytes_to_png_bytes(self.fp.read())
        if not png:
            raise SyntaxError('VTF не читается')
        with Image.open(BytesIO(png)) as frame:
            frame.load()
            self._mode, self._size, self.im = frame.mode, frame.size, frame.im


Image.register_open(VtfImage.format, VtfImage, lambda head: head.startswith(b'VTF\0'))
Image.register_extension(VtfImage.format, '.vtf')
