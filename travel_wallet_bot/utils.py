"""Вспомогательные функции форматирования и разбора чисел."""

from __future__ import annotations

import re

from database import Trip


def parse_amount(text: str) -> float | None:
    """Разобрать число из сообщения пользователя."""
    cleaned = text.strip().replace("\u00a0", " ").replace(" ", "")
    cleaned = cleaned.replace(",", ".")
    if not re.fullmatch(r"\d*\.?\d+", cleaned):
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value < 0:
        return None
    return value


def format_money(amount: float) -> str:
    """Форматировать сумму с разделителем тысяч."""
    if abs(amount - round(amount)) < 0.005:
        text = f"{int(round(amount)):,}"
    else:
        text = f"{amount:,.2f}"
    return text.replace(",", " ")


def format_balance_line(trip: Trip) -> str:
    home = format_money(trip.balance_home)
    dest = format_money(trip.balance_dest)
    return f"Остаток: {dest} {trip.dest_currency} = {home} {trip.home_currency}"


def format_rate_line(dest_currency: str, home_currency: str, rate: float) -> str:
    return f"1 {dest_currency} = {format_money(rate)} {home_currency}"


def format_conversion(amount_dest: float, dest_currency: str, amount_home: float, home_currency: str) -> str:
    return (
        f"{format_money(amount_dest)} {dest_currency} = "
        f"{format_money(amount_home)} {home_currency}"
    )
