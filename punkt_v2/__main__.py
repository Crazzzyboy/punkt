"""Запуск v2: `python -m punkt_v2` (Windows, Linux, macOS; без fcntl и fork)."""
from __future__ import annotations

import os

import uvicorn

from .api import create_app
from .models import ModelFactory, read_dotenv_value
from .runtime import damaged_database
from .settings import Settings, disable_remote_tracing


def main() -> None:
    disable_remote_tracing()
    try:
        # Потолок и цену облака и ожидание локальной модели удобно держать в .env; переменная окружения главнее.
        from_file = {name: value for name in ("PUNKT_V2_CLOUD_LIMIT_RUB", "PUNKT_V2_CLOUD_PRICE_RUB", "PUNKT_V2_OLLAMA_TIMEOUT")
                     if (value := read_dotenv_value(name))}
        settings = Settings.from_env({**os.environ, **from_file})
        # ollama (по умолчанию): модель на этом компьютере; dev_cloud: облако, выбранное при запуске.
        # Дальше модель переключают на странице (modes.py). Модель недоступна: вопросы всё равно
        # отвечаются извлечением, health это показывает.
        app = create_app(settings, models=ModelFactory())
        model = app.state.modes.current.model
    except ValueError as exc:  # неверные настройки, нет ключа облака, ошибка в списке разрешённых
        raise SystemExit(str(exc)) from None
    if problem := damaged_database(settings.resolved_data_dir()):
        raise SystemExit(problem)
    if settings.demo:
        print(f"Пункт, демо: {settings.demo.origin}  данные: {settings.resolved_data_dir()}  модель: "
              + (f"{model.provider}/{model.name} ({model.method})" if model else "нет"), flush=True)
        # Заголовкам X-Forwarded-* приложение не верит: адрес сайта известен из настройки.
        uvicorn.run(app, host=settings.host, port=settings.port, workers=1, access_log=False, proxy_headers=False,
                    server_header=False)
        return
    print(f"Пункт v2: http://{settings.host}:{settings.port}/  данные: {settings.resolved_data_dir()}  "
          f"поиск: {settings.retriever}  модель: {settings.provider}/{model.name} ({model.method})  "
          "(остановить: Ctrl+C)", flush=True)
    uvicorn.run(app, host=settings.host, port=settings.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
