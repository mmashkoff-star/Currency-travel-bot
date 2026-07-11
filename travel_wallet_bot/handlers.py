"""Обработчики Telegram-бота «Кошелёк путешественника»."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import telebot
from telebot import types

from api_service import CurrencyAPIError, convert_amount, get_exchange_rate, validate_currency_pair
from countries import resolve_country, resolve_currency_code
from database import Database, Trip
from keyboards import (
    back_to_menu_keyboard,
    expense_confirm_keyboard,
    main_menu_keyboard,
    rate_confirm_keyboard,
    trips_keyboard,
)
from utils import format_balance_line, format_conversion, format_money, format_rate_line, parse_amount

logger = logging.getLogger(__name__)


class UserState:
    NONE = "none"
    NEW_TRIP_HOME = "new_trip_home"
    NEW_TRIP_DEST = "new_trip_dest"
    NEW_TRIP_RATE_CONFIRM = "new_trip_rate_confirm"
    NEW_TRIP_MANUAL_RATE = "new_trip_manual_rate"
    NEW_TRIP_INITIAL_AMOUNT = "new_trip_initial_amount"
    SET_RATE = "set_rate"


@dataclass
class TripDraft:
    home_country: str = ""
    dest_country: str = ""
    home_currency: str = ""
    dest_currency: str = ""
    trip_name: str = ""
    rate: float = 0.0


@dataclass
class PendingExpense:
    amount_dest: float
    amount_home: float


@dataclass
class UserSession:
    state: str = UserState.NONE
    trip_draft: TripDraft = field(default_factory=TripDraft)
    pending_expense: PendingExpense | None = None


class TravelWalletBot:
    def __init__(self, token: str, db: Database) -> None:
        self.bot = telebot.TeleBot(token, parse_mode="HTML")
        self.db = db
        self.sessions: dict[int, UserSession] = {}
        self._register_handlers()

    def run(self) -> None:
        logger.info("Бот запущен. Ожидание сообщений...")
        self.bot.infinity_polling(skip_pending=True, timeout=30)

    def _session(self, user_id: int) -> UserSession:
        if user_id not in self.sessions:
            self.sessions[user_id] = UserSession()
        return self.sessions[user_id]

    def _reset_session(self, user_id: int) -> None:
        self.sessions[user_id] = UserSession()

    def _register_handlers(self) -> None:
        self.bot.message_handler(commands=["start", "menu"])(self.handle_start)
        self.bot.message_handler(commands=["newtrip"])(self.cmd_new_trip)
        self.bot.message_handler(commands=["switch"])(self.cmd_switch)
        self.bot.message_handler(commands=["balance"])(self.cmd_balance)
        self.bot.message_handler(commands=["history"])(self.cmd_history)
        self.bot.message_handler(commands=["setrate"])(self.cmd_set_rate)
        self.bot.callback_query_handler(func=lambda call: True)(self.handle_callback)
        self.bot.message_handler(content_types=["text"])(self.handle_text)

    def handle_start(self, message: types.Message) -> None:
        user_id = message.from_user.id
        self.db.ensure_user(user_id)
        self._reset_session(user_id)

        text = (
            "👋 Привет! Я — <b>кошелёк путешественника</b>.\n\n"
            "Помогу отслеживать расходы в поездке и конвертировать валюту "
            "через <b>api.exchangerate.host</b>.\n\n"
            "Для начала создайте новое путешествие — укажите страну отправления "
            "и страну назначения. После этого любое число в чате будет восприниматься "
            "как сумма расхода в валюте страны пребывания.\n\n"
            "Выберите действие в меню ниже 👇"
        )
        self.bot.reply_to(message, text, reply_markup=main_menu_keyboard())

    def cmd_new_trip(self, message: types.Message) -> None:
        self._start_new_trip(message)

    def cmd_switch(self, message: types.Message) -> None:
        self._show_trips(message.from_user.id, message.chat.id)

    def cmd_balance(self, message: types.Message) -> None:
        self._show_balance(message.from_user.id, message.chat.id)

    def cmd_history(self, message: types.Message) -> None:
        self._show_history(message.from_user.id, message.chat.id)

    def cmd_set_rate(self, message: types.Message) -> None:
        self._start_set_rate(message)

    def handle_callback(self, call: types.CallbackQuery) -> None:
        user_id = call.from_user.id
        chat_id = call.message.chat.id
        data = call.data or ""
        self.db.ensure_user(user_id)

        try:
            if data == "menu:main":
                self._reset_session(user_id)
                self.bot.answer_callback_query(call.id)
                self.bot.send_message(
                    chat_id,
                    "🏠 <b>Главное меню</b>\n\nВыберите действие:",
                    reply_markup=main_menu_keyboard(),
                )
                return

            if data == "menu:newtrip":
                self.bot.answer_callback_query(call.id)
                self._start_new_trip_callback(user_id, chat_id)
                return

            if data == "menu:trips":
                self.bot.answer_callback_query(call.id)
                self._show_trips(user_id, chat_id)
                return

            if data == "menu:balance":
                self.bot.answer_callback_query(call.id)
                self._show_balance(user_id, chat_id)
                return

            if data == "menu:history":
                self.bot.answer_callback_query(call.id)
                self._show_history(user_id, chat_id)
                return

            if data == "menu:setrate":
                self.bot.answer_callback_query(call.id)
                self._start_set_rate_callback(user_id, chat_id)
                return

            if data == "rate:yes":
                self._handle_rate_yes(user_id, chat_id, call.id)
                return

            if data == "rate:no":
                self._handle_rate_no(user_id, chat_id, call.id)
                return

            if data.startswith("trip:switch:"):
                trip_id = int(data.split(":")[2])
                self._switch_trip(user_id, chat_id, trip_id, call.id)
                return

            if data.startswith("expense:yes:"):
                amount_dest = float(data.split(":")[2])
                self._confirm_expense(user_id, chat_id, amount_dest, call.id)
                return

            if data == "expense:no":
                session = self._session(user_id)
                session.pending_expense = None
                self.bot.answer_callback_query(call.id, "Расход не учтён.")
                self.bot.send_message(chat_id, "Хорошо, расход не записан.", reply_markup=back_to_menu_keyboard())
                return

            self.bot.answer_callback_query(call.id)
        except Exception:
            logger.exception("Ошибка обработки callback user_id=%s data=%s", user_id, data)
            self.bot.answer_callback_query(call.id, "Произошла ошибка. Попробуйте ещё раз.", show_alert=True)

    def handle_text(self, message: types.Message) -> None:
        user_id = message.from_user.id
        chat_id = message.chat.id
        text = (message.text or "").strip()
        self.db.ensure_user(user_id)
        session = self._session(user_id)

        if session.state == UserState.NEW_TRIP_HOME:
            self._process_home_country(user_id, chat_id, text)
            return

        if session.state == UserState.NEW_TRIP_DEST:
            self._process_dest_country(user_id, chat_id, text)
            return

        if session.state == UserState.NEW_TRIP_MANUAL_RATE:
            self._process_manual_rate(user_id, chat_id, text)
            return

        if session.state == UserState.NEW_TRIP_INITIAL_AMOUNT:
            self._process_initial_amount(user_id, chat_id, text)
            return

        if session.state == UserState.SET_RATE:
            self._process_set_rate(user_id, chat_id, text)
            return

        amount = parse_amount(text)
        if amount is not None:
            self._handle_expense_amount(user_id, chat_id, amount)
            return

        self.bot.reply_to(
            message,
            "Не понял сообщение 🤔\n\n"
            "Отправьте число — я посчитаю расход в валюте активного путешествия, "
            "или выберите действие в меню.",
            reply_markup=main_menu_keyboard(),
        )

    def _start_new_trip(self, message: types.Message) -> None:
        self._start_new_trip_callback(message.from_user.id, message.chat.id)

    def _start_new_trip_callback(self, user_id: int, chat_id: int) -> None:
        session = self._session(user_id)
        session.state = UserState.NEW_TRIP_HOME
        session.trip_draft = TripDraft()
        self.bot.send_message(
            chat_id,
            "✈️ <b>Новое путешествие</b>\n\n"
            "Введите <b>страну отправления</b> (откуда выезжаете).\n"
            "Например: <i>Россия</i> или <i>RUB</i>",
        )

    def _resolve_country_input(self, text: str) -> tuple[str, str, str] | None:
        currency_code = resolve_currency_code(text)
        if currency_code:
            return currency_code, currency_code, text.strip()
        resolved = resolve_country(text)
        if resolved:
            code, display_name = resolved
            return display_name, code, display_name
        return None

    def _process_home_country(self, user_id: int, chat_id: int, text: str) -> None:
        resolved = self._resolve_country_input(text)
        if not resolved:
            self.bot.send_message(
                chat_id,
                "❌ Не удалось определить страну или валюту.\n"
                "Попробуйте ещё раз: <i>Россия</i>, <i>Китай</i> или код валюты <i>RUB</i>.",
            )
            return

        country_name, currency, _ = resolved
        session = self._session(user_id)
        session.trip_draft.home_country = country_name
        session.trip_draft.home_currency = currency
        session.state = UserState.NEW_TRIP_DEST

        self.bot.send_message(
            chat_id,
            f"✅ Страна отправления: <b>{country_name}</b> ({currency})\n\n"
            "Теперь введите <b>страну назначения</b>.\n"
            "Например: <i>Китай</i> или <i>CNY</i>",
        )

    def _process_dest_country(self, user_id: int, chat_id: int, text: str) -> None:
        resolved = self._resolve_country_input(text)
        if not resolved:
            self.bot.send_message(
                chat_id,
                "❌ Не удалось определить страну или валюту.\n"
                "Попробуйте ещё раз: <i>Китай</i>, <i>Таиланд</i> или код валюты <i>CNY</i>.",
            )
            return

        country_name, currency, display_name = resolved
        session = self._session(user_id)
        draft = session.trip_draft

        if currency == draft.home_currency:
            self.bot.send_message(
                chat_id,
                "❌ Валюта назначения совпадает с домашней. Укажите другую страну.",
            )
            return

        draft.dest_country = country_name
        draft.dest_currency = currency
        draft.trip_name = display_name

        self.bot.send_message(chat_id, "⏳ Проверяю доступность валют и получаю курс...")

        try:
            validate_currency_pair(draft.home_currency, draft.dest_currency)
            rate = get_exchange_rate(draft.dest_currency, draft.home_currency)
        except CurrencyAPIError as exc:
            self.bot.send_message(
                chat_id,
                f"❌ {exc}\n\nПопробуйте указать другие страны или повторите позже.",
                reply_markup=back_to_menu_keyboard(),
            )
            self._reset_session(user_id)
            return

        draft.rate = rate
        session.state = UserState.NEW_TRIP_RATE_CONFIRM

        self.bot.send_message(
            chat_id,
            f"🌍 Маршрут: <b>{draft.home_country}</b> → <b>{draft.dest_country}</b>\n"
            f"💱 Текущий курс: <b>{format_rate_line(draft.dest_currency, draft.home_currency, rate)}</b>\n\n"
            "Подходит ли этот курс?",
            reply_markup=rate_confirm_keyboard(),
        )

    def _handle_rate_yes(self, user_id: int, chat_id: int, callback_id: str) -> None:
        session = self._session(user_id)
        if session.state != UserState.NEW_TRIP_RATE_CONFIRM:
            self.bot.answer_callback_query(callback_id, "Сессия устарела. Начните заново.", show_alert=True)
            return

        self.bot.answer_callback_query(callback_id)
        session.state = UserState.NEW_TRIP_INITIAL_AMOUNT
        draft = session.trip_draft

        self.bot.send_message(
            chat_id,
            f"✅ Курс принят: <b>{format_rate_line(draft.dest_currency, draft.home_currency, draft.rate)}</b>\n\n"
            f"Введите <b>начальную сумму</b> в {draft.home_currency} — "
            "сколько денег вы берёте с собой в поездку.",
        )

    def _handle_rate_no(self, user_id: int, chat_id: int, callback_id: str) -> None:
        session = self._session(user_id)
        if session.state != UserState.NEW_TRIP_RATE_CONFIRM:
            self.bot.answer_callback_query(callback_id, "Сессия устарела. Начните заново.", show_alert=True)
            return

        self.bot.answer_callback_query(callback_id)
        session.state = UserState.NEW_TRIP_MANUAL_RATE
        draft = session.trip_draft

        self.bot.send_message(
            chat_id,
            f"✏️ Введите курс вручную — сколько <b>{draft.home_currency}</b> "
            f"за <b>1 {draft.dest_currency}</b>.\n"
            f"Например, если в обменнике 1 {draft.dest_currency} = 12.8 {draft.home_currency}, "
            "введите <i>12.8</i>.",
        )

    def _process_manual_rate(self, user_id: int, chat_id: int, text: str) -> None:
        rate = parse_amount(text)
        if rate is None or rate <= 0:
            self.bot.send_message(chat_id, "❌ Введите положительное число — курс обмена.")
            return

        session = self._session(user_id)
        session.trip_draft.rate = rate
        session.state = UserState.NEW_TRIP_INITIAL_AMOUNT
        draft = session.trip_draft

        self.bot.send_message(
            chat_id,
            f"✅ Курс установлен: <b>{format_rate_line(draft.dest_currency, draft.home_currency, rate)}</b>\n\n"
            f"Введите <b>начальную сумму</b> в {draft.home_currency}.",
        )

    def _process_initial_amount(self, user_id: int, chat_id: int, text: str) -> None:
        amount = parse_amount(text)
        if amount is None or amount <= 0:
            self.bot.send_message(chat_id, "❌ Введите положительное число — начальную сумму.")
            return

        session = self._session(user_id)
        draft = session.trip_draft

        self.bot.send_message(chat_id, "⏳ Конвертирую начальную сумму через API...")

        try:
            balance_dest, _ = convert_amount(amount, draft.home_currency, draft.dest_currency)
        except CurrencyAPIError as exc:
            self.bot.send_message(chat_id, f"❌ {exc}", reply_markup=back_to_menu_keyboard())
            self._reset_session(user_id)
            return

        trip = self.db.create_trip(
            user_id=user_id,
            name=draft.trip_name,
            home_country=draft.home_country,
            dest_country=draft.dest_country,
            home_currency=draft.home_currency,
            dest_currency=draft.dest_currency,
            rate=draft.rate,
            balance_home=amount,
            balance_dest=balance_dest,
        )
        self._reset_session(user_id)

        self.bot.send_message(
            chat_id,
            f"🎉 Путешествие <b>«{trip.name}»</b> создано!\n\n"
            f"Стартовый баланс:\n"
            f"<b>{format_conversion(balance_dest, trip.dest_currency, amount, trip.home_currency)}</b>\n"
            f"Курс: <b>{format_rate_line(trip.dest_currency, trip.home_currency, trip.rate)}</b>\n\n"
            f"{format_balance_line(trip)}\n\n"
            "Теперь отправляйте числа — я буду считать расходы в валюте пребывания.",
            reply_markup=main_menu_keyboard(),
        )

    def _show_trips(self, user_id: int, chat_id: int) -> None:
        trips = self.db.get_user_trips(user_id)
        if not trips:
            self.bot.send_message(
                chat_id,
                "У вас пока нет путешествий. Создайте первое!",
                reply_markup=main_menu_keyboard(),
            )
            return

        active_id = self.db.get_active_trip_id(user_id)
        self.bot.send_message(
            chat_id,
            "🗺 <b>Мои путешествия</b>\n\nНажмите, чтобы переключить активное:",
            reply_markup=trips_keyboard(trips, active_id),
        )

    def _switch_trip(self, user_id: int, chat_id: int, trip_id: int, callback_id: str) -> None:
        trip = self.db.get_trip(trip_id)
        if trip is None or trip.user_id != user_id:
            self.bot.answer_callback_query(callback_id, "Путешествие не найдено.", show_alert=True)
            return

        self.db.set_active_trip(user_id, trip_id)
        self.bot.answer_callback_query(callback_id, f"Активно: {trip.name}")
        self.bot.send_message(
            chat_id,
            f"✅ Активное путешествие: <b>{trip.name}</b>\n"
            f"{format_balance_line(trip)}\n"
            f"Курс: {format_rate_line(trip.dest_currency, trip.home_currency, trip.rate)}",
            reply_markup=main_menu_keyboard(),
        )

    def _show_balance(self, user_id: int, chat_id: int) -> None:
        trip = self.db.get_active_trip(user_id)
        if trip is None:
            self.bot.send_message(
                chat_id,
                "Нет активного путешествия. Создайте или выберите одно из списка.",
                reply_markup=main_menu_keyboard(),
            )
            return

        self.bot.send_message(
            chat_id,
            f"💰 <b>Баланс — {trip.name}</b>\n\n"
            f"{format_balance_line(trip)}\n"
            f"Курс: {format_rate_line(trip.dest_currency, trip.home_currency, trip.rate)}",
            reply_markup=back_to_menu_keyboard(),
        )

    def _show_history(self, user_id: int, chat_id: int) -> None:
        trip = self.db.get_active_trip(user_id)
        if trip is None:
            self.bot.send_message(
                chat_id,
                "Нет активного путешествия. Создайте или выберите одно из списка.",
                reply_markup=main_menu_keyboard(),
            )
            return

        expenses = self.db.get_expenses(trip.id)
        if not expenses:
            self.bot.send_message(
                chat_id,
                f"📋 История расходов <b>{trip.name}</b> пуста.",
                reply_markup=back_to_menu_keyboard(),
            )
            return

        lines = [f"📋 <b>История расходов — {trip.name}</b>\n"]
        for item in expenses:
            lines.append(
                f"• {format_conversion(item.amount_dest, trip.dest_currency, item.amount_home, trip.home_currency)}"
                f"  <i>({item.created_at[:16]})</i>"
            )

        self.bot.send_message(chat_id, "\n".join(lines), reply_markup=back_to_menu_keyboard())

    def _start_set_rate(self, message: types.Message) -> None:
        self._start_set_rate_callback(message.from_user.id, message.chat.id)

    def _start_set_rate_callback(self, user_id: int, chat_id: int) -> None:
        trip = self.db.get_active_trip(user_id)
        if trip is None:
            self.bot.send_message(
                chat_id,
                "Нет активного путешествия. Сначала создайте или выберите путешествие.",
                reply_markup=main_menu_keyboard(),
            )
            return

        session = self._session(user_id)
        session.state = UserState.SET_RATE
        self.bot.send_message(
            chat_id,
            f"📈 Введите новый курс: сколько <b>{trip.home_currency}</b> за "
            f"<b>1 {trip.dest_currency}</b>.\n"
            f"Текущий курс: {format_rate_line(trip.dest_currency, trip.home_currency, trip.rate)}",
        )

    def _process_set_rate(self, user_id: int, chat_id: int, text: str) -> None:
        rate = parse_amount(text)
        if rate is None or rate <= 0:
            self.bot.send_message(chat_id, "❌ Введите положительное число — новый курс.")
            return

        trip = self.db.get_active_trip(user_id)
        if trip is None:
            self._reset_session(user_id)
            self.bot.send_message(chat_id, "Активное путешествие не найдено.", reply_markup=main_menu_keyboard())
            return

        updated = self.db.update_rate(trip.id, rate)
        self._reset_session(user_id)

        self.bot.send_message(
            chat_id,
            f"✅ Курс обновлён: <b>{format_rate_line(updated.dest_currency, updated.home_currency, rate)}</b>\n\n"
            f"{format_balance_line(updated)}",
            reply_markup=main_menu_keyboard(),
        )

    def _handle_expense_amount(self, user_id: int, chat_id: int, amount_dest: float) -> None:
        trip = self.db.get_active_trip(user_id)
        if trip is None:
            self.bot.send_message(
                chat_id,
                "Сначала создайте путешествие или выберите активное в меню.",
                reply_markup=main_menu_keyboard(),
            )
            return

        amount_home = amount_dest * trip.rate
        session = self._session(user_id)
        session.pending_expense = PendingExpense(amount_dest=amount_dest, amount_home=amount_home)

        self.bot.send_message(
            chat_id,
            f"<b>{format_conversion(amount_dest, trip.dest_currency, amount_home, trip.home_currency)}</b>\n\n"
            "Учесть как расход?",
            reply_markup=expense_confirm_keyboard(amount_dest),
        )

    def _confirm_expense(self, user_id: int, chat_id: int, amount_dest: float, callback_id: str) -> None:
        session = self._session(user_id)
        pending = session.pending_expense

        if pending is None or abs(pending.amount_dest - amount_dest) > 0.0001:
            self.bot.answer_callback_query(callback_id, "Сумма устарела. Отправьте число снова.", show_alert=True)
            return

        trip = self.db.get_active_trip(user_id)
        if trip is None:
            session.pending_expense = None
            self.bot.answer_callback_query(callback_id, "Нет активного путешествия.", show_alert=True)
            return

        new_dest = trip.balance_dest - pending.amount_dest
        new_home = trip.balance_home - pending.amount_home
        updated = self.db.update_balances(trip.id, new_home, new_dest)
        self.db.add_expense(trip.id, pending.amount_dest, pending.amount_home)
        session.pending_expense = None

        self.bot.answer_callback_query(callback_id, "Расход записан!")
        self.bot.send_message(
            chat_id,
            f"✅ Расход учтён: <b>{format_conversion(pending.amount_dest, trip.dest_currency, pending.amount_home, trip.home_currency)}</b>\n\n"
            f"{format_balance_line(updated)}",
            reply_markup=back_to_menu_keyboard(),
        )
