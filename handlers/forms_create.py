import re
from datetime import datetime, date
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database import db
from states import CreateFormSG
from keyboards import cancel_kb, confirm_create_kb, back_to_menu_kb

router = Router()

def _plural_years(age: int) -> str:
    if 11 <= (age % 100) <= 19:
        return f"{age} лет"
    last = age % 10
    if last == 1:
        return f"{age} год"
    if 2 <= last <= 4:
        return f"{age} года"
    return f"{age} лет"

def parse_birth_and_calc_age(raw_text: str) -> str | None:
    clean = raw_text.strip().replace("/", ".").replace("-", ".")
    try:
        bdate = datetime.strptime(clean, "%d.%m.%Y").date()
    except ValueError:
        return None
    today = date.today()
    if bdate > today or bdate.year < 1920:
        return None
    age = today.year - bdate.year - (
        (today.month, today.day) < (bdate.month, bdate.day)
    )
    return f"{_plural_years(age)} ({bdate.strftime('%d.%m.%Y')})"

def refresh_age_display(age_birth_str: str) -> str:
    match = re.search(r"(\d{2}\.\d{2}\.\d{4})", age_birth_str)
    if match:
        recalculated = parse_birth_and_calc_age(match.group(1))
        if recalculated:
            return recalculated
    return age_birth_str

def format_form_caption(form_data: dict, form_id: int | str = "НОВАЯ") -> str:
    status_map = {
        "pending": "⏳ На проверке",
        "approved": "✅ Одобрена",
        "rejected": "❌ Отклонена",
    }
    st = status_map.get(form_data.get("status", ""), "")
    st_line = f"Статус: {st}\n" if st else ""
    reason = form_data.get("reject_reason")
    reason_line = f"❗ Причина отказа: <i>{reason}</i>\n" if reason else ""
    actual_age_birth = refresh_age_display(form_data["age_birth"])

    return (
        f"<b>Анкета #{form_id}</b>\n"
        f"{st_line}{reason_line}\n"
        f"<b>Имя:</b> {form_data['name']}\n"
        f"<b>Возраст и дата рождения:</b> {actual_age_birth}\n"
        f"<b>ИД ТГ аккаунта:</b> <code>{form_data['target_tg_id']}</code>\n"
        f"<b>Теги:</b> {form_data['tags']}"
    )

async def notify_moderators(bot: Bot):
    staff = await db.get_staff_by_roles(["dev", "owner", "editor"])
    pending_forms = await db.get_forms(status="pending")
    if not pending_forms:
        return

    for member in staff:
        chat_id = member["user_id"]
        role = member.get("role")
        visible_forms = [
            f
            for f in pending_forms
            if role in ("dev", "owner") or "#vanish" not in f.get("tags", "").lower()
        ]
        total_pending = len(visible_forms)
        if total_pending == 0:
            continue

        kb = InlineKeyboardBuilder()
        kb.button(text="👀 Перейти к проверке", callback_data="list_forms:pending")
        markup = kb.as_markup()
        text = f"🔔 <b>Появилась новая анкета на одобрение x{total_pending}</b>"

        existing = await db.get_notification(chat_id)
        if existing:
            try:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=existing["message_id"],
                    text=text,
                    reply_markup=markup,
                    parse_mode="HTML",
                )
                await db.upsert_notification(
                    chat_id, existing["message_id"], total_pending
                )
                continue
            except Exception:
                pass
        try:
            sent = await bot.send_message(
                chat_id=chat_id, text=text, reply_markup=markup, parse_mode="HTML"
            )
            await db.upsert_notification(chat_id, sent.message_id, total_pending)
        except Exception:
            pass

@router.callback_query(F.data == "create_form")
async def start_create_form(callback: CallbackQuery, state: FSMContext):
    user = await db.get_user(callback.from_user.id)
    role = user.get("role") if user else "guest"
    can_create = role in ("dev", "owner", "admin") or (
        role == "editor" and user.get("editor_can_create")
    )
    if not can_create:
        await callback.answer("У вас нет прав на создание анкет.", show_alert=True)
        return

    await state.clear()
    await state.set_state(CreateFormSG.choose_mode)

    kb = InlineKeyboardBuilder()
    kb.button(text="📝 Пошаговое заполнение", callback_data="mode_step")
    kb.button(text="📄 Цельным сообщением (сразу всё)", callback_data="mode_bulk")
    kb.button(text="❌ Отмена", callback_data="main_menu")
    kb.adjust(1)

    msg_text = (
        "➕ <b>Создание новой анкеты</b>\n\n"
        "Выберите удобный способ заполнения:"
    )
    if callback.message.photo or callback.message.video:
        await callback.message.delete()
        await callback.message.answer(
            msg_text, reply_markup=kb.as_markup(), parse_mode="HTML"
        )
    else:
        await callback.message.edit_text(
            msg_text, reply_markup=kb.as_markup(), parse_mode="HTML"
        )
    await callback.answer()

# --- РЕЖИМ ЦЕЛЬНОГО ЗАПОЛНЕНИЯ ---
@router.callback_query(CreateFormSG.choose_mode, F.data == "mode_bulk")
async def cb_mode_bulk(callback: CallbackQuery, state: FSMContext):
    await state.set_state(CreateFormSG.bulk_input)
    await callback.message.edit_text(
        "📄 <b>Цельное заполнение анкеты</b>\n\n"
        "Отправьте <b>ОДНИМ сообщением</b> фото или видео, а в подписи к нему укажите данные по шаблону:\n\n"
        "<code>Имя: Иван\n"
        "Дата рождения: 14.05.2005\n"
        "ИД: 123456789\n"
        "Теги: #актив, #москва</code>",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(CreateFormSG.bulk_input)
async def msg_process_bulk(message: Message, state: FSMContext):
    if message.photo:
        media_type, file_id = "photo", message.photo[-1].file_id
    elif message.video:
        media_type, file_id = "video", message.video.file_id
    else:
        await message.answer(
            "⚠️ Прикрепите к сообщению <b>фото</b> или <b>видео</b> с заполненным текстом в подписи!",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    caption = message.caption or ""
    name_m = re.search(r"имя\s*:\s*(.+)", caption, re.IGNORECASE)
    birth_m = re.search(r"(?:дата рождения|др|возраст)\s*:\s*(.+)", caption, re.IGNORECASE)
    id_m = re.search(r"(?:ид|id|ид тг аккаунта)\s*:\s*(\d+)", caption, re.IGNORECASE)
    tags_m = re.search(r"теги\s*:\s*(.+)", caption, re.IGNORECASE)

    if not (name_m and birth_m and id_m and tags_m):
        await message.answer(
            "⚠️ Не удалось распознать все поля! Убедитесь, что в подписи есть все 4 строчки:\n\n"
            "<code>Имя: ...\nДата рождения: 14.05.2005\nИД: 123456789\nТеги: #тег</code>",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    formatted_birth = parse_birth_and_calc_age(birth_m.group(1))
    if not formatted_birth:
        await message.answer(
            "⚠️ Неверный формат даты рождения! Укажите дату в виде <code>ДД.ММ.ГГГГ</code>:",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    tg_id = id_m.group(1).strip()
    existing = await db.get_form_by_tg_id(tg_id)
    if existing:
        user = await db.get_user(message.from_user.id)
        is_vanish = "#vanish" in existing.get("tags", "").lower()
        if is_vanish and user.get("role") not in ("dev", "owner"):
            await message.answer(
                "❌ <b>Ошибка! Этот Telegram ID недоступен для добавления.</b>",
                reply_markup=cancel_kb(),
                parse_mode="HTML",
            )
        else:
            await message.answer(
                f"❌ <b>Ошибка!</b> Пользователь с ID <code>{tg_id}</code> уже записан в <b>Анкету #{existing['id']}</b> ({existing['name']}).",
                reply_markup=cancel_kb(),
                parse_mode="HTML",
            )
        return

    await state.update_data(
        media_type=media_type,
        media_file_id=file_id,
        name=name_m.group(1).strip(),
        age_birth=formatted_birth,
        target_tg_id=tg_id,
        tags=tags_m.group(1).strip(),
    )
    data = await state.get_data()
    await state.set_state(CreateFormSG.confirm)

    preview = "🔍 <b>Проверьте анкету перед отправкой:</b>\n\n" + format_form_caption(data)
    if media_type == "photo":
        await message.answer_photo(
            photo=file_id, caption=preview, reply_markup=confirm_create_kb(), parse_mode="HTML"
        )
    else:
        await message.answer_video(
            video=file_id, caption=preview, reply_markup=confirm_create_kb(), parse_mode="HTML"
        )

# --- РЕЖИМ ПОШАГОВОГО ЗАПОЛНЕНИЯ ---
@router.callback_query(CreateFormSG.choose_mode, F.data == "mode_step")
async def cb_mode_step(callback: CallbackQuery, state: FSMContext):
    await state.set_state(CreateFormSG.media)
    await callback.message.edit_text(
        "📝 <b>Создание новой анкеты (Шаг 1 из 5)</b>\n\n"
        "Отправьте <b>фотографию</b> или <b>видео</b> для анкеты:",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(CreateFormSG.media)
async def step_media(message: Message, state: FSMContext):
    if message.photo:
        media_type, file_id = "photo", message.photo[-1].file_id
    elif message.video:
        media_type, file_id = "video", message.video.file_id
    else:
        await message.answer(
            "⚠️ Пожалуйста, отправьте именно <b>фото</b> или <b>видео</b>.",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    await state.update_data(media_type=media_type, media_file_id=file_id)
    await state.set_state(CreateFormSG.name)
    await message.answer(
        "📝 <b>Шаг 2 из 5</b>\n\nВведите <b>Имя</b>:",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )

@router.message(CreateFormSG.name, F.text)
async def step_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(CreateFormSG.age_birth)
    await message.answer(
        "📝 <b>Шаг 3 из 5</b>\n\n"
        "Введите <b>дату рождения</b> в формате <code>ДД.ММ.ГГГГ</code>\n"
        "<i>(Например: 15.08.2006 — возраст бот посчитает автоматически)</i>:",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )

@router.message(CreateFormSG.age_birth, F.text)
async def step_age_birth(message: Message, state: FSMContext):
    formatted = parse_birth_and_calc_age(message.text)
    if not formatted:
        await message.answer(
            "⚠️ Неверный формат даты! Введите дату рождения строго в виде "
            "<code>ДД.ММ.ГГГГ</code> (например: <code>24.03.2004</code>):",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    await state.update_data(age_birth=formatted)
    await state.set_state(CreateFormSG.target_tg_id)
    await message.answer(
        f"✅ Записано: <b>{formatted}</b>\n\n"
        "📝 <b>Шаг 4 из 5</b>\n\n"
        "Введите <b>ИД ТГ аккаунта</b> (цифрами) или перешлите сообщение от пользователя:",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )

@router.message(CreateFormSG.target_tg_id)
async def step_tg_id(message: Message, state: FSMContext):
    tg_id = None
    if message.forward_from:
        tg_id = str(message.forward_from.id)
    elif message.text and message.text.strip().isdigit():
        tg_id = message.text.strip()

    if not tg_id:
        await message.answer(
            "⚠️ Не удалось определить числовой ID. Введите <b>цифровой ID</b> вручную:",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
        return

    existing = await db.get_form_by_tg_id(tg_id)
    if existing:
        user = await db.get_user(message.from_user.id)
        is_vanish = "#vanish" in existing.get("tags", "").lower()
        if is_vanish and user.get("role") not in ("dev", "owner"):
            await message.answer(
                "❌ <b>Ошибка! Этот Telegram ID недоступен для добавления.</b>\n\n"
                "Анкета с таким ID уже зарегистрирована в системе или скрыта настройками безопасности.\n"
                "Введите <b>другой ID</b> или нажмите «Отмена»:",
                reply_markup=cancel_kb(),
                parse_mode="HTML",
            )
        else:
            await message.answer(
                f"❌ <b>Ошибка! Пользователь с таким Telegram ID уже существует в базе данных.</b>\n\n"
                f"📄 Найдена: <b>Анкета #{existing['id']}</b> ({existing['name']})\n"
                "Создание повторной анкеты невозможно. Напишите <b>Владельцу</b> или <b>Разработчику</b>.\n\n"
                "Введите <b>другой ID</b> или нажмите «Отмена»:",
                reply_markup=cancel_kb(),
                parse_mode="HTML",
            )
        return

    await state.update_data(target_tg_id=tg_id)
    await state.set_state(CreateFormSG.tags)
    await message.answer(
        "📝 <b>Шаг 5 из 5</b>\n\n"
        "Введите <b>Теги</b> (например: <code>#актив, #москва</code>):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )

@router.message(CreateFormSG.tags, F.text)
async def step_tags(message: Message, state: FSMContext):
    await state.update_data(tags=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateFormSG.confirm)

    caption = "🔍 <b>Проверьте анкету перед отправкой:</b>\n\n" + format_form_caption(
        data
    )
    if data["media_type"] == "photo":
        await message.answer_photo(
            photo=data["media_file_id"],
            caption=caption,
            reply_markup=confirm_create_kb(),
            parse_mode="HTML",
        )
    else:
        await message.answer_video(
            video=data["media_file_id"],
            caption=caption,
            reply_markup=confirm_create_kb(),
            parse_mode="HTML",
        )

@router.callback_query(CreateFormSG.confirm, F.data == "confirm_form_yes")
async def confirm_create_form(callback: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    existing = await db.get_form_by_tg_id(data["target_tg_id"])
    if existing:
        await state.clear()
        await callback.message.delete()
        await callback.message.answer(
            "❌ <b>Ошибка!</b> Пользователь с этим Telegram ID уже существует в базе.",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await callback.answer()
        return

    user = await db.get_user(callback.from_user.id)
    status = "pending" if user.get("role") == "admin" else "approved"

    created = await db.create_form(
        media_type=data["media_type"],
        media_file_id=data["media_file_id"],
        name=data["name"],
        age_birth=data["age_birth"],
        target_tg_id=data["target_tg_id"],
        tags=data["tags"],
        author_id=callback.from_user.id,
        status=status,
    )
    await db.add_log(
        user_id=callback.from_user.id,
        action_type="CREATE",
        details=f"Создана анкета #{created['id']} ({created['name']}) со статусом {status}",
        form_id=created["id"],
    )
    await state.clear()
    await callback.message.delete()

    if status == "pending":
        await callback.message.answer(
            f"✅ <b>Анкета #{created['id']}</b> сохранена и отправлена на одобрение!",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await notify_moderators(bot)
    else:
        await callback.message.answer(
            f"✅ <b>Анкета #{created['id']}</b> сразу опубликована в системе!",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
    await callback.answer()
