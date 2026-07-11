import requests
from dotenv import load_dotenv
import os

load_dotenv()


def _normalize_currencies(currencies: str | list[str] | None) -> list[str]:
    """Привести валюты к списку кодов (строка 'RUB' или 'EUR,RUB', либо список)."""
    if currencies is None:
        return ["EUR", "GBP", "JPY"]
    if isinstance(currencies, str):
        return [code.strip().upper() for code in currencies.split(",") if code.strip()]
    return [code.strip().upper() for code in currencies if code.strip()]


def get_current_rate(
    default: str = "USD",
    currencies: str | list[str] | None = None,
) -> dict:
    currency_list = _normalize_currencies(currencies)

    url = "https://api.exchangerate.host/live"
    params = {
        "access_key": os.getenv("CURRENCY_ACCESS_KEY"),
        "source": default,
        "currencies": ",".join(currency_list),
    }

    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

def convert_currency(amount: float, from_currency: str, to_currency: str):
    url = "http://api.exchangerate.host/convert"
    params = {
        "access_key": os.getenv("CURRENCY_ACCESS_KEY"),
        "from": from_currency,
        "to": to_currency,
        "amount": amount,
    }
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

def get_all_supported_currencies():
    url = "https://api.exchangerate.host/list"
    params = {
        "access_key": os.getenv("CURRENCY_ACCESS_KEY"),
    }
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

if __name__ == "__main__":
    print(get_current_rate(default="RUB", currencies=["USD", "EUR", "GBP", "JPY", "CNY"]))
    print(convert_currency(amount=100, from_currency="USD", to_currency="ZWL"))
    print(get_all_supported_currencies())