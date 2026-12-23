"""
Конфигурация системы логирования
"""

import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


class SafeRotatingFileHandler(RotatingFileHandler):
    """Ротация, которая переживает занятый файл

    Windows не даёт переименовать лог, открытый другим процессом (второй
    запуск, антивирус, просмотрщик): обычный обработчик печатал трассировку
    на каждую запись. Здесь пишем дальше в тот же файл и пробуем позже
    """

    RETRY_SECONDS = 60

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._retry_at = 0.0

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        return time.monotonic() >= self._retry_at and super().shouldRollover(record)

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:
            self._retry_at = time.monotonic() + self.RETRY_SECONDS
            if self.stream is None:
                self.stream = self._open()


def setup_logging(
    log_level: str = "INFO",
    log_file: Optional[Path] = None,
    console_output: bool = True
) -> logging.Logger:
    """
    Настраивает систему логирования для приложения
    
    Args:
        log_level: Уровень логирования (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Путь к файлу для записи логов (опционально)
        console_output: Выводить ли логи в консоль
        
    Returns:
        Настроенный logger
    """
    # Создаем форматтер
    formatter = logging.Formatter(
        fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Получаем корневой logger
    logger = logging.getLogger('tf2modstudio')
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    
    # Очищаем существующие handlers
    logger.handlers.clear()
    
    # Консольный handler
    if console_output and sys.stdout is not None:
        # Консоль Windows живёт в cp1251: стрелки и галочки из сообщений
        # роняли handler трассировкой на каждую запись. Знак вместо символа
        # дешевле, чем чистить все сообщения
        try:
            sys.stdout.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    
    # Файловый handler (если указан) - с ротацией, чтобы лог не рос бесконечно
    if log_file:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = SafeRotatingFileHandler(
                log_file, encoding='utf-8',
                maxBytes=2_000_000, backupCount=2,
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        except OSError as exc:          # занят или только для чтения: журнал не повод не запуститься
            logger.warning(f"Журнал в файл не пишется: {exc}")
    
    # Кольцо для консоли в окне: те же записи, что уходят в файл, но их можно
    # показать человеку прямо в приложении (см. src/shared/log_bridge.py)
    from src.shared.log_bridge import attach as attach_ring
    attach_ring()

    logger.propagate = False

    return logger


def set_debug(enabled: bool) -> None:
    """
    Включает или гасит уровень DEBUG на ходу

    Нужно настройке «Режим отладки», иначе logger.debug молчал бы при любом её
    положении. Перезапуск для смены уровня не нужен: логгер один и живёт весь сеанс
    """
    logging.getLogger('tf2modstudio').setLevel(
        logging.DEBUG if enabled else logging.INFO)


def get_logger(name: str) -> logging.Logger:
    """
    Получает logger для модуля
    
    Args:
        name: Имя модуля (обычно __name__)
        
    Returns:
        Logger для модуля
    """
    base_logger = logging.getLogger('tf2modstudio')
    if not base_logger.handlers:
        base_logger.addHandler(logging.NullHandler())
        base_logger.propagate = False
    return logging.getLogger(f'tf2modstudio.{name}')

