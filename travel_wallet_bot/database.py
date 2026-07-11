"""Локальное хранилище путешествий в SQLite."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Trip:
    id: int
    user_id: int
    name: str
    home_country: str
    dest_country: str
    home_currency: str
    dest_currency: str
    rate: float
    balance_home: float
    balance_dest: float


@dataclass
class Expense:
    id: int
    trip_id: int
    amount_dest: float
    amount_home: float
    created_at: str


class Database:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    telegram_id INTEGER PRIMARY KEY,
                    active_trip_id INTEGER
                );

                CREATE TABLE IF NOT EXISTS trips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    home_country TEXT NOT NULL,
                    dest_country TEXT NOT NULL,
                    home_currency TEXT NOT NULL,
                    dest_currency TEXT NOT NULL,
                    rate REAL NOT NULL,
                    balance_home REAL NOT NULL DEFAULT 0,
                    balance_dest REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    amount_dest REAL NOT NULL,
                    amount_home REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
                );
                """
            )

    def ensure_user(self, telegram_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users (telegram_id, active_trip_id) VALUES (?, NULL)",
                (telegram_id,),
            )

    def get_active_trip_id(self, telegram_id: int) -> int | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT active_trip_id FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        if row is None:
            return None
        return row["active_trip_id"]

    def set_active_trip(self, telegram_id: int, trip_id: int | None) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET active_trip_id = ? WHERE telegram_id = ?",
                (trip_id, telegram_id),
            )

    def create_trip(
        self,
        user_id: int,
        name: str,
        home_country: str,
        dest_country: str,
        home_currency: str,
        dest_currency: str,
        rate: float,
        balance_home: float,
        balance_dest: float,
    ) -> Trip:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO trips (
                    user_id, name, home_country, dest_country,
                    home_currency, dest_currency, rate,
                    balance_home, balance_dest, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    name,
                    home_country,
                    dest_country,
                    home_currency,
                    dest_currency,
                    rate,
                    balance_home,
                    balance_dest,
                    now,
                ),
            )
            trip_id = cursor.lastrowid
            conn.execute(
                "UPDATE users SET active_trip_id = ? WHERE telegram_id = ?",
                (trip_id, user_id),
            )
        return self.get_trip(trip_id)

    def get_trip(self, trip_id: int) -> Trip | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_trip(row)

    def get_user_trips(self, user_id: int) -> list[Trip]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM trips WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [self._row_to_trip(row) for row in rows]

    def get_active_trip(self, user_id: int) -> Trip | None:
        trip_id = self.get_active_trip_id(user_id)
        if trip_id is None:
            return None
        return self.get_trip(trip_id)

    def update_rate(self, trip_id: int, rate: float) -> Trip | None:
        with self._connect() as conn:
            conn.execute("UPDATE trips SET rate = ? WHERE id = ?", (rate, trip_id))
        return self.get_trip(trip_id)

    def update_balances(
        self,
        trip_id: int,
        balance_home: float,
        balance_dest: float,
    ) -> Trip | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE trips SET balance_home = ?, balance_dest = ? WHERE id = ?",
                (balance_home, balance_dest, trip_id),
            )
        return self.get_trip(trip_id)

    def add_expense(
        self,
        trip_id: int,
        amount_dest: float,
        amount_home: float,
    ) -> Expense:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO expenses (trip_id, amount_dest, amount_home, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (trip_id, amount_dest, amount_home, now),
            )
            expense_id = cursor.lastrowid
            row = conn.execute(
                "SELECT * FROM expenses WHERE id = ?", (expense_id,)
            ).fetchone()
        return Expense(
            id=row["id"],
            trip_id=row["trip_id"],
            amount_dest=row["amount_dest"],
            amount_home=row["amount_home"],
            created_at=row["created_at"],
        )

    def get_expenses(self, trip_id: int, limit: int = 20) -> list[Expense]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM expenses
                WHERE trip_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (trip_id, limit),
            ).fetchall()
        return [
            Expense(
                id=row["id"],
                trip_id=row["trip_id"],
                amount_dest=row["amount_dest"],
                amount_home=row["amount_home"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    @staticmethod
    def _row_to_trip(row: sqlite3.Row) -> Trip:
        return Trip(
            id=row["id"],
            user_id=row["user_id"],
            name=row["name"],
            home_country=row["home_country"],
            dest_country=row["dest_country"],
            home_currency=row["home_currency"],
            dest_currency=row["dest_currency"],
            rate=row["rate"],
            balance_home=row["balance_home"],
            balance_dest=row["balance_dest"],
        )
