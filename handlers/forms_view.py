import math
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database import db
from utils import punishments as pun
from states import SearchFormSG, ReportFormSG
from keyboards import (
    form_actions_kb,
    back_to_menu_kb,
    cancel_kb,
    is_form_protected,
)
from handlers.forms_create import format_form_caption

router = Router()

PAGE_SIZE = 10

def can_see_form(form: dict, user: dict) -> bool:
    role = user.get("role")
    if role in ("dev", "owner"):
        return True
    if "#vanish" in form.get("tags", "").lower():
        return False
    if role == "admin" and form["author_id"] != user["user_id"]:
        return False
    return True

def build_forms_page_kb(forms: list[dict], mode: str, page: int):
    total = len(forms)
    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    page = max(1, min(page, total_pages))
    start = (page - 1) * PAGE_SIZE
    chunk = forms[start : start + PAGE_SIZE]

    kb = InlineKeyboardBuilder()
    st_icons = {"pending": "⏳", "approved": "✅", "rejected": "❌"}

    for f in chunk:
        icon = st_icons.get(f["status"], "")
        vanish_mark = " 👻" if "#vanish" in f.get("tags", "").lower() else ""
        kb.button(
            text=f"{icon}{vanish_mark} Анкета #{f['id']} — {f['name']}",
            callback_data=f"view_form:{f['id']}",
        )
    kb.adjust(1)

    if total_pages > 1:
        nav = InlineKeyboardBuilder()
        prev_p = total_pages if page == 1 else page - 1
        next_p = 1 if page == total_pages else page + 1
        nav.button(text="⬅️", callback_data=f"forms_page:{mode}:{prev_p}")
        nav.button(
            text=f"📄 {page} / {total_pages}",
            callback_data=f"forms_pick:{mode}:{page}",
        )
        nav.button(text="➡️", callback_data=f"forms_page:{mode}:{next_p}")
        nav.adjust(3)
        kb.attach(nav)

    back_kb = InlineKeyboardBuilder()
    back_kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.attach(back_kb)
    return kb.as_markup(), page, total_pages

async def _fetch_visible_forms(mode: str, user: dict) -> tuple[list[dict], str] | None:
    role = user.get("role")
    if mode == "my":
        raw_forms = await db.get_forms(author_id=user["user_id"])
        title = "📂 <b>Ваши анкеты</b>"
    elif mode == "pending":
        if role not in ("dev", "owner", "editor"):
            return None
        raw_forms = await db.get_forms(status="pending")
        title = "⏳ <b>Анкеты на проверке</b>"
        await db.clear_notification(user["user_id"])
    else:
        if role == "admin":
            return None
        raw_forms = await db.get_forms(status="approved")
        title = "📚 <b>Одобренные анкеты в базе</b>"

    forms = [f for f in raw_forms if can_see_form(f, user)]
    return forms, title
async def send_form_card(message_or_cb, form: dict, user: dict):
    p_tags = await db.get_protected_tags()
    p_count = await pun.count_punishments(form["target_tg_id"])
    caption = format_form_caption(form, form["id"])
    if "#vanish" in form.get("tags", "").lower():
        caption += "\n\n👻 <i>Скрытая анкета (#vanish) — видна только Владельцу и Разработчику</i>"
    elif user.get("role") == "editor" and is_form_protected(form, p_tags):
        caption += "\n\n🔒 <i>Редактирование ограничено Владельцем/Разработчиком</i>"

    kb = form_actions_kb(form, user, p_tags, p_count)
    target = (
        message_or_cb.message
        if isinstance(message_or_cb, CallbackQuery)
        else message_or_cb
    )

    if isinstance(message_or_cb, CallbackQuery):
        try:
            await target.delete()
        except Exception:
            pass

    if form["media_type"] == "photo":
        await target.answer_photo(
            photo=form["media_file_id"],
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )
    else:
        await target.answer_video(
            video=form["media_file_id"],
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )

@router.callback_query(F.data.startswith("view_punish:"))
async def cb_view_punishments(callback: CallbackQuery):
    form_id = int(callback.data.split(":")[1])
    form = await db.get_form(form_id)
    user = await db.get_user(callback.from_user.id)

    if not user or user.get("role") not in ("dev", "owner"):
        await callback.answer(
            "🚫 Просмотр наказаний доступен только Владельцу и Разработчику.",
            show_alert=True,
        )
        return

    if not form or not can_see_form(form, user):
        await callback.answer("Анкета не найдена.", show_alert=True)
        return

    items = await pun.get_punishments(form["target_tg_id"], limit=25)
    if not items:
        text = (
            f"⚖️ <b>История наказаний — Анкета #{form_id} ({form['name']})</b>\n\n"
            "✅ <i>Нарушений в группах пока не зафиксировано.</i>"
        )
    else:
        lines = [
            f"⚖️ <b>История наказаний — Анкета #{form_id} ({form['name']})</b>\n"
        ]
        for p in items:
            dt = p["created_at"].strftime("%d.%m.%Y %H:%M")
            chat_name = p.get("chat_title") or "Неизвестный чат"
            lines.append(
                f"• <code>[{dt}]</code> 📍 <b>{chat_name}</b> | <b>{p['punish_type']}</b>\n"
                f"   └ <i>{p['details']}</i>"
            )
        text = "\n".join(lines)

    kb = InlineKeyboardBuilder()
    if items:
        kb.button(
            text="🧹 Очистить историю наказаний",
            callback_data=f"clear_punish:{form_id}",
        )
    kb.button(text="🔙 Назад к анкете", callback_data=f"view_form:{form_id}")
    kb.adjust(1)

    await callback.message.delete()
    await callback.message.answer(
        text[:4000], reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("clear_punish:"))
async def cb_clear_punishments(callback: CallbackQuery):
    form_id = int(callback.data.split(":")[1])
    user = await db.get_user(callback.from_user.id)
    if not user or user["role"] not in ("dev", "owner"):
        await callback.answer("Доступно только Владельцу и Разработчику.", show_alert=True)
        return
    form = await db.get_form(form_id)
    if form:
        await pun.clear_punishments(form["target_tg_id"])
        await db.add_log(
            callback.from_user.id,
            "CLEAR_PUNISH",
            f"Очистил историю наказаний в анкете #{form_id}",
            form_id=form_id,
        )
        await callback.answer("История наказаний очищена!")
        await send_form_card(callback, form, user)
@router.callback_query(F.data.startswith("list_forms:"))
async def cb_list_forms(callback: CallbackQuery):
    mode = callback.data.split(":")[1]
    user = await db.get_user(callback.from_user.id)
    res = await _fetch_visible_forms(mode, user)
    if res is None:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    forms, title = res
    if not forms:
        await callback.message.edit_text(
            f"{title}:\n\n<i>Список пока пуст.</i>",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await callback.answer()
        return

    markup, page, total_pages = build_forms_page_kb(forms, mode, page=1)
    await callback.message.edit_text(
        f"{title} (всего: <b>{len(forms)}</b>)\n"
        f"Страница <b>{page}</b> из <b>{total_pages}</b> — выберите анкету:",
        reply_markup=markup,
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data.startswith("forms_page:"))
async def cb_forms_page(callback: CallbackQuery):
    _, mode, page_str = callback.data.split(":")
    page = int(page_str)
    user = await db.get_user(callback.from_user.id)
    res = await _fetch_visible_forms(mode, user)
    if res is None:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    forms, title = res
    if not forms:
        await callback.message.edit_text(
            f"{title}:\n\n<i>Список пуст.</i>",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await callback.answer()
        return

    markup, cur_p, total_pages = build_forms_page_kb(forms, mode, page=page)
    await callback.message.edit_text(
        f"{title} (всего: <b>{len(forms)}</b>)\n"
        f"Страница <b>{cur_p}</b> из <b>{total_pages}</b> — выберите анкету:",
        reply_markup=markup,
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data.startswith("forms_pick:"))
async def cb_forms_pick_page(callback: CallbackQuery):
    _, mode, cur_page_str = callback.data.split(":")
    cur_page = int(cur_page_str)
    user = await db.get_user(callback.from_user.id)
    res = await _fetch_visible_forms(mode, user)
    if res is None:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    forms, title = res
    total_pages = max(1, math.ceil(len(forms) / PAGE_SIZE))

    kb = InlineKeyboardBuilder()
    for p in range(1, total_pages + 1):
        label = f"· {p} ·" if p == cur_page else str(p)
        kb.button(text=label, callback_data=f"forms_page:{mode}:{p}")
    kb.adjust(5)

    back = InlineKeyboardBuilder()
    back.button(text="🔙 Назад к списку", callback_data=f"forms_page:{mode}:{cur_page}")
    kb.attach(back)

    await callback.message.edit_text(
        f"{title}\n🔢 <b>Выберите номер страницы (1 – {total_pages}):</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data.startswith("view_form:"))
async def cb_view_form(callback: CallbackQuery):
    form_id = int(callback.data.split(":")[1])
    form = await db.get_form(form_id)
    user = await db.get_user(callback.from_user.id)

    if not form or not can_see_form(form, user):
        await callback.answer("Анкета не найдена или удалена.", show_alert=True)
        return

    await send_form_card(callback, form, user)
    await callback.answer()

@router.callback_query(F.data == "search_form")
async def cb_search_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(SearchFormSG.query)
    await callback.message.edit_text(
        "🔍 <b>Поиск анкеты</b>\n\n"
        "Введите <b>номер анкеты</b> (<code>15</code> или <code>#15</code>), "
        "<b>имя</b> (например: <code>Анна</code>) или <b>тег</b> (<code>#москва</code>):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(SearchFormSG.query, F.text)
async def msg_search_process(message: Message, state: FSMContext):
    raw = message.text.strip()
    q_num = raw.lstrip("#")
    user = await db.get_user(message.from_user.id)
    await state.clear()

    if q_num.isdigit():
        form = await db.get_form(int(q_num))
        if form and can_see_form(form, user):
            await send_form_card(message, form, user)
            return

    raw_forms = await db.search_forms_by_text(raw)
    forms = [f for f in raw_forms if can_see_form(f, user)]
    if not forms:
        await message.answer(
            "😔 По вашему запросу ничего не найдено.",
            reply_markup=back_to_menu_kb(),
        )
        return

    kb = InlineKeyboardBuilder()
    for f in forms[:25]:
        vanish_mark = " 👻" if "#vanish" in f.get("tags", "").lower() else ""
        kb.button(
            text=f"✅{vanish_mark} Анкета #{f['id']} — {f['name']}",
            callback_data=f"view_form:{f['id']}",
        )
    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.adjust(1)
    await message.answer(
        f"🔍 Найдено анкет: <b>{len(forms)}</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )

@router.callback_query(F.data.startswith("report_form:"))
async def cb_report_start(callback: CallbackQuery, state: FSMContext):
    form_id = int(callback.data.split(":")[1])
    await state.set_state(ReportFormSG.description)
    await state.update_data(report_form_id=form_id)
    await callback.message.delete()
    await callback.message.answer(
        f"⚠️ <b>Сообщение об ошибке в Анкете #{form_id}</b>\n\n"
        "Опишите подробно, что с этой анкетой не так:",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(ReportFormSG.description, F.text)
async def msg_report_send(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    form_id = data["report_form_id"]
    desc = message.text.strip()
    await state.clear()

    await db.add_log(
        user_id=message.from_user.id,
        action_type="REPORT",
        details=f"Жалоба админа на анкету #{form_id}: {desc}",
        form_id=form_id,
    )

    staff = await db.get_staff_by_roles(["dev", "owner", "editor"])
    kb = InlineKeyboardBuilder()
    kb.button(text=f"🔎 Открыть Анкету #{form_id}", callback_data=f"view_form:{form_id}")

    alert_text = (
        f"⚠️ <b>Сигнал от Админа по Анкете #{form_id}</b>\n"
        f"👤 Отправил: <b>{message.from_user.full_name}</b> (<code>{message.from_user.id}</code>)\n\n"
        f"📝 <b>Описание проблемы:</b>\n{desc}"
    )
    for member in staff:
        try:
            await bot.send_message(
                chat_id=member["user_id"],
                text=alert_text,
                reply_markup=kb.as_markup(),
                parse_mode="HTML",
            )
        except Exception:
            pass

    await message.answer(
        "✅ Ваше сообщение с описанием ошибки передано Владельцу и Редактору!",
        reply_markup=back_to_menu_kb(),
    )
