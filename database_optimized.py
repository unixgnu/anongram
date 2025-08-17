import sqlite3
import asyncio
import aiosqlite
import time
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from functools import lru_cache
import threading
from config import SPAM_COOLDOWN

logger = logging.getLogger(__name__)

@dataclass
class ChatInfo:
    chat_id: int
    title: str
    enabled: bool
    created_at: float

@dataclass
class UserStats:
    user_id: int
    total_messages: int
    last_activity: float
    favorites_count: int
    drafts_count: int

class OptimizedDatabase:
    def __init__(self, db_path: str = "bot_data.db"):
        self.db_path = db_path
        self._cache = {}
        self._cache_lock = threading.Lock()
        self._write_queue = asyncio.Queue()
        self._batch_size = 50
        self._batch_timeout = 1.0  # секунды
        self._started = False
        self._writer_task = None
        self._init_task = None
        self._stop_event = asyncio.Event()

        # Пытаемся запустить фоновые задачи, если уже есть запущенный event loop
        try:
            asyncio.get_running_loop()
            self._writer_task = asyncio.create_task(self._batch_writer())
            self._init_task = asyncio.create_task(self._init_database())
            self._started = True
        except RuntimeError:
            # Нет активного event loop (например, импорт модуля). Запустим при первом async-вызове
            self._started = False
            self._writer_task = None
            self._init_task = None

    async def _ensure_started(self):
        """Гарантирует запуск фоновых задач внутри активного event loop."""
        if not self._started:
            # Сначала синхронно инициализируем БД, затем запускаем писатель
            await self._init_database()
            self._writer_task = asyncio.create_task(self._batch_writer())
            self._started = True
    
    async def _init_database(self):
        """Инициализация базы данных"""
        async with aiosqlite.connect(self.db_path) as db:
            # Безопасные оптимизации SQLite (часть из них персистентна для файла БД)
            try:
                await db.execute("PRAGMA journal_mode=WAL;")
                await db.execute("PRAGMA synchronous=NORMAL;")
                await db.execute("PRAGMA temp_store=MEMORY;")
                # ~20 МБ кэша страниц (отрицательное значение означает KiB)
                await db.execute("PRAGMA cache_size=-20000;")
                await db.execute("PRAGMA foreign_keys=ON;")
            except Exception:
                # Игнорируем, если окружение не поддерживает некоторые PRAGMA
                pass
            await db.execute("""
                CREATE TABLE IF NOT EXISTS chats (
                    chat_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    enabled BOOLEAN DEFAULT 1,
                    created_at REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_messages (
                    user_id INTEGER,
                    chat_id INTEGER,
                    last_sent REAL,
                    PRIMARY KEY (user_id, chat_id)
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS message_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    chat_id INTEGER,
                    message TEXT,
                    timestamp REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id INTEGER PRIMARY KEY,
                    language TEXT DEFAULT 'ru',
                    timezone TEXT DEFAULT 'Europe/Moscow',
                    created_at REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS drafts (
                    user_id INTEGER,
                    chat_id INTEGER,
                    text TEXT,
                    timestamp REAL DEFAULT (strftime('%s', 'now')),
                    PRIMARY KEY (user_id, chat_id)
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS favorites (
                    user_id INTEGER,
                    chat_id INTEGER,
                    added_at REAL DEFAULT (strftime('%s', 'now')),
                    PRIMARY KEY (user_id, chat_id)
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_stats (
                    user_id INTEGER PRIMARY KEY,
                    total_messages INTEGER DEFAULT 0,
                    last_activity REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value REAL
                )
            """)

            # Таблица банов пользователей
            await db.execute("""
                CREATE TABLE IF NOT EXISTS bans (
                    user_id INTEGER UNIQUE,
                    username TEXT UNIQUE,
                    reason TEXT,
                    banned_at REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            # Кэш пользователей для быстрого отображения username в админ-логах
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_cache (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    updated_at REAL DEFAULT (strftime('%s', 'now'))
                )
            """)

            # Настройки личных сообщений
            await db.execute("""
                CREATE TABLE IF NOT EXISTS dm_settings (
                    user_id INTEGER PRIMARY KEY,
                    allow_dm BOOLEAN DEFAULT 1,
                    updated_at REAL DEFAULT (strftime('%s', 'now'))
                )
            """)

            # Логи личных сообщений
            await db.execute("""
                CREATE TABLE IF NOT EXISTS dm_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sender_id INTEGER,
                    recipient_id INTEGER,
                    message TEXT,
                    timestamp REAL DEFAULT (strftime('%s', 'now'))
                )
            """)
            
            # Создаем индексы для оптимизации
            await db.execute("CREATE INDEX IF NOT EXISTS idx_user_messages_time ON user_messages(last_sent)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_message_logs_time ON message_logs(timestamp)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user_added ON favorites(user_id, added_at)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_drafts_user ON drafts(user_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_drafts_user_time ON drafts(user_id, timestamp)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_dm_logs_recipient ON dm_logs(recipient_id, timestamp)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_user_stats_last ON user_stats(last_activity)")
            
            await db.commit()
    
    async def _batch_writer(self):
        """Фоновая задача для батчевой записи"""
        batch = []
        last_flush = time.time()
        
        while not self._stop_event.is_set():
            try:
                # Ждем новую операцию или таймаут
                try:
                    operation = await asyncio.wait_for(
                        self._write_queue.get(), 
                        timeout=self._batch_timeout
                    )
                    # Сентинел для корректного завершения
                    if isinstance(operation, tuple) and operation and operation[0] == "__shutdown__":
                        self._stop_event.set()
                    else:
                        batch.append(operation)
                except asyncio.TimeoutError:
                    pass
                
                # Флашим если накопилось достаточно операций или прошел таймаут
                current_time = time.time()
                if (len(batch) >= self._batch_size or 
                    (batch and current_time - last_flush >= self._batch_timeout)):
                    
                    if batch:
                        await self._execute_batch(batch)
                        batch.clear()
                        last_flush = current_time
                        
            except Exception as e:
                logger.error(f"Ошибка в batch writer: {e}")
                await asyncio.sleep(1)
        # Финальный флаш перед выходом
        try:
            if batch:
                await self._execute_batch(batch)
        except Exception as e:
            logger.error(f"Ошибка финального сохранения batch: {e}")
    
    async def _execute_batch(self, operations: List[Tuple]):
        """Выполняет батч операций"""
        async with aiosqlite.connect(self.db_path) as db:
            for op_type, *args in operations:
                try:
                    if op_type == "record_message":
                        await self._record_message_impl(db, *args)
                    elif op_type == "update_stats":
                        await self._update_stats_impl(db, *args)
                    elif op_type == "add_log":
                        await self._add_log_impl(db, *args)
                except Exception as e:
                    logger.error(f"Ошибка выполнения операции {op_type}: {e}")
            
            await db.commit()

    async def close(self):
        """Корректно останавливает фонового писателя и освобождает ресурсы."""
        try:
            if not self._started:
                return
            # Сигнализируем о завершении и пробуждаем писателя
            self._stop_event.set()
            try:
                await self._write_queue.put(("__shutdown__",))
            except Exception:
                pass
            if self._writer_task:
                try:
                    await self._writer_task
                except asyncio.CancelledError:
                    pass
        except Exception as e:
            logger.error(f"Ошибка при закрытии БД: {e}")
    
    @lru_cache(maxsize=1000)
    def _get_cache_key(self, user_id: int, chat_id: int) -> str:
        """Генерирует ключ кэша"""
        return f"{user_id}:{chat_id}"
    
    def _invalidate_cache(self, user_id: int, chat_id: int = None):
        """Инвалидирует кэш"""
        with self._cache_lock:
            if chat_id is None:
                # Инвалидируем все кэши пользователя
                keys_to_remove = [k for k in self._cache.keys() if k.startswith(f"{user_id}:")]
                for key in keys_to_remove:
                    self._cache.pop(key, None)
            else:
                key = self._get_cache_key(user_id, chat_id)
                self._cache.pop(key, None)
    
    # === Оптимизированные методы ===
    
    async def can_send_message(self, user_id: int, chat_id: int) -> bool:
        """ВСЕГДА разрешает отправку сообщения (лимит отключен)."""
        await self._ensure_started()
        return True
    
    async def record_message(self, user_id: int, chat_id: int, message_text: str):
        """Записывает сообщение асинхронно"""
        await self._ensure_started()
        # Добавляем в очередь для батчевой записи
        await self._write_queue.put(("record_message", user_id, chat_id, message_text))
        
        # Инвалидируем кэш
        self._invalidate_cache(user_id, chat_id)
    
    async def _record_message_impl(self, db, user_id: int, chat_id: int, message_text: str):
        """Реализация записи сообщения"""
        current_time = time.time()
        
        # Обновляем время последнего сообщения (сохраняем для статистики, хотя лимит отключен)
        await db.execute(
            """
            INSERT OR REPLACE INTO user_messages (user_id, chat_id, last_sent)
            VALUES (?, ?, ?)
            """,
            (user_id, chat_id, current_time),
        )
        
        # Добавляем в логи
        truncated_message = message_text[:100] + "..." if len(message_text) > 100 else message_text
        await db.execute("""
            INSERT INTO message_logs (user_id, chat_id, message, timestamp)
            VALUES (?, ?, ?, ?)
        """, (user_id, chat_id, truncated_message, current_time))
        
        # Обновляем статистику
        await db.execute("""
            INSERT OR REPLACE INTO user_stats (user_id, total_messages, last_activity)
            VALUES (?, COALESCE((SELECT total_messages FROM user_stats WHERE user_id = ?), 0) + 1, ?)
        """, (user_id, user_id, current_time))

        # Глобальные агрегаты статистики (независимо от логов)
        # Счетчик всех сообщений
        await db.execute(
            """
            INSERT INTO meta (key, value) VALUES ('total_messages', 1)
            ON CONFLICT(key) DO UPDATE SET value = value + 1
            """
        )
        # Метка времени последнего сообщения
        await db.execute(
            """
            INSERT OR REPLACE INTO meta (key, value)
            VALUES ('last_message_ts', ?)
            """,
            (current_time,)
        )
    
    async def get_cooldown_remaining(self, user_id: int, chat_id: int) -> int:
        """Возвращает оставшееся время кулдауна"""
        await self._ensure_started()
        # Лимит отключен — всегда 0
        return 0
    
    async def add_chat(self, chat_id: int, title: str, enabled: bool = True):
        """Добавляет чат"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO chats (chat_id, title, enabled)
                VALUES (?, ?, ?)
            """, (chat_id, title, enabled))
            await db.commit()

    async def upsert_chat_preserve_enabled(self, chat_id: int, title: str):
        """Добавляет чат, если его нет. Если чат уже есть — обновляет только title, не меняя enabled."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO chats (chat_id, title, enabled)
                VALUES (?, ?, 1)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title=excluded.title
                """,
                (chat_id, title),
            )
            await db.commit()
    
    async def get_enabled_chats(self) -> List[ChatInfo]:
        """Возвращает активные чаты"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT chat_id, title, enabled, created_at 
                FROM chats 
                WHERE enabled = 1
                ORDER BY title
            """)
            rows = await cursor.fetchall()
            return [ChatInfo(*row) for row in rows]
    
    async def get_all_chats(self) -> List[ChatInfo]:
        """Возвращает все чаты (включая отключенные)."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT chat_id, title, enabled, created_at
                FROM chats
                ORDER BY title
                """
            )
            rows = await cursor.fetchall()
            return [ChatInfo(*row) for row in rows]
    
    async def get_user_stats(self, user_id: int) -> Optional[UserStats]:
        """Возвращает статистику пользователя"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            # Основная статистика
            cursor = await db.execute("""
                SELECT total_messages, last_activity 
                FROM user_stats 
                WHERE user_id = ?
            """, (user_id,))
            stats_row = await cursor.fetchone()
            
            if not stats_row:
                return None
            
            # Количество избранных
            cursor = await db.execute("""
                SELECT COUNT(*) FROM favorites WHERE user_id = ?
            """, (user_id,))
            favorites_count = (await cursor.fetchone())[0]
            
            # Количество черновиков
            cursor = await db.execute("""
                SELECT COUNT(*) FROM drafts WHERE user_id = ?
            """, (user_id,))
            drafts_count = (await cursor.fetchone())[0]
            
            return UserStats(
                user_id=user_id,
                total_messages=stats_row[0],
                last_activity=stats_row[1],
                favorites_count=favorites_count,
                drafts_count=drafts_count
            )
    
    async def get_message_logs(self, limit: int = 100) -> List[Dict]:
        """Возвращает логи сообщений"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT user_id, chat_id, message, timestamp
                FROM message_logs
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            rows = await cursor.fetchall()
            
            return [
                {
                    'user_id': row[0],
                    'chat_id': row[1],
                    'message': row[2],
                    'timestamp': row[3]
                }
                for row in rows
            ]
    
    async def clear_message_logs(self):
        """Очищает логи сообщений"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM message_logs")
            await db.commit()

    async def get_dm_logs(self, limit: int = 100) -> List[Dict]:
        """Возвращает логи личных сообщений (sender → recipient)."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT sender_id, recipient_id, message, timestamp
                FROM dm_logs
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            return [
                {
                    'sender_id': row[0],
                    'recipient_id': row[1],
                    'message': row[2],
                    'timestamp': row[3],
                }
                for row in rows
            ]

    async def clear_dm_logs(self):
        """Очищает логи личных сообщений."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM dm_logs")
            await db.commit()
    
    async def record_heartbeat(self):
        """Записывает heartbeat"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO meta (key, value)
                VALUES ('last_heartbeat', ?)
            """, (time.time(),))
            await db.commit()
    
    async def record_shutdown(self):
        """Записывает время выключения"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO meta (key, value)
                VALUES ('last_shutdown', ?)
            """, (time.time(),))
            await db.commit()
    
    async def get_last_downtime_bounds(self) -> Tuple[Optional[float], Optional[float]]:
        """Возвращает границы последнего даунтайма"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT key, value FROM meta 
                WHERE key IN ('last_heartbeat', 'last_shutdown')
            """)
            rows = await cursor.fetchall()
            
            heartbeat = None
            shutdown = None
            
            for key, value in rows:
                if key == 'last_heartbeat':
                    heartbeat = value
                elif key == 'last_shutdown':
                    shutdown = value
            
            return heartbeat, shutdown
    
    async def get_all_user_ids(self) -> List[int]:
        """Возвращает все ID пользователей"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT DISTINCT user_id FROM user_stats")
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def get_active_user_ids(self, active_within_seconds: int = 60*60*24*180) -> List[int]:
        """Возвращает ID активных пользователей за период (по last_activity)."""
        await self._ensure_started()
        threshold = time.time() - active_within_seconds
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT DISTINCT user_id FROM user_stats WHERE last_activity >= ?",
                (threshold,)
            )
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def count_total_users(self) -> int:
        """Количество уникальных пользователей (по user_stats)."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(DISTINCT user_id) FROM user_stats")
            row = await cursor.fetchone()
            return int(row[0] if row and row[0] is not None else 0)

    async def count_active_users(self, active_within_seconds: int = 60*60*24*30) -> int:
        """Количество активных пользователей за период (по last_activity)."""
        await self._ensure_started()
        threshold = time.time() - active_within_seconds
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT COUNT(DISTINCT user_id) FROM user_stats WHERE last_activity >= ?",
                (threshold,)
            )
            row = await cursor.fetchone()
            return int(row[0] if row and row[0] is not None else 0)

    async def count_total_messages(self) -> int:
        """Общее количество сообщений (агрегат из meta, не зависит от логов)."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT value FROM meta WHERE key = 'total_messages'")
            row = await cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0

    async def get_last_message_time(self) -> Optional[float]:
        """Метка времени последнего сообщения (из meta), либо None."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT value FROM meta WHERE key = 'last_message_ts'")
            row = await cursor.fetchone()
            return float(row[0]) if row and row[0] is not None else None

    # === Баны ===
    async def ban_user_by_id(self, user_id: int, reason: str = ""):
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO bans (user_id, reason, banned_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason, banned_at=excluded.banned_at
                """,
                (user_id, reason, time.time()),
            )
            await db.commit()

    async def ban_user_by_username(self, username: str, reason: str = ""):
        await self._ensure_started()
        normalized = username.lstrip('@').lower() if username else None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO bans (username, reason, banned_at)
                VALUES (?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET reason=excluded.reason, banned_at=excluded.banned_at
                """,
                (normalized, reason, time.time()),
            )
            await db.commit()

    async def ban_user(self, user_id: Optional[int], username: Optional[str], reason: str = ""):
        """Бан с одновременной привязкой id и username (если оба известны)."""
        await self._ensure_started()
        normalized = username.lstrip('@').lower() if username else None
        async with aiosqlite.connect(self.db_path) as db:
            if user_id is not None:
                await db.execute(
                    """
                    INSERT INTO bans (user_id, username, reason, banned_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, reason=excluded.reason, banned_at=excluded.banned_at
                    """,
                    (user_id, normalized, reason, time.time()),
                )
            elif normalized is not None:
                await db.execute(
                    """
                    INSERT INTO bans (username, reason, banned_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(username) DO UPDATE SET reason=excluded.reason, banned_at=excluded.banned_at
                    """,
                    (normalized, reason, time.time()),
                )
            await db.commit()

    async def unban_user_by_id(self, user_id: int):
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM bans WHERE user_id = ?", (user_id,))
            await db.commit()

    async def unban_user_by_username(self, username: str):
        await self._ensure_started()
        normalized = username.lstrip('@').lower() if username else None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM bans WHERE lower(username) = lower(?)", (normalized,))
            await db.commit()

    async def is_user_banned(self, user_id: Optional[int], username: Optional[str]) -> Tuple[bool, Optional[str]]:
        await self._ensure_started()
        normalized = username.lstrip('@').lower() if username else None
        if user_id is None and not normalized:
            return False, None
        async with aiosqlite.connect(self.db_path) as db:
            if user_id is not None and normalized:
                cursor = await db.execute(
                    "SELECT reason FROM bans WHERE user_id = ? OR lower(username) = lower(?) LIMIT 1",
                    (user_id, normalized),
                )
            elif user_id is not None:
                cursor = await db.execute(
                    "SELECT reason FROM bans WHERE user_id = ? LIMIT 1",
                    (user_id,),
                )
            else:
                cursor = await db.execute(
                    "SELECT reason FROM bans WHERE lower(username) = lower(?) LIMIT 1",
                    (normalized,),
                )
            row = await cursor.fetchone()
            return (True, row[0]) if row else (False, None)

    async def list_bans(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Optional[str]]]:
        """Возвращает список банов (username, user_id, reason, banned_at)."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT user_id, username, reason, banned_at FROM bans ORDER BY banned_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            rows = await cursor.fetchall()
            return [
                {
                    'user_id': row[0],
                    'username': row[1],
                    'reason': row[2],
                    'banned_at': row[3],
                }
                for row in rows
            ]

    async def count_bans(self) -> int:
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM bans")
            row = await cursor.fetchone()
            return int(row[0] if row and row[0] is not None else 0)

    # === Кэш профилей пользователей ===
    async def get_usernames_cached(self, user_ids: List[int]) -> Dict[int, Dict[str, Optional[str]]]:
        """Возвращает кэшированные профили пользователей для списка user_ids."""
        await self._ensure_started()
        if not user_ids:
            return {}
        async with aiosqlite.connect(self.db_path) as db:
            placeholders = ",".join(["?"] * len(user_ids))
            cursor = await db.execute(
                f"SELECT user_id, username, first_name, last_name FROM user_cache WHERE user_id IN ({placeholders})",
                tuple(user_ids),
            )
            rows = await cursor.fetchall()
            return {
                row[0]: {"username": row[1], "first_name": row[2], "last_name": row[3]}
                for row in rows
            }

    async def get_user_ids_by_usernames_cached(self, usernames: List[str]) -> Dict[str, Optional[int]]:
        """Возвращает user_id по username из кэша (ключи в lower без @)."""
        await self._ensure_started()
        if not usernames:
            return {}
        normalized = [u.lstrip('@').lower() for u in usernames if u]
        if not normalized:
            return {}
        async with aiosqlite.connect(self.db_path) as db:
            placeholders = ",".join(["?"] * len(normalized))
            cursor = await db.execute(
                f"SELECT lower(username), user_id FROM user_cache WHERE lower(username) IN ({placeholders})",
                tuple(normalized),
            )
            rows = await cursor.fetchall()
            return {row[0]: row[1] for row in rows}

    async def merge_ban(self, user_id: Optional[int], username: Optional[str], reason: Optional[str] = None):
        """Безопасно объединяет баны по user_id и/или username.

        Логика:
        - Если известны ОДНО из полей (только id или только username) — просто upsert этой записи.
          Ничего не удаляем, чтобы не потерять «половинчатый» бан.
        - Если известны ОБА поля — сначала удаляем возможную «вторую половину» (username-only),
          затем upsert по user_id с установкой username и reason.
        """
        await self._ensure_started()
        norm = username.lstrip('@').lower() if username else None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN")
            try:
                current_ts = time.time()
                # Оба идентификатора известны: склеиваем надёжно
                if user_id is not None and norm is not None:
                    # Удаляем возможную запись-тень по одному username (user_id IS NULL),
                    # чтобы избежать конфликта уникальности по username
                    await db.execute(
                        "DELETE FROM bans WHERE username = ? AND (user_id IS NULL OR user_id != ?)",
                        (norm, user_id),
                    )
                    # Апсерт по user_id с выставлением username и reason
                    await db.execute(
                        """
                        INSERT INTO bans (user_id, username, reason, banned_at)
                        VALUES (?, ?, COALESCE(?, reason), ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            username=COALESCE(excluded.username, username),
                            reason=COALESCE(excluded.reason, reason),
                            banned_at=excluded.banned_at
                        """,
                        (user_id, norm, reason, current_ts),
                    )
                # Известен только user_id → поддерживаем запись по id
                elif user_id is not None:
                    await db.execute(
                        """
                        INSERT INTO bans (user_id, reason, banned_at)
                        VALUES (?, COALESCE(?, reason), ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            reason=COALESCE(excluded.reason, reason),
                            banned_at=excluded.banned_at
                        """,
                        (user_id, reason, current_ts),
                    )
                # Известен только username → поддерживаем запись по username
                elif norm is not None:
                    await db.execute(
                        """
                        INSERT INTO bans (username, reason, banned_at)
                        VALUES (?, COALESCE(?, reason), ?)
                        ON CONFLICT(username) DO UPDATE SET
                            reason=COALESCE(excluded.reason, reason),
                            banned_at=excluded.banned_at
                        """,
                        (norm, reason, current_ts),
                    )

                await db.commit()
            except Exception:
                await db.rollback()
                raise

    async def upsert_user_profile(self, user_id: int, username: Optional[str], first_name: Optional[str], last_name: Optional[str]):
        """Сохраняет/обновляет кэш профиля пользователя."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO user_cache (user_id, username, first_name, last_name, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username=excluded.username,
                    first_name=excluded.first_name,
                    last_name=excluded.last_name,
                    updated_at=excluded.updated_at
                """,
                (user_id, username, first_name, last_name, time.time()),
            )
            await db.commit()
    
    # Методы для совместимости со старым API
    async def get_user_settings(self, user_id: int) -> Dict:
        """Получает настройки пользователя"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT language, timezone FROM user_settings WHERE user_id = ?
            """, (user_id,))
            row = await cursor.fetchone()
            
            if row:
                return {'language': row[0], 'timezone': row[1]}
            else:
                # Создаем настройки по умолчанию
                await db.execute("""
                    INSERT INTO user_settings (user_id, language, timezone)
                    VALUES (?, 'ru', 'Europe/Moscow')
                """, (user_id,))
                await db.commit()
                return {'language': 'ru', 'timezone': 'Europe/Moscow'}
    
    async def save_user_settings(self, user_id: int, settings: Dict):
        """Сохраняет настройки пользователя"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO user_settings (user_id, language, timezone)
                VALUES (?, ?, ?)
            """, (user_id, settings.get('language', 'ru'), settings.get('timezone', 'Europe/Moscow')))
            await db.commit()
    
    async def save_draft(self, user_id: int, chat_id: int, text: str):
        """Сохраняет черновик"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO drafts (user_id, chat_id, text, timestamp)
                VALUES (?, ?, ?, ?)
            """, (user_id, chat_id, text, time.time()))
            await db.commit()
    
    async def get_draft(self, user_id: int, chat_id: int) -> Optional[str]:
        """Получает черновик"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT text FROM drafts WHERE user_id = ? AND chat_id = ?
            """, (user_id, chat_id))
            row = await cursor.fetchone()
            return row[0] if row else None
    
    async def delete_draft(self, user_id: int, chat_id: int):
        """Удаляет черновик"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                DELETE FROM drafts WHERE user_id = ? AND chat_id = ?
            """, (user_id, chat_id))
            await db.commit()
    
    async def get_user_drafts(self, user_id: int) -> List[Dict]:
        """Получает все черновики пользователя"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT d.chat_id, d.text, d.timestamp, c.title
                FROM drafts d
                LEFT JOIN chats c ON d.chat_id = c.chat_id
                WHERE d.user_id = ?
                ORDER BY d.timestamp DESC
            """, (user_id,))
            rows = await cursor.fetchall()
            
            return [
                {
                    'chat_id': row[0],
                    'text': row[1],
                    'timestamp': row[2],
                    'chat_title': row[3] or f"Чат {row[0]}"
                }
                for row in rows
            ]
    
    async def add_favorite(self, user_id: int, chat_id: int):
        """Добавляет чат в избранное"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR IGNORE INTO favorites (user_id, chat_id)
                VALUES (?, ?)
            """, (user_id, chat_id))
            await db.commit()
    
    async def remove_favorite(self, user_id: int, chat_id: int):
        """Удаляет чат из избранного"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                DELETE FROM favorites WHERE user_id = ? AND chat_id = ?
            """, (user_id, chat_id))
            await db.commit()
    
    async def get_user_favorites(self, user_id: int) -> List[Dict]:
        """Получает избранные чаты пользователя"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT f.chat_id, c.title, f.added_at
                FROM favorites f
                LEFT JOIN chats c ON f.chat_id = c.chat_id
                WHERE f.user_id = ?
                ORDER BY f.added_at DESC
            """, (user_id,))
            rows = await cursor.fetchall()
            
            return [
                {
                    'chat_id': row[0],
                    'title': row[1] or f"Чат {row[0]}",
                    'added_at': row[2]
                }
                for row in rows
            ]
    
    async def is_favorite(self, user_id: int, chat_id: int) -> bool:
        """Проверяет, является ли чат избранным"""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT 1 FROM favorites WHERE user_id = ? AND chat_id = ?
            """, (user_id, chat_id))
            return await cursor.fetchone() is not None

    async def is_chat_enabled(self, chat_id: int) -> bool:
        """Возвращает True, если чат включён или не известен; False — если явно отключён."""
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT enabled FROM chats WHERE chat_id = ? LIMIT 1",
                (chat_id,),
            )
            row = await cursor.fetchone()
            if row is None:
                # Если чат ещё не в таблице — считаем включённым по умолчанию
                return True
            return bool(row[0])

    # === Личные сообщения / приватность ===
    async def set_dm_allowed(self, user_id: int, allowed: bool):
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO dm_settings (user_id, allow_dm, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    allow_dm=excluded.allow_dm,
                    updated_at=excluded.updated_at
                """,
                (user_id, 1 if allowed else 0, time.time()),
            )
            await db.commit()

    async def is_dm_allowed(self, user_id: int) -> bool:
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT allow_dm FROM dm_settings WHERE user_id = ?",
                (user_id,),
            )
            row = await cursor.fetchone()
            # По умолчанию считаем ВКЛ (если записи нет)
            return bool(row[0]) if row is not None else True

    async def list_dm_candidates(self, sender_id: int, limit: int = 20, offset: int = 0, min_user_id: int = 100000) -> List[Dict]:
        """Пользователи, включившие ЛС (allow_dm), не забанены, кроме самого отправителя.

        Источник: объединение `user_cache` и `user_stats`, чтобы список был максимально полным.
        Сортировка: по `updated_at` из cache или по `last_activity` из stats (что доступно).
        """
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT u.user_id
                FROM (
                    SELECT uc.user_id AS user_id, uc.updated_at AS sort_ts
                    FROM user_cache uc
                    LEFT JOIN dm_settings ds ON ds.user_id = uc.user_id
                    LEFT JOIN bans b ON b.user_id = uc.user_id
                    WHERE COALESCE(ds.allow_dm, 1) = 1
                      AND uc.user_id != ?
                      AND b.user_id IS NULL
                    UNION
                    SELECT us.user_id AS user_id, us.last_activity AS sort_ts
                    FROM user_stats us
                    LEFT JOIN dm_settings ds ON ds.user_id = us.user_id
                    LEFT JOIN bans b ON b.user_id = us.user_id
                    WHERE COALESCE(ds.allow_dm, 1) = 1
                      AND us.user_id != ?
                      AND b.user_id IS NULL
                ) u
                WHERE u.user_id >= ?
                GROUP BY u.user_id
                ORDER BY MAX(u.sort_ts) DESC
                LIMIT ? OFFSET ?
                """,
                (sender_id, sender_id, min_user_id, limit, offset),
            )
            rows = await cursor.fetchall()
            user_ids = [r[0] for r in rows]
            if not user_ids:
                return []
            placeholders = ",".join(["?"] * len(user_ids))
            cursor = await db.execute(
                f"SELECT user_id, username, first_name, last_name FROM user_cache WHERE user_id IN ({placeholders})",
                tuple(user_ids),
            )
            cache_rows = await cursor.fetchall()
            name_by_id: Dict[int, str] = {}
            for uid, username, first_name, last_name in cache_rows:
                if username:
                    name_by_id[uid] = f"@{username}"
                else:
                    full_name = f"{first_name or ''} {last_name or ''}".strip()
                    name_by_id[uid] = full_name or str(uid)
            return [
                {'user_id': uid, 'label': name_by_id.get(uid, str(uid))}
                for uid in user_ids
            ]

    async def save_dm_message(self, sender_id: int, recipient_id: int, message_text: str):
        await self._ensure_started()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO dm_logs (sender_id, recipient_id, message, timestamp) VALUES (?, ?, ?, ?)",
                (sender_id, recipient_id, message_text, time.time()),
            )
            await db.commit()

    async def cleanup_invalid_users(self, min_user_id: int = 100000) -> Dict[str, int]:
        """Удаляет аномальные записи пользователей с маленькими user_id из всех таблиц.

        Возвращает словарь с количеством удалённых записей по таблицам.
        """
        await self._ensure_started()
        removed: Dict[str, int] = {}
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN")
            try:
                async def count_and_delete(table: str, column: str = "user_id") -> int:
                    cur = await db.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} < ?", (min_user_id,))
                    cnt_row = await cur.fetchone()
                    cnt = int(cnt_row[0] or 0)
                    if cnt > 0:
                        await db.execute(f"DELETE FROM {table} WHERE {column} < ?", (min_user_id,))
                    removed[table] = cnt
                    return cnt

                # Простые таблицы по user_id
                await count_and_delete("user_stats")
                await count_and_delete("user_settings")
                await count_and_delete("favorites")
                await count_and_delete("drafts")
                await count_and_delete("user_messages")
                await count_and_delete("dm_settings")
                await count_and_delete("user_cache")
                await count_and_delete("bans")

                # message_logs по user_id
                await count_and_delete("message_logs", "user_id")

                # dm_logs по sender_id и recipient_id
                cur = await db.execute("SELECT COUNT(*) FROM dm_logs WHERE sender_id < ? OR recipient_id < ?", (min_user_id, min_user_id))
                cnt_row = await cur.fetchone()
                cnt = int(cnt_row[0] or 0)
                if cnt > 0:
                    await db.execute("DELETE FROM dm_logs WHERE sender_id < ? OR recipient_id < ?", (min_user_id, min_user_id))
                removed["dm_logs"] = cnt

                await db.commit()
            except Exception:
                await db.rollback()
                raise
        return removed

    async def preview_cleanup_invalid_users(self, min_user_id: int = 100000) -> Dict[str, int]:
        """Подсчёт записей, которые будут удалены при cleanup_invalid_users, без удаления."""
        await self._ensure_started()
        preview: Dict[str, int] = {}
        async with aiosqlite.connect(self.db_path) as db:
            async def count_where(table: str, column: str = "user_id") -> int:
                cur = await db.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} < ?", (min_user_id,))
                row = await cur.fetchone()
                return int(row[0] or 0)

            preview["user_stats"] = await count_where("user_stats")
            preview["user_settings"] = await count_where("user_settings")
            preview["favorites"] = await count_where("favorites")
            preview["drafts"] = await count_where("drafts")
            preview["user_messages"] = await count_where("user_messages")
            preview["dm_settings"] = await count_where("dm_settings")
            preview["user_cache"] = await count_where("user_cache")
            preview["bans"] = await count_where("bans")
            cur = await db.execute("SELECT COUNT(*) FROM message_logs WHERE user_id < ?", (min_user_id,))
            row = await cur.fetchone()
            preview["message_logs"] = int(row[0] or 0)
            cur = await db.execute("SELECT COUNT(*) FROM dm_logs WHERE sender_id < ? OR recipient_id < ?", (min_user_id, min_user_id))
            row = await cur.fetchone()
            preview["dm_logs"] = int(row[0] or 0)
        return preview

    async def search_dm_candidates(self, sender_id: int, query: str, active_within_seconds: int = 60*60*24*180, limit: int = 20, offset: int = 0, min_user_id: int = 100000) -> List[Dict]:
        """Поиск кандидатов по @username, имени/фамилии из кэша или user_id. Возвращает даже если кандидат не активен, но включил ЛС и присутствует в user_cache/user_settings/user_stats."""
        await self._ensure_started()
        threshold = time.time() - active_within_seconds
        q = (query or '').strip()
        async with aiosqlite.connect(self.db_path) as db:
            # Если чистое число — искать по user_id напрямую
            if q.isdigit():
                cursor = await db.execute(
                    """
                    SELECT us.user_id
                    FROM user_stats us
                    LEFT JOIN dm_settings ds ON ds.user_id = us.user_id
                    LEFT JOIN bans b ON b.user_id = us.user_id
                    WHERE COALESCE(ds.allow_dm, 1) = 1
                      AND us.user_id != ?
                      AND b.user_id IS NULL
                      AND us.last_activity >= ?
                      AND us.user_id = ?
                      AND us.user_id >= ?
                    ORDER BY us.last_activity DESC
                    LIMIT ? OFFSET ?
                    """,
                    (sender_id, threshold, int(q), min_user_id, limit, offset),
                )
            else:
                like = f"%{q.lstrip('@').lower()}%"
                # Ищем в user_cache независимо от свежей активности, но учитывая allow_dm и баны
                cursor = await db.execute(
                    """
                    SELECT uc.user_id
                    FROM user_cache uc
                    LEFT JOIN dm_settings ds ON ds.user_id = uc.user_id
                    LEFT JOIN bans b ON b.user_id = uc.user_id
                    WHERE COALESCE(ds.allow_dm, 1) = 1
                      AND uc.user_id != ?
                      AND b.user_id IS NULL
                      AND uc.user_id >= ?
                      AND (
                           lower(COALESCE(uc.username, '')) LIKE ?
                        OR lower(COALESCE(uc.first_name, '')) LIKE ?
                        OR lower(COALESCE(uc.last_name, '')) LIKE ?
                      )
                    ORDER BY uc.updated_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    (sender_id, min_user_id, like, like, like, limit, offset),
                )
            rows = await cursor.fetchall()
            user_ids = [r[0] for r in rows]
            if not user_ids:
                return []
            placeholders = ",".join(["?"] * len(user_ids))
            cursor = await db.execute(
                f"SELECT user_id, username, first_name, last_name FROM user_cache WHERE user_id IN ({placeholders})",
                tuple(user_ids),
            )
            cache_rows = await cursor.fetchall()
            name_by_id: Dict[int, str] = {}
            for uid, username, first_name, last_name in cache_rows:
                if username:
                    name_by_id[uid] = f"@{username}"
                else:
                    full_name = f"{first_name or ''} {last_name or ''}".strip()
                    name_by_id[uid] = full_name or str(uid)
            return [
                {'user_id': uid, 'label': name_by_id.get(uid, str(uid))}
                for uid in user_ids
            ]
