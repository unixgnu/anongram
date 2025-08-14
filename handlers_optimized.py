import time
import asyncio
from datetime import datetime
from typing import Dict, List, Optional
from aiogram import Router, F
from aiogram import Bot
import logging
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.types.input_file import FSInputFile, BufferedInputFile
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types.error_event import ErrorEvent
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest, TelegramRetryAfter

from config import get_message, SUPPORTED_LANGUAGES, TIMEZONES, ADMIN_ID
from database_optimized import OptimizedDatabase
from utils import (
    create_cooldown_progress_bar, 
    validate_message, 
    sanitize_text, 
    create_message_preview,
    get_message_category,
    format_timestamp
)

router = Router()
logger = logging.getLogger(__name__)

# === Вспомогательные рендеры клавиатур ===
async def _get_allowed_chats_for_user(bot: Bot, user_id: int):
    chats = await db.get_enabled_chats()
    allowed = []
    try:
        me = await bot.get_me()
        for chat in chats:
            try:
                # Скрываем приватные диалоги из пользовательского списка
                if chat.chat_id > 0:
                    continue
                member = await bot.get_chat_member(chat.chat_id, me.id)
                status = getattr(member, 'status', None)
                if status not in ("left", "kicked"):
                    allowed.append(chat)
            except Exception:
                continue
    except Exception:
        # На случай ошибок — всё равно скрываем приватные
        allowed = [c for c in chats if c.chat_id < 0]
    return allowed

async def _build_send_menu_keyboard(bot: Bot, user_id: int, lang: str):
    builder = InlineKeyboardBuilder()
    chats = await _get_allowed_chats_for_user(bot, user_id)
    favorites = await db.get_user_favorites(user_id)
    favorite_ids = {f['chat_id'] for f in favorites}
    for chat in chats:
        is_fav = chat.chat_id in favorite_ids
        star = "⭐ " if is_fav else ""
        chat_btn = InlineKeyboardButton(
            text=f"{star}{chat.title}",
            callback_data=f"select_chat:{chat.chat_id}"
        )
        fav_btn = InlineKeyboardButton(
            text=("❌ Удалить из избранного" if is_fav else "⭐ В избранное"),
            callback_data=(f"remove_favorite:{chat.chat_id}" if is_fav else f"add_favorite:{chat.chat_id}")
        )
        builder.row(chat_btn, fav_btn)
    builder.row(
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"),
        InlineKeyboardButton(text=get_message('favorites', lang), callback_data="menu_favorites"),
    )
    return builder.as_markup()

async def render_send_menu(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    keyboard = await _build_send_menu_keyboard(callback.bot, callback.from_user.id, lang)
    await callback.message.edit_text(
        get_message('select_chat', lang),
        reply_markup=keyboard
    )

async def render_favorites_menu(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    favorites = await db.get_user_favorites(callback.from_user.id)
    builder = InlineKeyboardBuilder()
    if not favorites:
        builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
        await callback.message.edit_text(
            get_message('no_favorites', lang),
            reply_markup=builder.as_markup()
        )
        return
    for fav in favorites:
        chat_btn = InlineKeyboardButton(
            text=f"⭐ {fav['title']}",
            callback_data=f"select_chat:{fav['chat_id']}"
        )
        del_btn = InlineKeyboardButton(
            text="❌ Удалить из избранного",
            callback_data=f"remove_favorite:{fav['chat_id']}"
        )
        builder.row(chat_btn, del_btn)
    builder.row(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
    await callback.message.edit_text(
        get_message('favorites', lang),
        reply_markup=builder.as_markup()
    )

# === Вспомогательные рендеры клавиатур ===
async def _get_allowed_chats_for_user(bot: Bot, user_id: int):
    chats = await db.get_enabled_chats()
    allowed = []
    try:
        me = await bot.get_me()
        for chat in chats:
            try:
                member = await bot.get_chat_member(chat.chat_id, me.id)
                status = getattr(member, 'status', None)
                if status not in ("left", "kicked"):
                    allowed.append(chat)
            except Exception:
                continue
    except Exception:
        allowed = chats
    return allowed

async def _build_send_menu_keyboard(bot: Bot, user_id: int, lang: str):
    builder = InlineKeyboardBuilder()
    chats = await _get_allowed_chats_for_user(bot, user_id)
    favorites = await db.get_user_favorites(user_id)
    favorite_ids = {f['chat_id'] for f in favorites}
    for chat in chats:
        is_fav = chat.chat_id in favorite_ids
        star = "⭐ " if is_fav else ""
        chat_btn = InlineKeyboardButton(
            text=f"{star}{chat.title}",
            callback_data=f"select_chat:{chat.chat_id}"
        )
        fav_btn = InlineKeyboardButton(
            text=("❌ Удалить из избранного" if is_fav else "⭐ В избранное"),
            callback_data=(f"remove_favorite:{chat.chat_id}" if is_fav else f"add_favorite:{chat.chat_id}")
        )
        builder.row(chat_btn, fav_btn)
    builder.row(
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"),
        InlineKeyboardButton(text=get_message('favorites', lang), callback_data="menu_favorites"),
    )
    return builder.as_markup()

async def render_send_menu(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    keyboard = await _build_send_menu_keyboard(callback.bot, callback.from_user.id, lang)
    await callback.message.edit_text(
        get_message('select_chat', lang),
        reply_markup=keyboard
    )

async def render_favorites_menu(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    favorites = await db.get_user_favorites(callback.from_user.id)
    builder = InlineKeyboardBuilder()
    if not favorites:
        builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
        await callback.message.edit_text(
            get_message('no_favorites', lang),
            reply_markup=builder.as_markup()
        )
        return
    for fav in favorites:
        chat_btn = InlineKeyboardButton(
            text=f"⭐ {fav['title']}",
            callback_data=f"select_chat:{fav['chat_id']}"
        )
        del_btn = InlineKeyboardButton(
            text="❌ Удалить из избранного",
            callback_data=f"remove_favorite:{fav['chat_id']}"
        )
        builder.row(chat_btn, del_btn)
    builder.row(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
    await callback.message.edit_text(
        get_message('favorites', lang),
        reply_markup=builder.as_markup()
    )
db = OptimizedDatabase()

class MessageStates(StatesGroup):
    waiting_for_message = State()
    confirming_message = State()
    editing_message = State()
    write_same_chat = State()

class SettingsStates(StatesGroup):
    selecting_language = State()
    selecting_timezone = State()

class DirectMessageStates(StatesGroup):
    selecting_user = State()
    entering_text = State()
    confirming = State()
    searching = State()

class AdminBroadcastStates(StatesGroup):
    waiting_for_text = State()

class AdminBanStates(StatesGroup):
    waiting_for_ban_input = State()
    waiting_for_unban_input = State()
    waiting_for_check_input = State()

# === Вспомогательные функции ===
async def get_user_language(user_id: int) -> str:
    """Получает язык пользователя"""
    settings = await db.get_user_settings(user_id)
    return settings.get('language', 'ru')

def create_breadcrumb(breadcrumbs: list) -> str:
    """Создает хлебные крошки"""
    return " > ".join(breadcrumbs)

async def create_main_menu_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Создает главное меню"""
    lang = await get_user_language(user_id)
    builder = InlineKeyboardBuilder()
    
    builder.add(
        InlineKeyboardButton(text=get_message('send_message', lang), callback_data="menu_send"),
        InlineKeyboardButton(text=get_message('settings_dm', lang), callback_data="menu_dm"),
        InlineKeyboardButton(text=get_message('favorites', lang), callback_data="menu_favorites"),
        InlineKeyboardButton(text=get_message('drafts', lang), callback_data="menu_drafts"),
        InlineKeyboardButton(text=get_message('stats', lang), callback_data="menu_stats"),
        InlineKeyboardButton(text=get_message('settings', lang), callback_data="menu_settings"),
        InlineKeyboardButton(text=get_message('help', lang), callback_data="menu_help")
    )
    builder.adjust(2)
    
    return builder.as_markup()

def create_back_keyboard(callback_data: str, lang: str = 'ru') -> InlineKeyboardMarkup:
    """Создает кнопку назад"""
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data=callback_data))
    return builder.as_markup()

def format_cooldown_progress(seconds: int, lang: str = 'ru') -> str:
    """Форматирует прогресс кулдауна"""
    return create_cooldown_progress_bar(seconds)

# === Глобальный обработчик ошибок ===
@router.errors()
async def ignore_telegram_forbidden_error(event: ErrorEvent):
    """Глушит ошибки 'Forbidden: bot was blocked by the user' чтобы не засорять логи"""
    if isinstance(event.exception, TelegramForbiddenError):
        return

# === Основные обработчики ===
@router.message(Command("start"))
async def cmd_start(message: Message):
    # Блокируем забаненных
    banned, reason = await db.is_user_banned(message.from_user.id, getattr(message.from_user, 'username', None))
    if banned:
        await message.answer("🚫 Доступ запрещен. Вы нарушили правила общения.")
        return
    """Обработчик команды /start"""
    logger.info(f"/start from user {message.from_user.id}")
    lang = await get_user_language(message.from_user.id)
    breadcrumb = create_breadcrumb([get_message('breadcrumb_home', lang)])
    
    await message.answer(
        get_message('welcome', lang),
        reply_markup=await create_main_menu_keyboard(message.from_user.id),
        parse_mode='HTML'
    )
    # Обновим кэш профиля при старте
    try:
        chat = await message.bot.get_chat(message.from_user.id)
        uname = getattr(chat, 'username', None)
        first_name = getattr(chat, 'first_name', None)
        last_name = getattr(chat, 'last_name', None)
        await db.upsert_user_profile(message.from_user.id, uname, first_name, last_name)
    except Exception:
        pass

@router.message(Command("menu"))
async def cmd_menu(message: Message):
    banned, reason = await db.is_user_banned(message.from_user.id, getattr(message.from_user, 'username', None))
    if banned:
        await message.answer("🚫 Доступ запрещен. Вы нарушили правила общения.")
        return
    """Показывает главное меню"""
    lang = await get_user_language(message.from_user.id)
    
    await message.answer(
        get_message('main_menu', lang),
        reply_markup=await create_main_menu_keyboard(message.from_user.id)
    )

# === Обработчики меню ===
@router.callback_query(F.data == "menu_send")
async def menu_send_message(callback: CallbackQuery, bot: Bot):
    """Меню отправки сообщения"""
    lang = await get_user_language(callback.from_user.id)
    
    # Получаем активные чаты
    chats = await db.get_enabled_chats()
    # Фильтруем только те, где бот состоит/имеет права
    try:
        allowed_chats = []
        me = await bot.get_me()
        for chat in chats:
            try:
                member = await bot.get_chat_member(chat.chat_id, me.id)
                status = getattr(member, 'status', None)
                if status not in ("left", "kicked"):
                    allowed_chats.append(chat)
            except Exception:
                # Если не можем проверить участника — пропускаем чат
                continue
        chats = allowed_chats or []
    except Exception:
        pass
    
    if not chats:
        await callback.answer(get_message('no_chats', lang))
        await callback.message.edit_text(
            get_message('no_chats', lang),
            reply_markup=create_back_keyboard("menu_main", lang)
        )
        return
    
    # Создаем клавиатуру с чатами
    builder = InlineKeyboardBuilder()
    
    # Добавляем избранные чаты в начало
    favorites = await db.get_user_favorites(callback.from_user.id)
    favorite_chat_ids = {fav['chat_id'] for fav in favorites}
    
    # Сначала избранные — выводим в две колонки: [чат][избранное]
    for chat in chats:
        is_fav = chat.chat_id in favorite_chat_ids
        star = "⭐ " if is_fav else ""
        chat_btn = InlineKeyboardButton(
            text=f"{star}{chat.title}",
            callback_data=f"select_chat:{chat.chat_id}"
        )
        fav_btn = InlineKeyboardButton(
            text=("❌ Удалить из избранного" if is_fav else "⭐ В избранное"),
            callback_data=(f"remove_favorite:{chat.chat_id}" if is_fav else f"add_favorite:{chat.chat_id}")
        )
        builder.row(chat_btn, fav_btn)

    # Добавляем кнопки управления в одну строку
    builder.row(
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"),
        InlineKeyboardButton(text=get_message('favorites', lang), callback_data="menu_favorites")
    )
    
    await callback.message.edit_text(
        get_message('select_chat', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "menu_favorites")
async def menu_favorites(callback: CallbackQuery):
    """Меню избранных чатов"""
    lang = await get_user_language(callback.from_user.id)
    
    favorites = await db.get_user_favorites(callback.from_user.id)
    
    builder = InlineKeyboardBuilder()
    
    if not favorites:
        builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
        await callback.message.edit_text(
            get_message('no_favorites', lang),
            reply_markup=builder.as_markup()
        )
        return
    
    for fav in favorites:
        builder.add(InlineKeyboardButton(
            text=f"⭐ {fav['title']}",
            callback_data=f"select_chat:{fav['chat_id']}"
        ))
        builder.add(InlineKeyboardButton(
            text="❌ Удалить из избранного",
            callback_data=f"remove_favorite:{fav['chat_id']}"
        ))
    
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
    builder.adjust(1)
    
    await callback.message.edit_text(
        get_message('favorites', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "menu_drafts")
async def menu_drafts(callback: CallbackQuery):
    """Меню черновиков"""
    lang = await get_user_language(callback.from_user.id)
    
    drafts = await db.get_user_drafts(callback.from_user.id)
    
    if not drafts:
        await callback.message.edit_text(
            get_message('no_drafts', lang),
            reply_markup=create_back_keyboard("menu_main", lang)
        )
        return
    
    builder = InlineKeyboardBuilder()
    
    for draft in drafts[:10]:  # Показываем только первые 10
        preview = draft['text'][:30] + "..." if len(draft['text']) > 30 else draft['text']
        builder.add(InlineKeyboardButton(
            text=f"📝 {draft['chat_title']}: {preview}",
            callback_data=f"load_draft:{draft['chat_id']}"
        ))
    
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main"))
    builder.adjust(1)
    
    await callback.message.edit_text(
        get_message('drafts', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "menu_stats")
async def menu_stats(callback: CallbackQuery):
    """Меню статистики"""
    lang = await get_user_language(callback.from_user.id)
    
    stats = await db.get_user_stats(callback.from_user.id)
    
    if not stats:
        stats_text = get_message('no_stats', lang)
    else:
        last_activity = format_timestamp(stats.last_activity, lang)
        stats_text = get_message('user_stats', lang).format(
            total=stats.total_messages,
            favorites=stats.favorites_count,
            drafts=stats.drafts_count,
            last_activity=last_activity
        )
    
    await callback.message.edit_text(
        stats_text,
        reply_markup=create_back_keyboard("menu_main", lang)
    )

@router.callback_query(F.data == "menu_settings")
async def menu_settings(callback: CallbackQuery):
    """Меню настроек"""
    lang = await get_user_language(callback.from_user.id)
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text=get_message('language', lang), callback_data="settings_language"),
        InlineKeyboardButton(text=get_message('timezone', lang), callback_data="settings_timezone"),
        InlineKeyboardButton(text=get_message('settings_dm', lang), callback_data="settings_dm"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main")
    )
    builder.adjust(1)
    
    await callback.message.edit_text(
        get_message('settings', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "menu_help")
async def menu_help(callback: CallbackQuery):
    """Меню помощи"""
    lang = await get_user_language(callback.from_user.id)
    
    help_text = get_message('help_text', lang)
    
    await callback.message.edit_text(
        help_text,
        reply_markup=create_back_keyboard("menu_main", lang)
    )

# === Личные сообщения ===
async def _render_dm_menu(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    page = int(data.get('dm_page', 0))
    query = data.get('dm_query')
    page_size = 10
    offset = page * page_size

    # Получаем кандидатов с запасом (для определения наличия следующей страницы)
    if query:
        candidates = await db.search_dm_candidates(callback.from_user.id, query, limit=page_size + 1, offset=offset)
    else:
        candidates = await db.list_dm_candidates(callback.from_user.id, limit=page_size + 1, offset=offset)

    has_next = len(candidates) > page_size
    candidates = candidates[:page_size]

    builder = InlineKeyboardBuilder()
    if not candidates:
        builder.add(InlineKeyboardButton(text='🔎 Поиск', callback_data='dm_search'))
        builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data='menu_main'))
        builder.adjust(1)
        await callback.message.edit_text(
            get_message('dm_no_candidates', lang),
            reply_markup=builder.as_markup()
        )
        return

    # Обогащаем отсутствующие имена из Telegram API и кэшируем
    labels: dict[int, str] = {}
    missing: list[int] = []
    for c in candidates:
        label = c.get('label') or ""
        uid = c['user_id']
        if label.isdigit() and int(label) == uid:
            missing.append(uid)
        else:
            labels[uid] = label

    if missing:
        sem = asyncio.Semaphore(10)
        async def fetch_and_cache(u: int):
            async with sem:
                try:
                    chat = await callback.bot.get_chat(u)
                    uname = getattr(chat, 'username', None)
                    first_name = getattr(chat, 'first_name', None)
                    last_name = getattr(chat, 'last_name', None)
                    await db.upsert_user_profile(u, uname, first_name, last_name)
                    if uname:
                        labels[u] = f"@{uname}"
                    else:
                        full_name = f"{first_name or ''} {last_name or ''}".strip()
                        labels[u] = full_name or str(u)
                except Exception:
                    labels[u] = str(u)
        await asyncio.gather(*(fetch_and_cache(u) for u in missing))

    for c in candidates:
        uid = c['user_id']
        text_label = labels.get(uid, c.get('label') or str(uid))
        if ' ' in text_label and text_label.startswith('@'):
            text_label = text_label.lstrip('@')
        builder.add(InlineKeyboardButton(text=text_label, callback_data=f"dm_select:{uid}"))

    # Навигация: предыдущая/поиск/следующая
    nav_row = []
    has_prev = page > 0
    if has_prev:
        nav_row.append(InlineKeyboardButton(text='⬅️', callback_data='dm_nav:prev'))
    else:
        # Заполним пустышкой для выравнивания, если нужно
        pass
    nav_row.append(InlineKeyboardButton(text='🔎 Поиск', callback_data='dm_search'))
    if has_next:
        nav_row.append(InlineKeyboardButton(text='➡️', callback_data='dm_nav:next'))
    else:
        # Конец списка — без стрелки вперёд
        pass
    builder.row(*nav_row)
    builder.row(InlineKeyboardButton(text=get_message('back', lang), callback_data='menu_main'))
    builder.adjust(1)

    title = get_message('dm_select_user', lang)
    if query:
        title = f"{title}\nПоиск: {query} (стр. {page+1})"
    else:
        title = f"{title} (стр. {page+1})"

    await callback.message.edit_text(
        title,
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "menu_dm")
async def menu_dm(callback: CallbackQuery, state: FSMContext):
    await state.update_data(dm_page=0)
    await _render_dm_menu(callback, state)

@router.callback_query(F.data.startswith('dm_nav:'))
async def dm_nav(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    page = int(data.get('dm_page', 0))
    direction = callback.data.split(':')[1]
    if direction == 'prev' and page > 0:
        page -= 1
    elif direction == 'next':
        page += 1
    await state.update_data(dm_page=page)
    await _render_dm_menu(callback, state)

@router.callback_query(F.data == 'dm_search')
async def dm_search(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    await state.set_state(DirectMessageStates.searching)
    await callback.message.edit_text(
        'Введите имя, @username или id:',
        reply_markup=create_back_keyboard('menu_dm', lang)
    )

@router.message(DirectMessageStates.searching)
async def dm_search_query(message: Message, state: FSMContext):
    query = (message.text or '').strip()
    # Поиск в БД
    lang = await get_user_language(message.from_user.id)
    results = await db.search_dm_candidates(message.from_user.id, query, limit=1, offset=0)
    builder = InlineKeyboardBuilder()
    if results:
        uid = results[0]['user_id']
        label = results[0].get('label') or str(uid)
        if ' ' in label and label.startswith('@'):
            label = label.lstrip('@')
        builder.add(InlineKeyboardButton(text=f"{get_message('dm_write', lang)} {label}", callback_data=f"dm_select:{uid}"))
        found_text = get_message('dm_user_found', lang)
    else:
        found_text = get_message('dm_user_not_found', lang)
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data='menu_dm'))
    builder.adjust(1)
    await state.clear()
    await message.answer(f"{found_text}")
    await message.answer(get_message('dm_select_user', lang), reply_markup=builder.as_markup())

@router.callback_query(F.data.startswith("dm_select:"))
async def dm_select(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    recipient_id = int(callback.data.split(":")[1])
    # Проверяем актуальность разрешения у получателя
    if not await db.is_dm_allowed(recipient_id):
        await callback.answer(get_message('dm_no_candidates', lang))
        await menu_dm(callback, state)
        return
    await state.update_data(dm_recipient_id=recipient_id)
    await state.set_state(DirectMessageStates.entering_text)
    await callback.message.edit_text(
        get_message('dm_enter_text', lang),
        reply_markup=create_back_keyboard("menu_dm", lang)
    )

@router.message(DirectMessageStates.entering_text)
async def dm_enter_text(message: Message, state: FSMContext):
    lang = await get_user_language(message.from_user.id)
    incoming_text = message.text or getattr(message, 'caption', None)

    # Определяем тип контента
    sticker_file_id = getattr(getattr(message, 'sticker', None), 'file_id', None)
    video_file_id = getattr(getattr(message, 'video', None), 'file_id', None)
    photo_sizes = getattr(message, 'photo', None)
    photo_file_id = photo_sizes[-1].file_id if photo_sizes else None

    # Если есть медиа — текст опционален (как подпись)
    if sticker_file_id or video_file_id or photo_file_id:
        cleaned_text = sanitize_text(incoming_text) if incoming_text else None
    else:
        is_valid, error = validate_message(incoming_text)
        if not is_valid:
            await message.answer(error or get_message('error_invalid_data', lang))
            return
        cleaned_text = sanitize_text(incoming_text or "")

    await state.update_data(
        dm_text=cleaned_text,
        dm_sticker_file_id=sticker_file_id,
        dm_video_file_id=video_file_id,
        dm_photo_file_id=photo_file_id,
    )
    await state.set_state(DirectMessageStates.confirming)
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text=get_message('confirm', lang), callback_data="dm_confirm"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_dm"),
    )
    builder.adjust(1)
    await message.answer(
        get_message('dm_confirm', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "dm_confirm")
async def dm_confirm(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    recipient_id = data.get('dm_recipient_id')
    text = data.get('dm_text')
    sticker_file_id = data.get('dm_sticker_file_id')
    video_file_id = data.get('dm_video_file_id')
    photo_file_id = data.get('dm_photo_file_id')

    if not recipient_id or not (text or sticker_file_id or video_file_id or photo_file_id):
        await callback.answer(get_message('error_invalid_data', lang))
        return
    # Финальная проверка приватности
    if not await db.is_dm_allowed(recipient_id):
        await callback.answer(get_message('dm_no_candidates', lang))
        await menu_dm(callback, state)
        return
    # Отправка
    try:
        bot: Bot = callback.bot
        header = f"<b>{get_message('dm_header', lang)}</b>\n\n"

        # Выбираем тип отправки
        if sticker_file_id:
            # Стикеры без подписи — отправим заголовок отдельным сообщением
            await bot.send_message(recipient_id, header + (text or ""), parse_mode='HTML')
            await bot.send_sticker(recipient_id, sticker=sticker_file_id)
            log_text = "[sticker]" if not text else f"[sticker] {text}"
        elif video_file_id:
            await bot.send_video(recipient_id, video=video_file_id, caption=header + (text or ""), parse_mode='HTML')
            log_text = "[video]" if not text else f"[video] {text}"
        elif photo_file_id:
            await bot.send_photo(recipient_id, photo=photo_file_id, caption=header + (text or ""), parse_mode='HTML')
            log_text = "[photo]" if not text else f"[photo] {text}"
        else:
            await bot.send_message(recipient_id, header + (text or ""), parse_mode='HTML')
            log_text = text or ""

        await db.save_dm_message(callback.from_user.id, recipient_id, log_text)
        await state.clear()
        await callback.message.edit_text(
            get_message('dm_sent', lang),
            reply_markup=create_back_keyboard("menu_main", lang)
        )
    except TelegramForbiddenError:
        await callback.answer(get_message('error_sending', lang), show_alert=True)
    except Exception:
        await callback.answer(get_message('error_sending', lang), show_alert=True)

# === Инспекция чатов (админ) ===
@router.message(Command("chat_info"))
async def admin_chat_info(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /chat_info <chat_id>")
        return
    try:
        chat_id = int(parts[1])
    except ValueError:
        await message.answer("chat_id должен быть числом")
        return
    try:
        bot: Bot = message.bot
        chat = await bot.get_chat(chat_id)
        title = getattr(chat, 'title', None)
        username = getattr(chat, 'username', None)
        chat_type = getattr(chat, 'type', None)
        is_forum = getattr(chat, 'is_forum', None)
        member_count = None
        try:
            member_count = await bot.get_chat_member_count(chat_id)  # type: ignore
        except Exception:
            pass
        lines = [
            f"ID: {chat_id}",
            f"Тип: {chat_type}",
            f"Название: {title or '-'}",
            f"Username: {'@' + username if username else '-'}",
        ]
        if is_forum is not None:
            lines.append(f"Форум: {'да' if is_forum else 'нет'}")
        if member_count is not None:
            lines.append(f"Участников: {member_count}")
        await message.answer("\n".join(lines))
        try:
            await db.upsert_chat_preserve_enabled(chat_id, title or (f"Чат {chat_id}"))
        except Exception:
            pass
    except TelegramForbiddenError:
        await message.answer("Нет доступа к этому чату (Forbidden)")
    except TelegramBadRequest as e:
        await message.answer(f"BadRequest: {e}")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@router.message(Command("refresh_chat_titles"))
async def admin_refresh_chat_titles(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer("Обновляю названия чатов...")
    chats = await db.get_all_chats()
    bot: Bot = message.bot
    updated = 0
    errors = 0
    for ch in chats:
        try:
            info = await bot.get_chat(ch.chat_id)
            title = getattr(info, 'title', None)
            if title and title != ch.title:
                await db.upsert_chat_preserve_enabled(ch.chat_id, title)
                updated += 1
        except Exception:
            errors += 1
            continue
    await message.answer(f"Готово. Обновлено: {updated}. Ошибок: {errors}.")

@router.callback_query(F.data == "menu_main")
async def back_to_main_menu(callback: CallbackQuery):
    """Возврат в главное меню"""
    lang = await get_user_language(callback.from_user.id)
    
    await callback.message.edit_text(
        get_message('main_menu', lang),
        reply_markup=await create_main_menu_keyboard(callback.from_user.id)
    )

# === Обработчики выбора чата ===
@router.callback_query(F.data.startswith("select_chat:"))
async def process_chat_selection(callback: CallbackQuery, state: FSMContext):
    """Обработка выбора чата"""
    chat_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    
    # Проверяем кулдаун
    can_send = await db.can_send_message(callback.from_user.id, chat_id)
    
    if not can_send:
        remaining = await db.get_cooldown_remaining(callback.from_user.id, chat_id)
        minutes = remaining // 60
        seconds = remaining % 60
        
        if minutes > 0:
            cooldown_text = get_message('spam_warning_minutes', lang).format(minutes=minutes, seconds=seconds)
        else:
            cooldown_text = get_message('spam_warning', lang).format(seconds=remaining)
        
        await callback.answer(cooldown_text, show_alert=True)
        return
    
    # Сохраняем выбранный чат
    await state.update_data(selected_chat_id=chat_id)
    
    # Проверяем есть ли черновик
    draft = await db.get_draft(callback.from_user.id, chat_id)
    
    if draft:
        builder = InlineKeyboardBuilder()
        builder.add(
            InlineKeyboardButton(text=get_message('load_draft', lang), callback_data=f"load_draft:{chat_id}"),
            InlineKeyboardButton(text=get_message('new_message', lang), callback_data="new_message"),
            InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_send")
        )
        builder.adjust(1)
        
        await callback.message.edit_text(
            get_message('draft_exists', lang),
            reply_markup=builder.as_markup()
        )
    else:
        await state.set_state(MessageStates.waiting_for_message)
        await callback.message.edit_text(
            get_message('enter_message', lang),
            reply_markup=create_back_keyboard("menu_send", lang)
        )

@router.callback_query(F.data == "new_message")
async def start_new_message(callback: CallbackQuery, state: FSMContext):
    """Начать новое сообщение, игнорируя черновик"""
    lang = await get_user_language(callback.from_user.id)
    await state.set_state(MessageStates.waiting_for_message)
    await callback.message.edit_text(
        get_message('enter_message', lang),
        reply_markup=create_back_keyboard("menu_send", lang)
    )

@router.callback_query(F.data.startswith("load_draft:"))
async def load_draft(callback: CallbackQuery, state: FSMContext):
    """Загрузка черновика"""
    chat_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    
    draft = await db.get_draft(callback.from_user.id, chat_id)
    
    if not draft:
        await callback.answer(get_message('draft_not_found', lang))
        return
    
    await state.update_data(selected_chat_id=chat_id, draft_text=draft)
    await state.set_state(MessageStates.confirming_message)
    
    # Получаем информацию о чате
    chats = await db.get_enabled_chats()
    chat_title = next((chat.title for chat in chats if chat.chat_id == chat_id), f"Чат {chat_id}")
    
    preview = create_message_preview(draft)
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text=get_message('confirm', lang), callback_data="confirm_send"),
        InlineKeyboardButton(text=get_message('edit', lang), callback_data="edit_message"),
        InlineKeyboardButton(text=get_message('delete', lang), callback_data="delete_draft"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_send")
    )
    builder.adjust(2)
    
    await callback.message.edit_text(
        preview,
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "delete_draft")
async def delete_draft_handler(callback: CallbackQuery, state: FSMContext):
    """Удаление черновика"""
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    chat_id = data.get('selected_chat_id')
    
    if chat_id:
        await db.delete_draft(callback.from_user.id, chat_id)
    
    await state.clear()
    await callback.answer(get_message('draft_deleted', lang))
    await callback.message.edit_text(
        get_message('draft_deleted', lang),
        reply_markup=create_back_keyboard("menu_send", lang)
    )

# === Обработчики ввода сообщения ===
@router.message(MessageStates.waiting_for_message)
async def process_message_input(message: Message, state: FSMContext):
    """Обработка ввода сообщения (текст/стикер/фото/видео)."""
    lang = await get_user_language(message.from_user.id)

    # Попробуем извлечь текст: обычный текст или подпись к медиа
    incoming_text = message.text or getattr(message, 'caption', None)

    # Определяем тип контента и сохраняем соответствующий file_id (если есть)
    sticker_file_id = getattr(getattr(message, 'sticker', None), 'file_id', None)
    video_file_id = getattr(getattr(message, 'video', None), 'file_id', None)
    # Для фото берём последнюю (наибольшую) версию
    photo_sizes = getattr(message, 'photo', None)
    photo_file_id = photo_sizes[-1].file_id if photo_sizes else None

    # Если пришла медиа — не требуем текст, иначе валидируем текст
    cleaned_text = None
    if sticker_file_id or video_file_id or photo_file_id:
        cleaned_text = sanitize_text(incoming_text) if incoming_text else None
    else:
        is_valid, error = validate_message(incoming_text)
        if not is_valid:
            await message.answer(error or "Сообщение не прошло валидацию")
            return
        cleaned_text = sanitize_text(incoming_text) if incoming_text else None

    # Сохраняем данные во временное состояние для подтверждения
    await state.update_data(
        message_text=cleaned_text,
        sticker_file_id=sticker_file_id,
        video_file_id=video_file_id,
        photo_file_id=photo_file_id,
        source_message_id=message.message_id,
        source_chat_id=message.chat.id,
    )
    await state.set_state(MessageStates.confirming_message)

    # Получаем данные о чате
    data = await state.get_data()
    chat_id = data.get('selected_chat_id')

    chats = await db.get_enabled_chats()
    chat_title = next((chat.title for chat in chats if chat.chat_id == chat_id), f"Чат {chat_id}")

    # Создаем превью
    if sticker_file_id:
        base = "[стикер]"
        preview = base if not cleaned_text else f"{base} {create_message_preview(cleaned_text)}"
    elif video_file_id:
        base = "[видео]"
        preview = base if not cleaned_text else f"{base} {create_message_preview(cleaned_text)}"
    elif photo_file_id:
        base = "[фото]"
        preview = base if not cleaned_text else f"{base} {create_message_preview(cleaned_text)}"
    else:
        preview = create_message_preview(cleaned_text or "")

    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text=get_message('confirm', lang), callback_data="confirm_send"),
        InlineKeyboardButton(text=get_message('edit', lang), callback_data="edit_message"),
        InlineKeyboardButton(text=get_message('save_draft', lang), callback_data="save_draft"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_send")
    )
    builder.adjust(2)

    await message.answer(
        preview,
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "edit_message")
async def edit_message_handler(callback: CallbackQuery, state: FSMContext):
    """Редактирование сообщения"""
    lang = await get_user_language(callback.from_user.id)
    
    await state.set_state(MessageStates.editing_message)
    
    await callback.message.edit_text(
        get_message('edit_message_prompt', lang),
        reply_markup=create_back_keyboard("confirm_message", lang)
    )

@router.message(MessageStates.editing_message)
async def process_message_edit(message: Message, state: FSMContext):
    """Обработка редактирования сообщения"""
    lang = await get_user_language(message.from_user.id)
    
    # Валидация сообщения
    is_valid, error = validate_message(message.text)
    if not is_valid:
        await message.answer(error or "Сообщение не прошло валидацию")
        return
    
    # Очистка текста
    cleaned_text = sanitize_text(message.text)
    
    # Обновляем сообщение и источник (перепривязываем к последнему сообщению)
    await state.update_data(
        message_text=cleaned_text,
        source_message_id=message.message_id,
        source_chat_id=message.chat.id,
    )
    await state.set_state(MessageStates.confirming_message)
    
    # Получаем данные о чате
    data = await state.get_data()
    chat_id = data.get('selected_chat_id')
    
    chats = await db.get_enabled_chats()
    chat_title = next((chat.title for chat in chats if chat.chat_id == chat_id), f"Чат {chat_id}")
    
    # Создаем превью
    preview = create_message_preview(cleaned_text)
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text=get_message('confirm', lang), callback_data="confirm_send"),
        InlineKeyboardButton(text=get_message('edit', lang), callback_data="edit_message"),
        InlineKeyboardButton(text=get_message('save_draft', lang), callback_data="save_draft"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_send")
    )
    builder.adjust(2)
    
    await message.answer(
        preview,
        reply_markup=builder.as_markup()
    )

# === Обработчики подтверждения и отправки ===
@router.callback_query(F.data == "confirm_send")
async def process_message_confirmation(callback: CallbackQuery, state: FSMContext):
    """Подтверждение отправки сообщения"""
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    
    message_text = data.get('message_text')
    sticker_file_id = data.get('sticker_file_id')
    video_file_id = data.get('video_file_id')
    photo_file_id = data.get('photo_file_id')
    chat_id = data.get('selected_chat_id')
    source_message_id = data.get('source_message_id')
    source_chat_id = data.get('source_chat_id')
    
    if not chat_id:
        await callback.answer(get_message('error_invalid_data', lang))
        return
    if not (message_text or sticker_file_id or video_file_id or photo_file_id):
        await callback.answer(get_message('error_invalid_data', lang))
        return
    
    # Проверяем кулдаун еще раз
    can_send = await db.can_send_message(callback.from_user.id, chat_id)
    
    if not can_send:
        remaining = await db.get_cooldown_remaining(callback.from_user.id, chat_id)
        minutes = remaining // 60
        seconds = remaining % 60
        
        if minutes > 0:
            cooldown_text = get_message('spam_warning_minutes', lang).format(minutes=minutes, seconds=seconds)
        else:
            cooldown_text = get_message('spam_warning', lang).format(seconds=remaining)
        
        await callback.answer(cooldown_text, show_alert=True)
        return
    
    try:
        # Отправляем сообщение
        from aiogram import Bot
        bot: Bot = callback.bot
        if bot:
            # Выбираем способ отправки в зависимости от контента
            if sticker_file_id:
                logger.info(f"Send sticker request: user={callback.from_user.id} -> chat={chat_id}")
                sent = await bot.send_sticker(chat_id, sticker=sticker_file_id)
                log_text = "[sticker]"  # для логов
            elif video_file_id:
                logger.info(f"Send video request: user={callback.from_user.id} -> chat={chat_id}")
                sent = await bot.send_video(chat_id, video=video_file_id, caption=message_text or None)
                log_text = "[video]" if not message_text else f"[video] {message_text}"
            elif photo_file_id:
                logger.info(f"Send photo request: user={callback.from_user.id} -> chat={chat_id}")
                sent = await bot.send_photo(chat_id, photo=photo_file_id, caption=message_text or None)
                log_text = "[photo]" if not message_text else f"[photo] {message_text}"
            else:
                logger.info(f"Send text request: user={callback.from_user.id} -> chat={chat_id}, len={len(message_text or '')}")
                sent = await bot.send_message(chat_id, message_text or "")
                log_text = message_text or ""
            logger.info(f"Message sent OK: chat={chat_id}, msg_id={sent.message_id}")

            # Записываем в базу данных (для медиа — сохраняем маркер/подпись)
            await db.record_message(callback.from_user.id, chat_id, log_text)

            # Пытаемся удалить исходное сообщение пользователя в личном чате
            try:
                if source_chat_id and source_message_id:
                    await bot.delete_message(chat_id=source_chat_id, message_id=source_message_id)
            except Exception:
                # Игнорируем ошибки удаления (например, истёк срок или нет прав)
                pass
            
            # Удаляем черновик если был
            await db.delete_draft(callback.from_user.id, chat_id)
            
            await callback.answer(get_message('message_sent', lang))
            await callback.message.edit_text(
                get_message('message_sent', lang),
                reply_markup=create_back_keyboard("menu_send", lang)
            )
            
            # Очищаем состояние
            await state.clear()
            
        else:
            await callback.answer(get_message('error_sending', lang))
            
    except TelegramForbiddenError as e:
        logger.warning(f"Forbidden to send to chat {chat_id}: {e}")
        await callback.answer("Бот не состоит в этом чате или нет прав на отправку.", show_alert=True)
    except TelegramBadRequest as e:
        logger.warning(f"BadRequest when sending to chat {chat_id}: {e}")
        await callback.answer(f"{get_message('error_sending', lang)}: {str(e)}", show_alert=True)
    except Exception as e:
        logger.error(f"Unexpected error sending to chat {chat_id}: {e}")
        await callback.answer(get_message('error_sending', lang), show_alert=True)

@router.callback_query(F.data == "save_draft")
async def save_draft_handler(callback: CallbackQuery, state: FSMContext):
    """Сохранение черновика"""
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    
    message_text = data.get('message_text')
    chat_id = data.get('selected_chat_id')
    
    if message_text and chat_id:
        await db.save_draft(callback.from_user.id, chat_id, message_text)
        await callback.answer(get_message('draft_saved', lang))
    else:
        await callback.answer(get_message('error_invalid_data', lang))
    
    await state.clear()
    await callback.message.edit_text(
        get_message('draft_saved', lang),
        reply_markup=create_back_keyboard("menu_send", lang)
    )

@router.callback_query(F.data == "process_message_cancellation")
async def process_message_cancellation(callback: CallbackQuery, state: FSMContext):
    """Отмена отправки сообщения"""
    lang = await get_user_language(callback.from_user.id)
    
    await state.clear()
    await callback.message.edit_text(
        get_message('message_cancelled', lang),
        reply_markup=create_back_keyboard("menu_send", lang)
    )

# === Обработчики настроек ===
@router.callback_query(F.data == "settings_language")
async def settings_language(callback: CallbackQuery, state: FSMContext):
    """Настройки языка"""
    lang = await get_user_language(callback.from_user.id)
    
    builder = InlineKeyboardBuilder()
    
    for code, name in SUPPORTED_LANGUAGES.items():
        builder.add(InlineKeyboardButton(
            text=f"{name} {'✅' if code == lang else ''}",
            callback_data=f"set_language:{code}"
        ))
    
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_settings"))
    builder.adjust(1)
    
    await callback.message.edit_text(
        get_message('select_language', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data.startswith("set_language:"))
async def set_language(callback: CallbackQuery, state: FSMContext):
    """Установка языка"""
    language = callback.data.split(":")[1]
    lang = await get_user_language(callback.from_user.id)
    
    # Сохраняем настройки
    settings = await db.get_user_settings(callback.from_user.id)
    settings['language'] = language
    await db.save_user_settings(callback.from_user.id, settings)
    
    await callback.answer(get_message('language_changed', language))
    await callback.message.edit_text(
        get_message('language_changed', language),
        reply_markup=create_back_keyboard("menu_settings", language)
    )

@router.callback_query(F.data == "settings_timezone")
async def settings_timezone(callback: CallbackQuery, state: FSMContext):
    """Настройки часового пояса"""
    lang = await get_user_language(callback.from_user.id)
    
    builder = InlineKeyboardBuilder()
    
    for tz, name in TIMEZONES.items():
        builder.add(InlineKeyboardButton(
            text=name,
            callback_data=f"set_timezone:{tz}"
        ))
    
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_settings"))
    builder.adjust(1)
    
    await callback.message.edit_text(
        get_message('select_timezone', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "settings_dm")
async def settings_dm(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    allowed = await db.is_dm_allowed(callback.from_user.id)
    builder = InlineKeyboardBuilder()
    if allowed:
        builder.add(InlineKeyboardButton(text=get_message('dm_allow_off', lang), callback_data="dm_toggle:0"))
    else:
        builder.add(InlineKeyboardButton(text=get_message('dm_allow_on', lang), callback_data="dm_toggle:1"))
    builder.add(InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_settings"))
    builder.adjust(1)
    await callback.message.edit_text(
        get_message('settings_dm', lang),
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data.startswith("dm_toggle:"))
async def dm_toggle(callback: CallbackQuery):
    lang = await get_user_language(callback.from_user.id)
    allowed = callback.data.split(":")[1] == '1'
    await db.set_dm_allowed(callback.from_user.id, allowed)
    await callback.answer(get_message('dm_allowed_on', lang) if allowed else get_message('dm_allowed_off', lang))
    await settings_dm(callback)

@router.callback_query(F.data.startswith("set_timezone:"))
async def set_timezone(callback: CallbackQuery, state: FSMContext):
    """Установка часового пояса"""
    timezone = callback.data.split(":")[1]
    lang = await get_user_language(callback.from_user.id)
    
    # Сохраняем настройки
    settings = await db.get_user_settings(callback.from_user.id)
    settings['timezone'] = timezone
    await db.save_user_settings(callback.from_user.id, settings)
    
    await callback.answer(get_message('timezone_changed', lang))
    await callback.message.edit_text(
        get_message('timezone_changed', lang),
        reply_markup=create_back_keyboard("menu_settings", lang)
    )

# === Админские команды ===
@router.message(Command("admin"))
async def cmd_admin(message: Message):
    """Админская панель"""
    if message.from_user.id != ADMIN_ID:
        lang = await get_user_language(message.from_user.id)
        await message.answer(get_message('admin_only', lang))
        return
    
    lang = await get_user_language(message.from_user.id)
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
        InlineKeyboardButton(text="📝 Логи", callback_data="admin_logs"),
        InlineKeyboardButton(text="✉️ ЛС-логи", callback_data="admin_dm_logs"),
        InlineKeyboardButton(text="📋 Чаты", callback_data="admin_chats"),
        InlineKeyboardButton(text="🚫 Баны", callback_data="admin_bans_menu"),
        InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast"),
        InlineKeyboardButton(text=get_message('back', lang), callback_data="menu_main")
    )
    builder.adjust(2)
    
    await message.answer(
        "🔧 Админская панель",
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "admin_bans_menu")
async def admin_bans_menu(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="➕ Забанить", callback_data="admin_ban_start"),
        InlineKeyboardButton(text="➖ Разбанить", callback_data="admin_unban_start"),
        InlineKeyboardButton(text="🔍 Проверить", callback_data="admin_check_ban_start"),
        InlineKeyboardButton(text="📜 Список банов", callback_data="admin_bans_list"),
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel"),
    )
    builder.adjust(1)
    await callback.message.edit_text("🚫 Управление банами", reply_markup=builder.as_markup())

@router.callback_query(F.data == "admin_ban_start")
async def admin_ban_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(AdminBanStates.waiting_for_ban_input)
    await callback.message.edit_text(
        "Отправьте: <id|@username> [причина]",
        reply_markup=create_back_keyboard("admin_bans_menu", 'ru')
    )

@router.message(AdminBanStates.waiting_for_ban_input)
async def admin_ban_inline_input(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Пустой ввод. Отправьте: <id|@username> [причина]")
        return
    parts = text.split(maxsplit=1)
    target = parts[0]
    reason = parts[1] if len(parts) > 1 else ""
    if target.startswith('@'):
        uid = None
        try:
            chat = await message.bot.get_chat(target.lower())
            uid = getattr(chat, 'id', None)
        except Exception:
            pass
        if uid is None:
            cached_map = await db.get_user_ids_by_usernames_cached([target])
            uid = cached_map.get(target.lstrip('@').lower())
        await db.ban_user(uid, target, reason)
        await db.merge_ban(uid, target, reason)
        await message.answer(f"✅ Забанен {target}{(' (id ' + str(uid) + ')') if uid else ''}.")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        uname = None
        try:
            chat = await message.bot.get_chat(uid)
            uname = getattr(chat, 'username', None)
            if uname:
                uname = '@' + uname
        except Exception:
            pass
        await db.ban_user(uid, uname, reason)
        await db.merge_ban(uid, uname, reason)
        await message.answer(f"✅ Забанен id={uid}{(' (' + uname + ')') if uname else ''}.")
    await state.clear()

@router.callback_query(F.data == "admin_unban_start")
async def admin_unban_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(AdminBanStates.waiting_for_unban_input)
    await callback.message.edit_text(
        "Отправьте: <id|@username> для разбана",
        reply_markup=create_back_keyboard("admin_bans_menu", 'ru')
    )

@router.message(AdminBanStates.waiting_for_unban_input)
async def admin_unban_inline_input(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    target = (message.text or "").strip()
    if not target:
        await message.answer("Пустой ввод. Отправьте: <id|@username>")
        return
    if target.startswith('@'):
        await db.unban_user_by_username(target)
        await message.answer(f"✅ Разбанен {target}")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        await db.unban_user_by_id(uid)
        await message.answer(f"✅ Разбанен id={uid}")
    await state.clear()

@router.callback_query(F.data == "admin_check_ban_start")
async def admin_check_ban_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(AdminBanStates.waiting_for_check_input)
    await callback.message.edit_text(
        "Отправьте: <id|@username> для проверки",
        reply_markup=create_back_keyboard("admin_bans_menu", 'ru')
    )

@router.message(AdminBanStates.waiting_for_check_input)
async def admin_check_ban_inline_input(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    target = (message.text or "").strip()
    if not target:
        await message.answer("Пустой ввод. Отправьте: <id|@username>")
        return
    if target.startswith('@'):
        banned, reason = await db.is_user_banned(None, target)
        await message.answer(f"{target}: {'ДА' if banned else 'НЕТ'}{(' | ' + reason) if reason else ''}")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        banned, reason = await db.is_user_banned(uid, None)
        await message.answer(f"id={uid}: {'ДА' if banned else 'НЕТ'}{(' | ' + reason) if reason else ''}")
    await state.clear()

@router.callback_query(F.data == "admin_bans_list")
async def admin_bans_list_inline(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    total = await db.count_bans()
    bans = await db.list_bans(limit=50, offset=0)
    if not bans:
        await callback.message.edit_text("Список банов пуст", reply_markup=create_back_keyboard("admin_bans_menu", 'ru'))
        return
    lines = [f"Всего: {total}"]
    for b in bans:
        ts = datetime.fromtimestamp(b['banned_at']).strftime('%d.%m %H:%M') if b['banned_at'] else '-'
        label = f"@{b['username']}" if b['username'] else f"id={b['user_id']}"
        lines.append(f"{ts} | {label} | {b['reason'] or ''}")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "..."
    await callback.message.edit_text(text, reply_markup=create_back_keyboard("admin_bans_menu", 'ru'))

@router.message(Command("ban"))
async def admin_ban(message: Message):
    """Бан по id или @username. Пример: /ban 123456 Спам или /ban @user Мат."""
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Использование: /ban <user_id|@username> [причина]")
        return
    target = parts[1]
    reason = parts[2] if len(parts) > 2 else ""
    if target.startswith('@'):
        # Пробуем получить id по username для связки
        uid = None
        try:
            chat = await message.bot.get_chat(target.lower())
            uid = getattr(chat, 'id', None)
        except Exception:
            pass
        if uid is None:
            # Пытаемся взять из локального кэша профилей
            cached_map = await db.get_user_ids_by_usernames_cached([target])
            uid = cached_map.get(target.lstrip('@').lower())
        await db.ban_user(uid, target, reason)
        await db.merge_ban(uid, target, reason)
        await message.answer(f"✅ Забанен {target}{(' (id ' + str(uid) + ')') if uid else ''}. {('Причина: ' + reason) if reason else ''}")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        # Пробуем узнать username
        uname = None
        try:
            chat = await message.bot.get_chat(uid)
            uname = getattr(chat, 'username', None)
            if uname:
                uname = '@' + uname
        except Exception:
            pass
        await db.ban_user(uid, uname, reason)
        await db.merge_ban(uid, uname, reason)
        await message.answer(f"✅ Забанен id={uid}{(' (' + uname + ')') if uname else ''}. {('Причина: ' + reason) if reason else ''}")

@router.message(Command("is_banned"))
async def admin_is_banned(message: Message):
    """Проверка: забанен ли пользователь. /is_banned <id|@username>"""
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /is_banned <user_id|@username>")
        return
    target = parts[1]
    if target.startswith('@'):
        banned, reason = await db.is_user_banned(None, target)
        await message.answer(f"{target}: {'ДА' if banned else 'НЕТ'}{(' | ' + reason) if reason else ''}")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        banned, reason = await db.is_user_banned(uid, None)
        await message.answer(f"id={uid}: {'ДА' if banned else 'НЕТ'}{(' | ' + reason) if reason else ''}")

@router.message(Command("bans"))
async def admin_bans(message: Message):
    """Список банов (первые 50)."""
    if message.from_user.id != ADMIN_ID:
        return
    total = await db.count_bans()
    bans = await db.list_bans(limit=50, offset=0)
    if not bans:
        await message.answer("Список банов пуст")
        return
    lines = [f"Всего: {total}"]
    for b in bans:
        ts = datetime.fromtimestamp(b['banned_at']).strftime('%d.%m %H:%M') if b['banned_at'] else '-'
        label = f"@{b['username']}" if b['username'] else f"id={b['user_id']}"
        lines.append(f"{ts} | {label} | {b['reason'] or ''}")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "..."
    await message.answer(text)

@router.message(Command("unban"))
async def admin_unban(message: Message):
    """Разбан по id или @username. Пример: /unban 123456 или /unban @user"""
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /unban <user_id|@username>")
        return
    target = parts[1]
    if target.startswith('@'):
        await db.unban_user_by_username(target)
        await message.answer(f"✅ Разбанен {target}")
    else:
        try:
            uid = int(target)
        except ValueError:
            await message.answer("ID должен быть числом или используйте @username")
            return
        await db.unban_user_by_id(uid)
        await message.answer(f"✅ Разбанен id={uid}")

@router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    """Админская статистика"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    # Получаем статистику (точно из БД)
    total_users = await db.count_total_users()
    active_30d = await db.count_active_users(60*60*24*30)
    total_messages = await db.count_total_messages()
    last_ts = await db.get_last_message_time()
    last_str = datetime.fromtimestamp(last_ts).strftime('%d.%m %H:%M') if last_ts else 'Нет'

    stats_text = (
        "📊 Статистика бота:\n\n"
        f"👥 Пользователей (всего): {total_users}\n"
        f"👤 Активных за 30д: {active_30d}\n"
        f"📨 Сообщений: {total_messages}\n"
        f"🕐 Последнее сообщение: {last_str}"
    )
    
    await callback.message.edit_text(
        stats_text,
        reply_markup=create_back_keyboard("admin_panel", 'ru')
    )

@router.message(Command("cleanup_users"))
async def admin_cleanup_users(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    # Удаляем аномальные записи с user_id < 100000 (можно настроить порог)
    removed = await db.cleanup_invalid_users(min_user_id=100000)
    lines = ["🧹 Очистка завершена:"]
    for table, cnt in removed.items():
        lines.append(f"{table}: -{cnt}")
    await message.answer("\n".join(lines))

@router.message(Command("cleanup_users_preview"))
async def admin_cleanup_users_preview(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    # Покажем, сколько будет удалено без удаления
    from aiogram.utils.markdown import bold
    preview = await db.preview_cleanup_invalid_users(min_user_id=100000)
    lines = ["Предпросмотр очистки (user_id < 100000):"]
    for table, cnt in preview.items():
        lines.append(f"{table}: {cnt}")
    lines.append("\nВыполнить: /cleanup_users")
    await message.answer("\n".join(lines))

@router.callback_query(F.data == "admin_logs")
async def admin_logs(callback: CallbackQuery):
    """Админские логи"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    logs = await db.get_message_logs(limit=20)
    
    if not logs:
        await callback.message.edit_text(
            "📝 Логов пока нет",
            reply_markup=create_back_keyboard("admin_panel", 'ru')
        )
        return
    
    # Подгружаем username для пользователей из логов
    user_ids = {log['user_id'] for log in logs}
    username_by_id: dict[int, str] = {}
    bot: Bot = callback.bot
    for uid in user_ids:
        try:
            chat = await bot.get_chat(uid)
            if getattr(chat, 'username', None):
                username_by_id[uid] = f"@{chat.username}"
            else:
                full_name = f"{getattr(chat, 'first_name', '')} {getattr(chat, 'last_name', '')}".strip()
                username_by_id[uid] = full_name or str(uid)
        except Exception:
            username_by_id[uid] = str(uid)

    log_text = "📝 Последние сообщения:\n\n"
    
    for log in logs:
        timestamp = datetime.fromtimestamp(log['timestamp']).strftime('%d.%m %H:%M')
        user_label = username_by_id.get(log['user_id'], str(log['user_id']))
        log_text += f"{timestamp} | {user_label} (id {log['user_id']}) → Chat {log['chat_id']} | {log['message']}\n"
    
    # Обрезаем если слишком длинное
    if len(log_text) > 4000:
        log_text = log_text[:4000] + "..."
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="📥 Скачать логи", callback_data="admin_download_logs"),
        InlineKeyboardButton(text="🗑️ Очистить логи", callback_data="admin_clear_logs_confirm"),
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel")
    )
    builder.adjust(1)
    
    await callback.message.edit_text(
        log_text,
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "admin_download_logs")
async def admin_download_logs(callback: CallbackQuery):
    """Скачивание логов"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    logs = await db.get_message_logs(limit=1000)
    
    if not logs:
        await callback.answer("Логов нет для скачивания")
        return
    
    # Готовим in-memory файл (без диска)
    user_ids = list({log['user_id'] for log in logs})
    username_by_id: dict[int, str] = {}
    bot: Bot = callback.bot
    cached = await db.get_usernames_cached(user_ids)
    missing = []
    for uid in user_ids:
        if uid in cached:
            data = cached[uid]
            if data.get('username'):
                username_by_id[uid] = f"@{data['username']}"
            else:
                full_name = f"{data.get('first_name') or ''} {data.get('last_name') or ''}".strip()
                username_by_id[uid] = full_name or str(uid)
        else:
            missing.append(uid)
    sem = asyncio.Semaphore(10)
    async def fetch_and_cache(u: int):
        async with sem:
            try:
                chat = await bot.get_chat(u)
                uname = getattr(chat, 'username', None)
                first_name = getattr(chat, 'first_name', None)
                last_name = getattr(chat, 'last_name', None)
                await db.upsert_user_profile(u, uname, first_name, last_name)
                if uname:
                    username_by_id[u] = f"@{uname}"
                else:
                    full_name = f"{first_name or ''} {last_name or ''}".strip()
                    username_by_id[u] = full_name or str(u)
            except Exception:
                username_by_id[u] = str(u)
    await asyncio.gather(*(fetch_and_cache(u) for u in missing))

    lines = []
    for log in logs:
        timestamp = datetime.fromtimestamp(log['timestamp']).strftime('%d.%m %H:%M')
        user_label = username_by_id.get(log['user_id'], str(log['user_id']))
        lines.append(f"{timestamp} | {user_label} (id {log['user_id']}) → Chat {log['chat_id']} | {log['message']}")
    content = ("\n".join(lines)).encode('utf-8')
    buf = BufferedInputFile(content, filename='message_logs.txt')

    bot: Bot = callback.bot
    if bot:
        await bot.send_document(
            callback.from_user.id,
            buf,
            caption="📝 Логи сообщений"
        )
    
    await callback.answer("Логи отправлены")

@router.callback_query(F.data == "admin_clear_logs_confirm")
async def admin_clear_logs_confirm(callback: CallbackQuery):
    """Подтверждение очистки логов"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="✅ Да, очистить", callback_data="admin_clear_logs"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin_logs")
    )
    builder.adjust(2)
    
    await callback.message.edit_text(
        "🗑️ Вы уверены, что хотите очистить все логи?",
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "admin_clear_logs")
async def admin_clear_logs(callback: CallbackQuery):
    """Очистка логов"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    await db.clear_message_logs()
    await callback.answer("Логи очищены")
    await callback.message.edit_text(
        "✅ Логи очищены",
        reply_markup=create_back_keyboard("admin_panel", 'ru')
    )

@router.callback_query(F.data == "admin_dm_logs")
async def admin_dm_logs(callback: CallbackQuery):
    """Логи личных сообщений"""
    if callback.from_user.id != ADMIN_ID:
        return
    logs = await db.get_dm_logs(limit=20)
    if not logs:
        await callback.message.edit_text(
            "✉️ ЛС-логов пока нет",
            reply_markup=create_back_keyboard("admin_panel", 'ru')
        )
        return

    # Собираем имена отправителей и получателей
    user_ids = set()
    for l in logs:
        user_ids.add(l['sender_id'])
        user_ids.add(l['recipient_id'])
    profiles = await db.get_usernames_cached(list(user_ids))

    def label(uid: int) -> str:
        info = profiles.get(uid) or {}
        uname = info.get('username')
        if uname:
            return f"@{uname}"
        name = f"{(info.get('first_name') or '').strip()} {(info.get('last_name') or '').strip()}".strip()
        return name or str(uid)

    text = "✉️ Последние ЛС-сообщения:\n\n"
    for l in logs:
        ts = datetime.fromtimestamp(l['timestamp']).strftime('%d.%m %H:%M')
        sender_label = f"{label(l['sender_id'])} (id {l['sender_id']})"
        recipient_label = f"{label(l['recipient_id'])} (id {l['recipient_id']})"
        text += f"{ts} | {sender_label} → {recipient_label} | {l['message']}\n"
    if len(text) > 4000:
        text = text[:4000] + "..."

    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="📥 Скачать", callback_data="admin_download_dm_logs"),
        InlineKeyboardButton(text="🗑️ Очистить", callback_data="admin_clear_dm_logs_confirm"),
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel"),
    )
    builder.adjust(1)
    await callback.message.edit_text(text, reply_markup=builder.as_markup())

@router.callback_query(F.data == "admin_download_dm_logs")
async def admin_download_dm_logs(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    logs = await db.get_dm_logs(limit=1000)
    if not logs:
        await callback.answer("ЛС-логов нет для скачивания")
        return
    user_ids = set()
    for l in logs:
        user_ids.add(l['sender_id'])
        user_ids.add(l['recipient_id'])
    profiles = await db.get_usernames_cached(list(user_ids))
    def label(uid: int) -> str:
        info = profiles.get(uid) or {}
        uname = info.get('username')
        if uname:
            return f"@{uname}"
        name = f"{(info.get('first_name') or '').strip()} {(info.get('last_name') or '').strip()}".strip()
        return name or str(uid)
    lines = []
    for l in logs:
        ts = datetime.fromtimestamp(l['timestamp']).strftime('%d.%m %H:%M')
        sender_label = f"{label(l['sender_id'])} (id {l['sender_id']})"
        recipient_label = f"{label(l['recipient_id'])} (id {l['recipient_id']})"
        lines.append(f"{ts} | {sender_label} → {recipient_label} | {l['message']}")
    content = ("\n".join(lines)).encode('utf-8')
    buf = BufferedInputFile(content, filename='dm_logs.txt')
    await callback.bot.send_document(callback.from_user.id, buf, caption="✉️ Логи ЛС")
    await callback.answer("ЛС-логи отправлены")

@router.callback_query(F.data == "admin_clear_dm_logs_confirm")
async def admin_clear_dm_logs_confirm(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="✅ Да, очистить", callback_data="admin_clear_dm_logs"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin_dm_logs"),
    )
    builder.adjust(2)
    await callback.message.edit_text("🗑️ Очистить все ЛС-логи?", reply_markup=builder.as_markup())

@router.callback_query(F.data == "admin_clear_dm_logs")
async def admin_clear_dm_logs(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    await db.clear_dm_logs()
    await callback.answer("ЛС-логи очищены")
    await callback.message.edit_text(
        "✅ ЛС-логи очищены",
        reply_markup=create_back_keyboard("admin_panel", 'ru')
    )

@router.callback_query(F.data == "admin_chats")
async def admin_chats(callback: CallbackQuery):
    """Управление чатами"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    chats = await db.get_all_chats()
    
    if not chats:
        await callback.message.edit_text(
            "📋 Чатов пока нет",
            reply_markup=create_back_keyboard("admin_panel", 'ru')
        )
        return
    
    builder = InlineKeyboardBuilder()
    
    for chat in chats:
        status = "✅" if chat.enabled else "❌"
        builder.add(InlineKeyboardButton(
            text=f"{status} {chat.title}",
            callback_data=f"toggle_chat:{chat.chat_id}"
        ))
    
    builder.add(
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel")
    )
    builder.adjust(1)
    
    await callback.message.edit_text(
        "📋 Управление чатами",
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data.startswith("toggle_chat:"))
async def toggle_chat(callback: CallbackQuery):
    """Переключение состояния чата"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    chat_id = int(callback.data.split(":")[1])
    
    # Получаем текущее состояние (включая отключенные)
    chats = await db.get_all_chats()
    current_chat = next((chat for chat in chats if chat.chat_id == chat_id), None)
    
    if current_chat:
        # Переключаем состояние
        new_enabled = not current_chat.enabled
        await db.add_chat(chat_id, current_chat.title, new_enabled)
        
        status = "включен" if new_enabled else "отключен"
        await callback.answer(f"Чат {status}")
    
    # Обновляем список
    await admin_chats(callback)

# Кнопка обновления списка чатов удалена как неиспользуемая

@router.callback_query(F.data == "admin_panel")
async def admin_back(callback: CallbackQuery):
    """Возврат в админскую панель"""
    if callback.from_user.id != ADMIN_ID:
        return
    
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
        InlineKeyboardButton(text="📝 Логи", callback_data="admin_logs"),
        InlineKeyboardButton(text="✉️ ЛС-логи", callback_data="admin_dm_logs"),
        InlineKeyboardButton(text="📋 Чаты", callback_data="admin_chats"),
        InlineKeyboardButton(text="🚫 Баны", callback_data="admin_bans_menu"),
        InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast"),
        InlineKeyboardButton(text="⬅️ Назад", callback_data="menu_main")
    )
    builder.adjust(2)
    
    await callback.message.edit_text(
        "🔧 Админская панель",
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext):
    """Начало рассылки: запросить текст"""
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(AdminBroadcastStates.waiting_for_text)
    await callback.message.edit_text(
        "📢 Введите текст рассылки и отправьте сообщением. Чтобы отменить — /cancel",
        reply_markup=create_back_keyboard("admin_panel")
    )

@router.message(AdminBroadcastStates.waiting_for_text)
async def admin_broadcast_send(message: Message, state: FSMContext):
    """Отправка рассылки всем пользователям"""
    if message.from_user.id != ADMIN_ID:
        return
    text = sanitize_text(message.text or "")
    if not text:
        await message.answer("Текст пустой")
        return

    # Отправляем только активным пользователям за последние 180 дней
    user_ids = await db.get_active_user_ids(active_within_seconds=60*60*24*180)
    sent = 0
    failed = 0
    bot: Bot = message.bot

    # Шлём батчами по 20 с небольшим слипом, чтобы не упираться в лимиты
    batch_size = 20
    for i in range(0, len(user_ids), batch_size):
        batch = user_ids[i:i+batch_size]
        tasks = []
        for uid in batch:
            tasks.append(_safe_send(bot, uid, text))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if r is True:
                sent += 1
            else:
                failed += 1
        await asyncio.sleep(0.5)

    await state.clear()
    await message.answer(f"📢 Рассылка завершена. Успешно: {sent}, ошибок: {failed}")

async def _safe_send(bot: Bot, user_id: int, text: str) -> bool:
    try:
        await bot.send_message(user_id, text)
        return True
    except TelegramForbiddenError:
        return False
    except TelegramRetryAfter as e:
        await asyncio.sleep(e.retry_after)
        return False
    except Exception:
        return False

# === Обработчики избранного ===
@router.callback_query(F.data.startswith("add_favorite:"))
async def add_favorite_chat(callback: CallbackQuery):
    """Добавление чата в избранное"""
    chat_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    
    await db.add_favorite(callback.from_user.id, chat_id)
    await callback.answer(get_message('favorite_added', lang))
    # Обновляем текущее меню (реальное время)
    if callback.message and callback.message.text == get_message('select_chat', lang):
        # Перерисовываем меню отправки (звезда и кнопка меняются)
        from aiogram import Bot
        await menu_send_message(callback, bot=callback.bot)  # type: ignore
        return
    if callback.message and callback.message.text == get_message('favorites', lang):
        await menu_favorites(callback)

@router.callback_query(F.data.startswith("remove_favorite:"))
async def remove_favorite_chat(callback: CallbackQuery):
    """Удаление чата из избранного"""
    chat_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    
    await db.remove_favorite(callback.from_user.id, chat_id)
    await callback.answer(get_message('favorite_removed', lang))
    # Обновляем текущее меню (реальное время)
    if callback.message and callback.message.text == get_message('select_chat', lang):
        from aiogram import Bot
        await menu_send_message(callback, bot=callback.bot)  # type: ignore
        return
    if callback.message and callback.message.text == get_message('favorites', lang):
        await menu_favorites(callback)

# === Обработчики событий чата ===
@router.my_chat_member()
async def handle_my_chat_member(event):
    """Обработка изменений статуса бота в чате"""
    chat_id = event.chat.id
    chat_title = event.chat.title or f"Чат {chat_id}"
    
    # Если бота добавили в чат
    if event.new_chat_member.status in ['member', 'administrator']:
        # Добавляем или обновляем title, не переопределяя вручную отключённый статус
        await db.upsert_chat_preserve_enabled(chat_id, chat_title)
    # Если бота удалили из чата
    elif event.new_chat_member.status == 'left':
        await db.add_chat(chat_id, chat_title, enabled=False)

@router.chat_member()
async def handle_chat_member(event):
    """Обработка изменений участников чата"""
    # Можно добавить логику для отслеживания активности в чате
    pass

@router.chat_join_request()
async def handle_chat_join_request(event):
    """Обработка запросов на вступление в чат"""
    # Автоматически одобряем запросы если бот имеет права
    try:
        await event.approve()
    except Exception:
        pass

# === Обработчик всех сообщений ===
@router.message()
async def handle_all_messages(message: Message):
    """Обработчик всех остальных сообщений"""
    # Блокируем забаненных
    banned, reason = await db.is_user_banned(message.from_user.id, getattr(message.from_user, 'username', None))
    if banned:
        await message.answer("🚫 Доступ запрещен. Вы нарушили правила общения.")
        return
    # Если сообщение не обработано другими хендлерами
    if message.chat.type != 'private':
        return
    
    lang = await get_user_language(message.from_user.id)
    
    await message.answer(
        get_message('unknown_command', lang),
        reply_markup=await create_main_menu_keyboard(message.from_user.id)
    )
