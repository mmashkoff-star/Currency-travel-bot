"""Inline-клавиатуры бота."""

from __future__ import annotations

from telebot import types

from database import Trip


def main_menu_keyboard() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("✈️ Создать новое путешествие", callback_data="menu:newtrip"),
        types.InlineKeyboardButton("🗺 Мои путешествия", callback_data="menu:trips"),
        types.InlineKeyboardButton("💰 Баланс", callback_data="menu:balance"),
        types.InlineKeyboardButton("📋 История расходов", callback_data="menu:history"),
        types.InlineKeyboardButton("📈 Изменить курс", callback_data="menu:setrate"),
    )
    return markup


def back_to_menu_keyboard() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🏠 Главное меню", callback_data="menu:main"))
    return markup


def rate_confirm_keyboard() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("✅ Да", callback_data="rate:yes"),
        types.InlineKeyboardButton("❌ Нет", callback_data="rate:no"),
    )
    return markup


def expense_confirm_keyboard(amount_dest: float) -> types.InlineKeyboardMarkup:
    amount_key = f"{amount_dest:.4f}".rstrip("0").rstrip(".")
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("✅ Да", callback_data=f"expense:yes:{amount_key}"),
        types.InlineKeyboardButton("❌ Нет", callback_data="expense:no"),
    )
    return markup


def trips_keyboard(trips: list[Trip], active_trip_id: int | None) -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=1)
    for trip in trips:
        prefix = "✅ " if trip.id == active_trip_id else ""
        label = f"{prefix}{trip.name} ({trip.dest_currency})"
        markup.add(
            types.InlineKeyboardButton(label, callback_data=f"trip:switch:{trip.id}")
        )
    markup.add(types.InlineKeyboardButton("🏠 Главное меню", callback_data="menu:main"))
    return markup
