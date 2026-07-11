"""Обёртка над current_api с обработкой ошибок (только /convert)."""

from __future__ import annotations

import sys
from pathlib import Path

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from current_api import convert_currency  # noqa: E402


class CurrencyAPIError(Exception):
    """Ошибка при обращении к api.exchangerate.host."""


def _parse_convert_response(data: dict) -> tuple[float, float | None]:
    if not isinstance(data, dict):
        raise CurrencyAPIError("API вернул некорректный ответ.")

    if data.get("success") is False:
        error_info = data.get("error")
        if isinstance(error_info, dict):
            message = error_info.get("info") or error_info.get("type") or "Неизвестная ошибка API."
        else:
            message = str(error_info) if error_info else "Не удалось выполнить конвертацию."
        raise CurrencyAPIError(message)

    result = data.get("result")
    if result is None:
        raise CurrencyAPIError("API не вернул результат конвертации.")

    rate = None
    info = data.get("info")
    if isinstance(info, dict):
        rate = info.get("rate")

    return float(result), float(rate) if rate is not None else None


def convert_amount(amount: float, from_currency: str, to_currency: str) -> tuple[float, float | None]:
    """Конвертировать сумму через api.exchangerate.host/convert."""
    from_currency = from_currency.strip().upper()
    to_currency = to_currency.strip().upper()

    if from_currency == to_currency:
        return amount, 1.0

    try:
        data = convert_currency(amount=amount, from_currency=from_currency, to_currency=to_currency)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 429:
            raise CurrencyAPIError(
                "Слишком много запросов к API. Подождите немного и попробуйте снова."
            ) from exc
        raise CurrencyAPIError(
            "Сервис курсов валют вернул ошибку. Попробуйте позже."
        ) from exc
    except requests.RequestException as exc:
        raise CurrencyAPIError(
            "Не удалось связаться с сервисом курсов валют. Попробуйте позже."
        ) from exc

    return _parse_convert_response(data)


def get_exchange_rate(from_currency: str, to_currency: str) -> float:
    """Получить курс: сколько to_currency за 1 from_currency."""
    _, rate = convert_amount(1.0, from_currency, to_currency)
    if rate is not None:
        return rate

    result, _ = convert_amount(1.0, from_currency, to_currency)
    return result


def validate_currency_pair(home_currency: str, dest_currency: str) -> None:
    """Проверить, что обе валюты доступны для конвертации."""
    get_exchange_rate(dest_currency, home_currency)
