"""Запуск v2: `python -m punkt_v2` (Windows, Linux, macOS; без fcntl и fork)."""
from __future__ import annotations

import uvicorn

from .api import create_app
from .models import build_model
from .settings import Settings, disable_remote_tracing


def main() -> None:
    disable_remote_tracing()
    try:
        settings = Settings.from_env()
        # ollama (по умолчанию): модель на этом компьютере; dev_cloud: облако для разработки.
        # Модель недоступна: вопросы всё равно отвечаются извлечением, health это показывает.
        model = build_model(settings)
        app = create_app(settings, model=model)
    except ValueError as exc:  # неверные настройки, нет ключа облака, ошибка в списке разрешённых
        raise SystemExit(str(exc)) from None
    print(f"Пункт v2: http://{settings.host}:{settings.port}/  данные: {settings.resolved_data_dir()}  "
          f"поиск: {settings.retriever}  модель: {settings.provider}/{model.name} ({model.method})  "
          "(остановить: Ctrl+C)", flush=True)
    uvicorn.run(app, host=settings.host, port=settings.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
