"""Точка входа — Telegram-бот «Кошелёк путешественника»."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from database import Database
from handlers import TravelWalletBot


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def main() -> None:
    bot_dir = Path(__file__).resolve().parent
    project_dir = bot_dir.parent
    load_dotenv(project_dir / ".env")

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError(
            "Не задан TELEGRAM_BOT_TOKEN. Добавьте его в файл .env рядом с CURRENCY_ACCESS_KEY."
        )

    if not os.getenv("CURRENCY_ACCESS_KEY"):
        raise RuntimeError(
            "Не задан CURRENCY_ACCESS_KEY. Добавьте ключ api.exchangerate.host в .env."
        )

    setup_logging()
    db = Database(bot_dir / "travel_wallet.db")
    bot = TravelWalletBot(token=token, db=db)
    bot.run()


if __name__ == "__main__":
    main()
