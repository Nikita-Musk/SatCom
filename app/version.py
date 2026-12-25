"""Единственное место с версией приложения.

Держать синхронно с `version` в pyproject.toml
(package-mode = false, поэтому importlib.metadata не сработает).
"""

__version__ = "0.6.0"
