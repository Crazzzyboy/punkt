"""Где работает модель: нигде («Без модели»), на этом компьютере или в облаке.
Переключается на странице без перезапуска.

Выбор хранит сервер, в памяти: после перезапуска снова то, что выбрано при запуске (обычная
кнопка: компьютер, кнопка 2: облако). «Без модели» нужно там, где модель установлена, но на неё
не хватает памяти или она слишком медленная. Один выбор = одна ModelSession: модель, граф вопроса и шаг
разбора. Запрос берёт сессию один раз, в начале (pick), и работает с ней до конца, поэтому:

- начатое на компьютере не уйдёт в облако, даже если облако включили на полпути;
- начатое в облаке после переключения на компьютер останавливается: у прежней сессии отозвано
  разрешение (cloud_guard.CloudPermit), и ни один новый запрос не проходит;
- «Без модели» останавливает и локальный разбор: начатый вызов закончится, следующих не будет.

В демо на сервере (settings.Demo) модель выбирает владелец сервера при запуске, посетители её не переключают.
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from .cloud_guard import LEDGER_NAME, CloudPermit, Spending
from .jobs import ModelStep
from .model_boundary import CLOUD_LIMIT, LEDGER_ERROR, MODE_CHANGED, StructuredModel
from .models import CLOUDS, NO_PRICE, ModelFactory
from .settings import Settings

Place = Literal["none", "local", "cloud"]


class ModeError(Exception):
    """Переключить нельзя: code для интерфейса, текст для человека."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class ModelSession:
    """Всё, что связано с одним выбором модели. model=None: только правила и поиск."""

    place: Place
    model: StructuredModel | None
    graph: Any  # скомпилированный граф вопроса (qa_graph.py)
    step: ModelStep | None
    permit: CloudPermit  # у локальной модели означает «можно звать дальше», в сеть она не ходит
    checked: tuple[float, dict | None] = field(default=(0.0, None))  # (когда, ответ model.check())


# (модель, код остановки) → (граф, шаг разбора); собирает api.create_app
Connect = Callable[[StructuredModel | None, Callable[[], str | None]], tuple[Any, ModelStep | None]]


class ModelModes:
    def __init__(self, settings: Settings, connect: Connect, spending: Spending, *,
                 model: StructuredModel | None = None, models: ModelFactory | None = None) -> None:
        """models: модель для запуска собирает фабрика по settings.provider (так запускает __main__).
        Без неё первая модель = model (тесты и ноутбук), фабрика нужна только для переключения."""
        self.settings, self.connect, self.spending = settings, connect, spending
        self.models = models or ModelFactory()
        self._lock = threading.Lock()  # чтение и замена текущей сессии
        self._switching = threading.Lock()  # одно переключение за раз
        self._local_permits: list[CloudPermit] = []  # начатое на компьютере идёт и при включённом облаке
        if models is not None:
            self._session = self._open(self._first_place())
        elif model is not None and model.provider == "dev_cloud":
            self._session = self._cloud_session(CloudPermit(), lambda permit: model)
        else:
            self._session = self._local_session(model)

    def _first_place(self) -> Place:
        provider = self.settings.provider
        if provider == "none" or (provider == "dev_cloud" and self.settings.demo and not self.models.has_key(self.settings)):
            return "none"  # демо без ключа облака запускается и отвечает без модели
        return "cloud" if provider == "dev_cloud" else "local"

    def _local_session(self, model: StructuredModel | None) -> ModelSession:
        permit = CloudPermit()
        self._local_permits.append(permit)
        graph, step = self.connect(model, lambda: MODE_CHANGED if permit.revoked else None)
        return ModelSession("none" if model is None else "local", model, graph, step, permit)

    def _cloud_session(self, permit: CloudPermit, build: Callable[[CloudPermit], StructuredModel]) -> ModelSession:
        def stop_reason() -> str | None:
            if permit.revoked:
                return MODE_CHANGED
            state = self.spending.state()
            if not state["exhausted"]:
                return None
            return LEDGER_ERROR if state["spent_rub"] is None else CLOUD_LIMIT
        model = build(permit)
        graph, step = self.connect(model, stop_reason)
        return ModelSession("cloud", model, graph, step, permit)

    def _open(self, place: Place) -> ModelSession:
        if place == "none":
            return self._local_session(None)
        if place == "local":
            return self._local_session(self.models.local(self.settings))
        return self._cloud_session(CloudPermit(),
                                   lambda permit: self.models.cloud(self.settings, permit, self.spending))

    @property
    def current(self) -> ModelSession:
        with self._lock:
            return self._session

    def pick(self, seen: str | None) -> ModelSession:
        """Сессия для запроса с договором. seen: что показывала страница, с которой он пришёл.

        В облако договор идёт, только если страница сама показывала «В облаке». Вкладка, где об этом
        не знают (облако включили в другом окне), страница прежней версии или прямой вызов API без
        X-Punkt-Place получают отказ, иначе договор ушёл бы без ведома человека.
        """
        session = self.current
        if session.place == "cloud" and seen != "cloud" and not self.settings.demo:
            raise ModeError(409, MODE_CHANGED, "Сейчас включено облако, текст договора уйдёт с компьютера. Обновите страницу, "
                                               "проверьте переключатель вверху и повторите.")
        return session

    def cloud_block(self) -> tuple[str, str] | None:
        """Почему облако включить нельзя: (код, текст) или None."""
        settings = self.settings
        if not self.models.has_key(settings):
            return "cloud_no_key", f"Для облака впишите ключ {CLOUDS[settings.cloud].key_variable} в файл .env в папке Пункта."
        if settings.cloud_price is None:
            return "cloud_no_price", NO_PRICE.format(model=settings.cloud_model)
        spent = self.spending.state()
        if spent["spent_rub"] is None:
            return LEDGER_ERROR, (f"Учёт расходов на облако не читается, поэтому облако выключено. Файл {LEDGER_NAME} в папке "
                                  "данных удалён, заменён или повреждён. Верните его или удалите и перезапустите Пункт: "
                                  "учёт начнётся с нуля.")
        if spent["exhausted"]:
            return CLOUD_LIMIT, (f"Потолок расходов на облако ({settings.cloud_limit_rub:g} ₽) достигнут. "
                                 "Увеличить: PUNKT_V2_CLOUD_LIMIT_RUB в файле .env, затем перезапуск.")
        return None

    def switch(self, place: Place, *, cloud_consent: bool = False) -> ModelSession:
        """Сменить модель. Когда вернулись не в «cloud», ни один запрос с договором в облако больше не уйдёт."""
        if self.settings.demo:
            raise ModeError(403, "demo_closed", "В демо модель выбирает владелец сервера.")
        with self._switching:
            old = self.current
            if place == old.place:
                old.checked = (0.0, None)  # тот же выбор ещё раз: проверить модель заново (её могли установить)
                return old
            if place == "cloud":
                if not cloud_consent:
                    raise ModeError(409, "cloud_consent_required",
                                    "Фрагменты договора, иногда почти весь текст, уйдут с компьютера в облачный "
                                    "сервис. Нужно ваше согласие.")
                block = self.cloud_block()
                if block:
                    raise ModeError(409, *block)
                try:
                    session = self._open("cloud")
                except (ValueError, OSError):  # текст ошибки не показываем: в нём бывают настройки модели
                    raise ModeError(409, "cloud_not_ready",
                                    "Облако не включилось. Проверьте ключ в файле .env и список разрешённых договоров "
                                    "(PUNKT_V2_CLOUD_ALLOWLIST).") from None
                self._replace(session)  # начатое на компьютере там и закончится
                return self.current
            # Сначала запрет, потом новая сессия: сбой посередине оставит облако закрытым, а не открытым.
            stopped = old.permit.revoke() if old.place == "cloud" else True
            if place == "none":
                while self._local_permits:  # и то, что начали на компьютере до включения облака
                    self._local_permits.pop().revoke()
            self._replace(self._open(place))
            if not stopped:
                raise ModeError(503, "cloud_still_sending", "Облако выключено, но начатая отправка ещё не закончилась. "
                                                            "Чтобы прервать её, закройте окно Пункта.")
            return self.current

    def _replace(self, session: ModelSession) -> None:
        with self._lock:
            self._session = session
