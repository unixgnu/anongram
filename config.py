import os
from dotenv import load_dotenv

load_dotenv()

# Основные настройки
BOT_TOKEN = os.getenv('BOT_TOKEN')
ADMIN_ID = int(os.getenv('ADMIN_ID', 0))  # ID владельца бота

# Настройки антиспама (в секундах)
SPAM_COOLDOWN = 5  # Кулдаун между сообщениями

# Настройки базы данных
DB_FILE = 'bot_data.json'

# Порог длительного даунтайма (секунды). Если бот был оффлайн дольше — уведомляем пользователей
LONG_DOWNTIME_THRESHOLD = int(os.getenv('LONG_DOWNTIME_THRESHOLD', 60 * 30))  # по умолчанию 30 минут

# Поддерживаемые языки
SUPPORTED_LANGUAGES = {
    'ru': 'Русский',
    'en': 'English'
}

# Часовые пояса
TIMEZONES = {
    'Europe/Moscow': 'Москва (UTC+3)',
    'Europe/London': 'Лондон (UTC+0)',
    'America/New_York': 'Нью-Йорк (UTC-5)',
    'Asia/Tokyo': 'Токио (UTC+9)',
    'Australia/Sydney': 'Сидней (UTC+10)'
}

# Сообщения на разных языках
MESSAGES = {
    'ru': {
        'welcome': """<b>Anongram — анонимные сообщения без регистрации</b>

Отправляй сообщения в чаты и личку полностью анонимно. Быстро, просто, без лишних действий.

<b>Основные возможности</b>

<b>📤 Анонимные сообщения в чаты</b>
- Выбираешь чат → пишешь текст → подтверждаешь → бот доставляет без указания автора

<b>✉️ Личные сообщения</b>
- Пиши в ЛС пользователям, которые разрешили получать анонимки

<b>🖼 Поддержка медиа</b>
- Отправляй текст, фото, видео и стикеры

<b>Удобные инструменты</b>

- ⭐ Избранные чаты — закрепляй часто используемые чаты для быстрого доступа
- 📝 Черновики — сохраняй незавершённые сообщения и возвращайся к ним позже
- 📊 Статистика — отслеживай количество отправленных сообщений
- ⚙️ Настройки — настраивай язык, часовой пояс и приватность ЛС

<b>Как пользоваться</b>

1) Нажми «Отправить сообщение» в меню ниже
2) Выбери чат из списка доступных
3) Напиши текст или прикрепи медиафайл
4) Проверь предпросмотр и подтверди отправку

<b>Важные правила</b>

- Бот работает <b>только в личных сообщениях</b> — команды в группах игнорируются
- Между отправками в один чат — <b>пауза 5 секунд</b> (защита от спама)
- Новые чаты появляются в списке автоматически после первой успешной отправки

<b>Готов начать?</b> Используй кнопки ниже:
«Отправить сообщение» • «Личные сообщения» • «Избранное» • «Черновики» • «Статистика» • «Настройки»""",
        
        'main_menu': '🏠 Главное меню',
        'select_chat': 'Выбери чат для отправки сообщения:',
        'enter_message': 'Введи текст сообщения:',
        'confirm_send': 'Подтверди отправку сообщения:',
        'message_sent': '✅ Сообщение отправлено!',
        'spam_warning': '⏰ Подожди {seconds} сек. перед отправкой следующего сообщения в этот чат.',
        'no_chats': '😔 Нет доступных чатов для отправки сообщений.',
        'error_sending': '❌ Ошибка при отправке сообщения.',
        'admin_only': '🚫 Эта команда доступна только администратору.',
        'chat_disabled': '🚫 Отправка сообщений в этот чат временно отключена.',
        'back': '⬅️ Назад',
        'cancel': '❌ Отмена',
        'confirm': '✅ Подтвердить',
        'edit': '✏️ Редактировать',
        'delete': '🗑️ Удалить',
        'save': '💾 Сохранить',
        'favorites': '⭐ Избранное',
        'all_chats': '📋 Все чаты',
        'drafts': '📝 Черновики',
        'settings': '⚙️ Настройки',
        'settings_dm': '✉️ Личные сообщения',
        'dm_allow_on': '✅ Включить приём ЛС',
        'dm_allow_off': '❌ Выключить приём ЛС',
        'dm_allowed_on': '✅ Приём личных сообщений включен',
        'dm_allowed_off': '❌ Приём личных сообщений выключен',
        'dm_menu': '✉️ Кому отправить личное сообщение?',
        'dm_select_user': 'Выбери пользователя для ЛС:',
        'dm_enter_text': 'Введи текст личного сообщения:',
        'dm_confirm': 'Подтверди отправку ЛС:',
        'dm_sent': '✅ Личное сообщение отправлено',
        'dm_no_candidates': 'Пока некому написать. Никто не включил ЛС.',
        'dm_user_found': 'Пользователь найден:',
        'dm_user_not_found': 'Пользователь не пользуется anongram',
        'dm_write': '✉️ Написать',
        'dm_header': 'Вам сообщение:',
        'stats': '📊 Статистика',
        'help': '❓ Помощь',
        'send_message': '📤 Отправить сообщение',
        'draft_saved': '💾 Черновик сохранен',
        'draft_loaded': '📝 Черновик загружен',
        'draft_deleted': '🗑️ Черновик удален',
        'no_drafts': '📝 Черновиков нет',
        'favorite_added': '⭐ Добавлено в избранное',
        'favorite_removed': '⭐ Удалено из избранного',
        'settings_saved': '✅ Настройки сохранены',
        'cooldown_progress': '⏳ Осталось {minutes} мин. {seconds} сек.',
        'cooldown_complete': '✅ Можно отправлять сообщения!',
        'user_stats': """📊 Твоя статистика:

📨 Всего сообщений: {total}
⭐ Избранных чатов: {favorites}
📝 Черновиков: {drafts}
🕐 Последняя активность: {last_activity}""",
        'language_changed': '🌐 Язык изменен на Русский',
        'timezone_changed': '🕐 Часовой пояс изменен',
        'breadcrumb_home': '🏠 Главная',
        'breadcrumb_chats': '📋 Чаты',
        'breadcrumb_message': '📤 Сообщение',
        'breadcrumb_settings': '⚙️ Настройки',
        'breadcrumb_stats': '📊 Статистика',
        'breadcrumb_drafts': '📝 Черновики',
        'breadcrumb_favorites': '⭐ Избранное',
        'no_favorites': 'У тебя пока нет избранных чатов',
        'language': 'Язык',
        'timezone': 'Часовой пояс',
        # Дополнительно для оптимизированных хендлеров
        'help_text': 'Этот бот отправляет анонимные сообщения в выбранные чаты. Выберите чат, введите текст и подтвердите отправку.',
        'draft_exists': 'Найден черновик для этого чата. Что сделать?',
        'load_draft': 'Загрузить черновик',
        'new_message': 'Новое сообщение',
        'save_draft': 'Сохранить черновик',
        'edit_message_prompt': 'Отправь новый текст сообщения:',
        'no_stats': 'Пока нет статистики.',
        'unknown_command': 'Не понял команду. Выбери действие из меню.',
        'draft_not_found': 'Черновик не найден',
        'message_cancelled': 'Отправка отменена'
    },
    
    'en': {
        'welcome': """Hello! 👋 I'm an anonymous messaging bot.

🎯 How it works:
• Choose a chat from the list
• Enter your message
• I'll send it anonymously

⚡ Features:
• Favorite chats for quick access
• Message drafts
• Personal statistics
• Language and time settings

⚠️ Limitations:
• Maximum 1 message every 5 seconds per chat
• Messages are moderated by administrator

💡 Chats are added automatically on first message!""",
        
        'main_menu': '🏠 Main Menu',
        'select_chat': 'Choose a chat to send message:',
        'enter_message': 'Enter message text:',
        'confirm_send': 'Confirm message sending:',
        'message_sent': '✅ Message sent!',
        'spam_warning': '⏰ Wait {seconds} sec. before sending next message to this chat.',
        'no_chats': '😔 No available chats for sending messages.',
        'error_sending': '❌ Error sending message.',
        'admin_only': '🚫 This command is available only to administrator.',
        'chat_disabled': '🚫 Message sending to this chat is temporarily disabled.',
        'back': '⬅️ Back',
        'cancel': '❌ Cancel',
        'confirm': '✅ Confirm',
        'edit': '✏️ Edit',
        'delete': '🗑️ Delete',
        'save': '💾 Save',
        'favorites': '⭐ Favorites',
        'all_chats': '📋 All Chats',
        'drafts': '📝 Drafts',
        'settings': '⚙️ Settings',
        'settings_dm': '✉️ Direct messages',
        'dm_allow_on': '✅ Allow DMs',
        'dm_allow_off': '❌ Disallow DMs',
        'dm_allowed_on': '✅ Direct messages enabled',
        'dm_allowed_off': '❌ Direct messages disabled',
        'dm_menu': '✉️ Who to DM?',
        'dm_select_user': 'Choose a user to DM:',
        'dm_enter_text': 'Enter DM text:',
        'dm_confirm': 'Confirm DM sending:',
        'dm_sent': '✅ Direct message sent',
        'dm_no_candidates': 'No users available yet.',
        'dm_user_found': 'User found:',
        'dm_user_not_found': 'User is not using Anongram',
        'dm_write': '✉️ Write',
        'dm_header': 'You have a message:',
        'stats': '📊 Statistics',
        'help': '❓ Help',
        'send_message': '📤 Send Message',
        'draft_saved': '💾 Draft saved',
        'draft_loaded': '📝 Draft loaded',
        'draft_deleted': '🗑️ Draft deleted',
        'no_drafts': '📝 No drafts',
        'favorite_added': '⭐ Added to favorites',
        'favorite_removed': '⭐ Removed from favorites',
        'settings_saved': '✅ Settings saved',
        'cooldown_progress': '⏳ {minutes} min. {seconds} sec. remaining.',
        'cooldown_complete': '✅ You can send messages!',
        'user_stats': """📊 Your statistics:

📨 Total messages: {total}
⭐ Favorite chats: {favorites}
📝 Drafts: {drafts}
🕐 Last activity: {last_activity}""",
        'language_changed': '🌐 Language changed to English',
        'timezone_changed': '🕐 Timezone changed',
        'breadcrumb_home': '🏠 Home',
        'breadcrumb_chats': '📋 Chats',
        'breadcrumb_message': '📤 Message',
        'breadcrumb_settings': '⚙️ Settings',
        'breadcrumb_stats': '📊 Statistics',
        'breadcrumb_drafts': '📝 Drafts',
        'breadcrumb_favorites': '⭐ Favorites',
        'no_favorites': 'You have no favorite chats yet',
        'language': 'Language',
        'timezone': 'Timezone',
        # Additional strings for optimized handlers
        'help_text': 'This bot sends anonymous messages to selected chats. Pick a chat, type your text, and confirm.',
        'draft_exists': 'A draft was found for this chat. What would you like to do?',
        'load_draft': 'Load draft',
        'new_message': 'New message',
        'save_draft': 'Save draft',
        'edit_message_prompt': 'Send a new message text:',
        'no_stats': 'No statistics yet.',
        'unknown_command': 'Unknown command. Choose an action from the menu.',
        'draft_not_found': 'Draft not found',
        'message_cancelled': 'Message sending cancelled'
    }
}

def get_message(key: str, language: str = 'ru') -> str:
    """Получает сообщение на указанном языке"""
    return MESSAGES.get(language, MESSAGES['ru']).get(key, MESSAGES['ru'].get(key, key))
