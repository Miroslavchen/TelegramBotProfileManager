from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from database import db
from config import ROLE_NAMES
from keyboards import main_menu_kb, back_to_menu_kb
from handlers.forms_create import format_form_caption

router = Router()

async def _get_guest_own_form(tg_id: int) -> dict | None:
    """Возвращает одобренную анкету пользователя по его TG ID (если она не скрыта #vanish)."""
    form = await db.get_form_by_tg_id(str(tg_id))
    if not form or form.get("status") != "approved":
        return None
    if "#vanish" in form.get("tags", "").lower():
        return None
    return form

async def render_main_menu(
    target: Message | CallbackQuery, user: dict, edit: bool = False
):
    role = user.get("role", "guest")
    role_title = ROLE_NAMES.get(role, "Гость")
    pending = await db.get_forms(status="pending")
    if role == "editor":
        pending = [f for f in pending if "#vanish" not in f.get("tags", "").lower()]
    pending_count = len(pending)

    guest_form = await _get_guest_own_form(user["user_id"]) if role == "guest" else None

    if role == "guest":
        if guest_form:
            text = (
                f"👋 Привет, <b>{user.get('full_name') or 'Участник'}</b>!\n"
                f"Ваша анкета (<b>#{guest_form['id']}</b>) найдена в системе.\n\n"
                "Нажмите <b>«🪪 Моя анкета»</b> ниже, чтобы посмотреть её данные:"
            )
        else:
            text = (
                f"👋 Привет, <b>{user.get('full_name') or 'Пользователь'}</b>!\n"
                f"Ваш статус: <b>{role_title}</b>.\n\n"
                "У вас пока нет доступа к панели управления и анкеты в системе. "
                "Нажмите кнопку ниже, чтобы узнать свой Telegram ID:"
            )
    else:
        text = (
            f"👋 Добро пожаловать, <b>{user.get('full_name') or 'Сотрудник'}</b>!\n"
            f"🎭 Ваша роль: <b>{role_title}</b>\n"
            f"⏳ Анкет на проверке: <b>{pending_count}</b>\n\n"
            "Выберите нужное действие в меню ниже:"
        )

    kb = main_menu_kb(user, pending_count, has_own_form=bool(guest_form))
    if isinstance(target, CallbackQuery):
        if edit and not (target.message.photo or target.message.video):
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        else:
            try:
                await target.message.delete()
            except Exception:
                pass
            await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user = await db.upsert_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )
    await render_main_menu(message, user, edit=False)

@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user = await db.upsert_user(
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
    )
    await render_main_menu(callback, user, edit=True)
    await callback.answer()

@router.callback_query(F.data == "guest_my_form")
async def cb_guest_my_form(callback: CallbackQuery):
    form = await _get_guest_own_form(callback.from_user.id)
    if not form:
        await callback.answer("Ваша анкета не найдена.", show_alert=True)
        return

    caption = (
        "🪪 <b>Ваша личная анкета в системе:</b>\n\n"
        + format_form_caption(form, form["id"])
    )
    try:
        await callback.message.delete()
    except Exception:
        pass

    if form["media_type"] == "photo":
        await callback.message.answer_photo(
            photo=form["media_file_id"],
            caption=caption,
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
    else:
        await callback.message.answer_video(
            video=form["media_file_id"],
            caption=caption,
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
    await callback.answer()

@router.callback_query(F.data == "my_id")
async def cb_my_id(callback: CallbackQuery):
    uid = callback.from_user.id
    await callback.message.edit_text(
        f"🆔 Ваш Telegram ID: <code>{uid}</code>\n\n"
        "<i>Нажмите на цифры, чтобы скопировать ID.</i>",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data == "show_template")
async def cb_show_template(callback: CallbackQuery):
    user = await db.get_user(callback.from_user.id)
    role = user.get("role", "guest") if user else "guest"
    if role == "guest":
        await callback.answer("Недоступно для гостей.", show_alert=True)
        return

    tpl_key = "editor_guide" if role == "editor" else "admin_guide"
    tpl = await db.get_template(tpl_key)
    title = tpl["title"] if tpl else "Шаблон"
    content = tpl["content"] if tpl else "Инструкция не задана."

    await callback.message.edit_text(
        f"<b>{title}</b>\n\n{content}",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await callback.answer()
