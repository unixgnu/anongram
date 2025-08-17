import asyncio
import os
import logging
from logging.handlers import RotatingFileHandler
import time
import signal
import sys
from contextlib import asynccontextmanager
from typing import Dict, Optional
from collections import defaultdict, deque
from dataclasses import dataclass, field
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram import types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
import redis.asyncio as redis

from config import BOT_TOKEN, ADMIN_ID
from database_optimized import OptimizedDatabase
from handlers_optimized import router
from config import LONG_DOWNTIME_THRESHOLD

# Глобальная переменная для доступа к экземпляру бота из handlers
bot_instance = None

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        RotatingFileHandler('bot.log', maxBytes=5_000_000, backupCount=5, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Фильтр логов для подавления TelegramForbiddenError
class _AiogramForbiddenFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            exc_type, exc_value, _ = record.exc_info
            if exc_type and issubclass(exc_type, TelegramForbiddenError):
                return False
            if isinstance(exc_value, TelegramForbiddenError):
                return False
        message = record.getMessage() if hasattr(record, 'getMessage') else str(record.msg)
        if message and 'bot was blocked by the user' in message:
            return False
        return True

logging.getLogger('aiogram.event').addFilter(_AiogramForbiddenFilter())
logging.getLogger('aiogram.dispatcher').addFilter(_AiogramForbiddenFilter())

@dataclass
class RateLimitInfo:
    """Информация о rate limiting для пользователя"""
    requests: deque = field(default_factory=lambda: deque(maxlen=10))
    last_reset: float = field(default_factory=time.time)
    
    def is_allowed(self) -> bool:
        """Проверяет, разрешен ли запрос"""
        now = time.time()
        
        # Сбрасываем счетчик каждый час
        if now - self.last_reset > 3600:
            self.requests.clear()
            self.last_reset = now
        
        # Удаляем старые запросы (старше 1 минуты)
        while self.requests and now - self.requests[0] > 60:
            self.requests.popleft()
        
        # Разрешаем максимум 10 запросов в минуту
        return len(self.requests) < 10
    
    def add_request(self):
        """Добавляет запрос"""
        self.requests.append(time.time())

class PerformanceMonitor:
    """Мониторинг производительности"""
    
    def __init__(self):
        self.request_times = deque(maxlen=1000)
        self.error_counts = defaultdict(int)
        self.start_time = time.time()
        self.total_requests = 0
        self.successful_requests = 0
    
    def record_request(self, duration: float, success: bool = True):
        """Записывает метрику запроса"""
        self.request_times.append(duration)
        self.total_requests += 1
        if success:
            self.successful_requests += 1
    
    def record_error(self, error_type: str):
        """Записывает ошибку"""
        self.error_counts[error_type] += 1
    
    def get_stats(self) -> Dict:
        """Возвращает статистику"""
        if not self.request_times:
            return {}
        
        uptime = time.time() - self.start_time
        avg_response_time = sum(self.request_times) / len(self.request_times)
        p95_response_time = sorted(self.request_times)[int(len(self.request_times) * 0.95)]
        
        return {
            'uptime_seconds': uptime,
            'total_requests': self.total_requests,
            'successful_requests': self.successful_requests,
            'success_rate': self.successful_requests / self.total_requests if self.total_requests > 0 else 0,
            'avg_response_time': avg_response_time,
            'p95_response_time': p95_response_time,
            'requests_per_second': self.total_requests / uptime if uptime > 0 else 0,
            'error_counts': dict(self.error_counts)
        }

class OptimizedBot:
    """Оптимизированный бот с улучшенной архитектурой"""
    
    def __init__(self):
        self.bot: Optional[Bot] = None
        self.dp: Optional[Dispatcher] = None
        self.db: Optional[OptimizedDatabase] = None
        self.monitor = PerformanceMonitor()
        self.rate_limits: Dict[int, RateLimitInfo] = defaultdict(RateLimitInfo)
        self.shutdown_event = asyncio.Event()
        
        # Настройки
        self.heartbeat_interval = 30
        self.cleanup_interval = 300  # 5 минут
        self.max_concurrent_requests = 100
        self.semaphore = asyncio.Semaphore(self.max_concurrent_requests)
        self.bot_username: Optional[str] = None
        
        # Глобальная ссылка на экземпляр для доступа из handlers
        global bot_instance
        bot_instance = self
    
    async def initialize(self):
        """Инициализация бота"""
        if not BOT_TOKEN:
            logger.error("Не указан токен бота! Добавьте BOT_TOKEN в .env файл")
            return False
        
        try:
            # Инициализация базы данных
            self.db = OptimizedDatabase()
            
            # Инициализация бота (используем настройки по умолчанию для совместимости)
            self.bot = Bot(token=BOT_TOKEN)
            
            # Выбор storage: по умолчанию MemoryStorage.
            storage = MemoryStorage()
            redis_url = os.getenv("REDIS_URL")
            if redis_url:
                try:
                    client = redis.from_url(
                        redis_url,
                        socket_connect_timeout=0.3,
                        socket_timeout=0.3,
                    )
                    await client.ping()
                    storage = RedisStorage.from_url(redis_url)
                    logger.info(f"Используется Redis storage: {redis_url}")
                except Exception as e:
                    logger.info(f"Redis недоступен ({e!s}), используем MemoryStorage")
            
            # Инициализация диспетчера
            self.dp = Dispatcher(storage=storage)
            self.dp.include_router(router)
            
            # Настройка middleware для rate limiting и мониторинга
            self.dp.message.middleware(self.rate_limit_middleware)
            self.dp.callback_query.middleware(self.rate_limit_middleware)
            
            # Узнаём username бота для формирования ссылки
            try:
                me = await self.bot.get_me()
                self.bot_username = getattr(me, 'username', None)
            except Exception:
                self.bot_username = None

            logger.info("Бот успешно инициализирован")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка инициализации бота: {e}")
            return False
    
    async def rate_limit_middleware(self, handler, event, data):
        """Middleware: проверка бана + сбор метрик и защита по семафору."""
        # Блокируем забаненных пользователей и игнорируем отключённые чаты
        try:
            user = getattr(event, 'from_user', None)
            chat = getattr(event, 'chat', None)
            if chat is None:
                # Для CallbackQuery и некоторых событий чат лежит в message.chat
                message_obj = getattr(event, 'message', None)
                chat = getattr(message_obj, 'chat', None)
            if user and self.db:
                # Обновляем кэш профиля и связываем возможные половинчатые баны
                try:
                    await self.db.upsert_user_profile(
                        getattr(user, 'id', 0),
                        getattr(user, 'username', None),
                        getattr(user, 'first_name', None),
                        getattr(user, 'last_name', None),
                    )
                    await self.db.merge_ban(getattr(user, 'id', None), getattr(user, 'username', None))
                except Exception:
                    pass
                banned, reason = await self.db.is_user_banned(getattr(user, 'id', None), getattr(user, 'username', None))
                if banned:
                    text = "🚫 Доступ запрещен. Вы нарушили правила общения."
                    if reason:
                        text = f"🚫 Доступ запрещен. Причина: {reason}"
                    if hasattr(event, 'answer'):
                        try:
                            await event.answer(text)
                        except Exception:
                            pass
                    return
            # Если событие из чата и чат отключен — игнорируем полностью
            if chat and self.db:
                try:
                    chat_id_value = getattr(chat, 'id', None)
                    enabled = await self.db.is_chat_enabled(chat_id_value)
                    if not enabled:
                        return
                except Exception:
                    pass

            # Если событие НЕ из личного чата — игнорируем его полностью (только ЛС)
            try:
                chat_type = getattr(getattr(event, 'chat', None), 'type', None)
                if chat_type is None:
                    message_obj = getattr(event, 'message', None)
                    chat_type = getattr(getattr(message_obj, 'chat', None), 'type', None)
                if chat_type and chat_type != 'private':
                    return
            except Exception:
                pass
        except Exception:
            # Не блокируем основную логику при сбое проверки
            pass

        # Дальше обычная обёртка
        async with self.semaphore:
            start_time = time.time()
            try:
                result = await handler(event, data)
                self.monitor.record_request(time.time() - start_time, True)
                return result
            except Exception as e:
                self.monitor.record_request(time.time() - start_time, False)
                self.monitor.record_error(type(e).__name__)
                raise
    
    async def heartbeat_task(self):
        """Задача для heartbeat"""
        while not self.shutdown_event.is_set():
            try:
                if self.db:
                    await self.db.record_heartbeat()
            except Exception as e:
                logger.error(f"Ошибка heartbeat: {e}")
            
            await asyncio.sleep(self.heartbeat_interval)
    
    async def cleanup_task(self):
        """Задача для очистки старых данных"""
        while not self.shutdown_event.is_set():
            try:
                # Очищаем старые rate limit данные
                now = time.time()
                keys_to_remove = []
                
                for user_id, rate_limit in self.rate_limits.items():
                    if now - rate_limit.last_reset > 7200:  # 2 часа
                        keys_to_remove.append(user_id)
                
                for key in keys_to_remove:
                    del self.rate_limits[key]
                
                # Логируем статистику каждые 5 минут
                stats = self.monitor.get_stats()
                if stats:
                    logger.info(f"Статистика производительности: {stats}")
                
            except Exception as e:
                logger.error(f"Ошибка cleanup: {e}")
            
            await asyncio.sleep(self.cleanup_interval)
    
    async def notify_after_startup(self):
        """Уведомление пользователей после запуска"""
        if not self.db or not self.bot:
            return
        
        try:
            # Проверяем даунтайм
            last_heartbeat, last_shutdown = await self.db.get_last_downtime_bounds()
            now = time.time()
            
            downtime_seconds = 0
            if last_heartbeat:
                downtime_seconds = max(0, now - last_heartbeat)
            
            # Если даунтайм был долгим, уведомляем пользователей
            if downtime_seconds >= LONG_DOWNTIME_THRESHOLD:
                user_ids = await self.db.get_all_user_ids()
                
                if user_ids:
                    text = "Бот снова онлайн. Извини за долгую недоступность — уже всё работает."
                    
                    # Отправляем уведомления батчами
                    batch_size = 10
                    for i in range(0, len(user_ids), batch_size):
                        batch = user_ids[i:i + batch_size]
                        
                        tasks = []
                        for uid in batch:
                            task = self.send_message_safe(uid, text)
                            tasks.append(task)
                        
                        # Выполняем батч с ограничением
                        await asyncio.gather(*tasks, return_exceptions=True)
                        await asyncio.sleep(1)  # Пауза между батчами
                        
        except Exception as e:
            logger.error(f"Ошибка уведомления после запуска: {e}")

    async def _can_send_dm_silent(self, user_id: Optional[int]) -> bool:
        """Проверяет, может ли бот написать пользователю в ЛС, не оставляя следов."""
        if not user_id:
            return False
        try:
            # Предпочтительно отправляем action, чтобы не оставлять сообщение
            await self.bot.send_chat_action(user_id, 'typing')  # type: ignore
            return True
        except TelegramForbiddenError:
            return False
        except Exception:
            # На некоторых клиентах send_chat_action может не работать — не блокируем по ошибке
            try:
                msg = await self.bot.send_message(user_id, "✓", disable_notification=True)
                try:
                    await self.bot.delete_message(user_id, msg.message_id)
                except Exception:
                    pass
                return True
            except TelegramForbiddenError:
                return False
            except Exception:
                return False
    
    async def send_message_safe(self, user_id: int, text: str) -> bool:
        """Безопасная отправка сообщения с обработкой ошибок"""
        try:
            await self.bot.send_message(user_id, text)
            return True
        except TelegramForbiddenError:
            # Пользователь заблокировал бота
            return False
        except TelegramRetryAfter as e:
            # Превышен лимит запросов
            await asyncio.sleep(e.retry_after)
            return False
        except Exception as e:
            logger.error(f"Ошибка отправки сообщения пользователю {user_id}: {e}")
            return False
    
    async def start(self):
        """Запуск бота"""
        if not await self.initialize():
            return
        
        logger.info("Бот запускается...")
        
        try:
            # Запускаем фоновые задачи
            heartbeat_task = asyncio.create_task(self.heartbeat_task())
            cleanup_task = asyncio.create_task(self.cleanup_task())
            notify_task = asyncio.create_task(self.notify_after_startup())
            
            # Запускаем polling
            await self.dp.start_polling(self.bot)
            
        except KeyboardInterrupt:
            logger.info("Получен сигнал остановки")
        except Exception as e:
            logger.error(f"Ошибка при работе бота: {e}")
        finally:
            await self.shutdown()
    
    async def shutdown(self):
        """Корректное завершение работы"""
        logger.info("Завершение работы бота...")
        
        # Устанавливаем флаг завершения
        self.shutdown_event.set()
        
        try:
            # Записываем время выключения
            if self.db:
                await self.db.record_shutdown()
                # Корректно закрываем фоновые задачи БД
                try:
                    await self.db.close()
                except Exception as e:
                    logger.error(f"Ошибка закрытия БД: {e}")
            
            # Закрываем соединения
            if self.bot:
                await self.bot.session.close()
            
            logger.info("Бот остановлен")
            
        except Exception as e:
            logger.error(f"Ошибка при завершении работы: {e}")

def signal_handler(signum, frame):
    """Обработчик сигналов для корректного завершения"""
    logger.info(f"Получен сигнал {signum}")
    sys.exit(0)

async def main():
    """Основная функция"""
    # Настройка обработчиков сигналов
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Создание и запуск бота
    bot = OptimizedBot()
    await bot.start()

if __name__ == "__main__":
    asyncio.run(main())
