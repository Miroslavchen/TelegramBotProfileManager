from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from database import db
from config import ROLE_NAMES
from keyboards import main_menu_kb, back_to_menu_kb

router = Router()


async def render_main_menu(user: dict) -> tuple[str, dict]:
    role = user.get("role", "guest")
    role_title = ROLE_NAMES.get(role, "👤 Гость (нет доступа)")
    pending = await db.get_forms(status="pending")
    pending_count = len(pending)

    if role == "guest":
        text = (
            f"👋 Привет, <b>{user.get('full_name', 'Пользователь')}</b>!\n\n"
            f"Ваш статус: {role_title}\n"
            f"Ваш Telegram ID: <code>{user['user_id']}</code>\n\n"
            "Передайте этот ID Владельцу или Разработчику, чтобы получить доступ."
        )
    else:
        text = (
            f"🗂 <b>Система управления анкетами</b>\n\n"
            f"👤 Пользователь: <b>{user.get('full_name')}</b>\n"
            f"🎖 Ваша роль: <b>{role_title}</b>\n"
            f"⏳ Анкет на проверке: <b>{pending_count}</b>\n\n"
            "Выберите нужное действие в меню ниже:"
        )
    return text, main_menu_kb(user, pending_count)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user = await db.upsert_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
    )
    text, kb = await render_main_menu(user)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user = await db.upsert_user(
        callback.from_user.id,
        callback.from_user.username,
        callback.from_user.full_name,
    )
    text, kb = await render_main_menu(user)
    # Если прошлое сообщение было с фото/видео, удаляем его и шлём чистое текстовое меню
    if callback.message.photo or callback.message.video:
        await callback.message.delete()
        await callback.message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "my_id")
async def cb_my_id(callback: CallbackQuery):
    await callback.answer(
        f"Ваш ID: {callback.from_user.id} (скопирован в чат)", show_alert=True
    )


@router.callback_query(F.data == "show_template")
async def cb_show_template(callback: CallbackQuery):
    user = await db.get_user(callback.from_user.id)
    key = "editor_guide" if user and user["role"] == "editor" else "admin_guide"
    tpl = await db.get_template(key)
    text = f"<b>{tpl['title']}</b>\n\n{tpl['content']}"
    await callback.message.edit_text(
        text, reply_markup=back_to_menu_kb(), parse_mode="HTML"
    )
    await callback.answer()
