import time
import re
from datetime import datetime, timedelta
from typing import Optional

def create_progress_bar(current: int, total: int, width: int = 20) -> str:
    """Создает текстовый прогресс-бар"""
    if total == 0:
        return "█" * width
    
    progress = int((current / total) * width)
    bar = "█" * progress + "░" * (width - progress)
    return f"[{bar}] {current}/{total}"

def format_time_remaining(seconds: int) -> str:
    """Форматирует оставшееся время в человекочитаемом виде"""
    if seconds <= 0:
        return "Готово!"
    
    minutes = seconds // 60
    remaining_seconds = seconds % 60
    
    if minutes > 0:
        if remaining_seconds > 0:
            return f"{minutes} мин. {remaining_seconds} сек."
        else:
            return f"{minutes} мин."
    else:
        return f"{remaining_seconds} сек."

def format_timestamp(timestamp: float, timezone: str = 'Europe/Moscow') -> str:
    """Форматирует временную метку"""
    try:
        dt = datetime.fromtimestamp(timestamp)
        return dt.strftime('%d.%m.%Y %H:%M')
    except:
        return "Неизвестно"

def validate_message(text: str, max_length: int = 4096) -> tuple[bool, Optional[str]]:
    """Проверяет сообщение на валидность"""
    if not text or not text.strip():
        return False, "Сообщение не может быть пустым"
    
    if len(text) > max_length:
        return False, f"Сообщение слишком длинное (максимум {max_length} символов)"
    
    # Проверяем на спам-слова (можно расширить)
    spam_words = ['спам', 'реклама', 'купить', 'продать']
    text_lower = text.lower()
    
    for word in spam_words:
        if word in text_lower:
            return False, "Сообщение содержит запрещенные слова"
    
    return True, None

from config import SPAM_COOLDOWN

def create_cooldown_progress_bar(remaining_seconds: int, total_seconds: int = None) -> str:
    """Создает прогресс-бар для кулдауна"""
    if total_seconds is None:
        total_seconds = SPAM_COOLDOWN
    if remaining_seconds <= 0:
        return "✅ Готово к отправке!"
    
    progress = 1 - (remaining_seconds / total_seconds)
    bar_width = 15
    filled = int(progress * bar_width)
    
    bar = "█" * filled + "░" * (bar_width - filled)
    time_str = format_time_remaining(remaining_seconds)
    
    return f"⏳ {bar} {time_str}"

def format_user_stats(stats: dict) -> str:
    """Форматирует статистику пользователя"""
    total_messages = stats.get('total_messages', 0)
    last_activity = stats.get('last_activity', 0)
    
    if last_activity > 0:
        last_activity_str = format_timestamp(last_activity)
    else:
        last_activity_str = "Никогда"
    
    return f"""📊 Статистика:
📨 Сообщений: {total_messages}
🕐 Последняя активность: {last_activity_str}"""

def create_message_preview(text: str, max_preview_length: int = 100) -> str:
    """Создает предварительный просмотр сообщения"""
    if len(text) <= max_preview_length:
        return text
    
    return text[:max_preview_length] + "..."

def sanitize_text(text: str) -> str:
    """Очищает текст, сохраняя переносы строк."""
    # Нормализуем переводы строк и сохраняем \n
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    # Схлопываем только последовательности пробелов/табов внутри строк, переносы строк не трогаем
    text = re.sub(r'[ \t\f\v]+', ' ', text)
    # Убираем пробелы по краям каждой строки, не удаляя сами переносы строк
    text = '\n'.join(line.strip() for line in text.split('\n'))
    # Ограничиваем длину
    if len(text) > 4096:
        text = text[:4096]
    return text

def calculate_message_score(text: str) -> int:
    """Вычисляет "качество" сообщения (для будущих функций)"""
    score = 0
    
    # Базовые критерии
    if len(text) > 10:
        score += 1
    
    if len(text) > 50:
        score += 1
    
    if len(text) > 100:
        score += 1
    
    # Проверяем на наличие эмодзи
    if any(ord(char) > 127 for char in text):
        score += 1
    
    # Проверяем на наличие цифр
    if any(char.isdigit() for char in text):
        score += 1
    
    return min(score, 5)  # Максимум 5 баллов

def get_message_category(text: str) -> str:
    """Определяет категорию сообщения"""
    text_lower = text.lower()
    
    # Простая классификация
    if any(word in text_lower for word in ['вопрос', 'как', 'что', 'где', 'когда', 'почему']):
        return "❓ Вопрос"
    elif any(word in text_lower for word in ['спасибо', 'благодарю', 'thanks']):
        return "🙏 Благодарность"
    elif any(word in text_lower for word in ['привет', 'hello', 'hi', 'здравствуйте']):
        return "👋 Приветствие"
    elif len(text) < 20:
        return "💬 Короткое сообщение"
    elif len(text) > 200:
        return "📝 Длинное сообщение"
    else:
        return "💭 Обычное сообщение"
