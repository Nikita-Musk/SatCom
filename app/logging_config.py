import logging
import os


def configure_logging() -> None:
    """Единая настройка логирования приложения.

    Уровень можно переопределить переменной окружения LOG_LEVEL
    (например LOG_LEVEL=DEBUG). Вызывается один раз при старте приложения.
    """
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        force=True,
    )
    # Access-лог uvicorn и шумные библиотеки — не ниже WARNING, иначе INFO тонет
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
