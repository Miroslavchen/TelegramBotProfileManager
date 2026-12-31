import re
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database import db
from states import EditFormSG, RejectFormSG
from keyboards import edit_fields_kb, back_to_menu_kb, cancel_kb
from handlers.forms_view import send_form_card
from handlers.forms_create import notify_moderators, parse_birth_and_calc_age

router = Router()

FIELD_LABELS = {
    "media_file_id": "Фото/Видео",
    "name": "Имя",
    "age_birth": "Возраст и ДР",
    "target_tg_id": "ИД ТГ аккаунта",
    "tags": "Теги (полная замена)",
    "append_tags": "Добавление тегов",
}

def _split_tags(tags_str: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[,;\n]+", tags_str) if p.strip()]
    if len(parts) == 1 and " #" in parts[0]:
        parts = [p.strip() for p in parts[0].split() if p.strip()]
    return parts

def _build_delete_tags_kb(form_id: int, tags_list: list[str], selected: set[int]):
    kb = InlineKeyboardBuilder()
    for idx, tag in enumerate(tags_list):
        mark = "🗑" if idx in selected else "⬜"
        kb.button(
            text=f"{mark} {tag}",
            callback_data=f"tog_dtag:{form_id}:{idx}",
        )
    if selected:
        kb.button(
            text=f"✅ Подтвердить удаление ({len(selected)})",
            callback_data=f"exec_dtag:{form_id}",
        )
    kb.button(text="🔙 Назад к полям", callback_data=f"edit_form:{form_id}")
    kb.adjust(1)
    return kb.as_markup()

@router.callback_query(F.data.startswith("mod_approve:"))
async def cb_mod_approve(callback: CallbackQuery, bot: Bot):
    form_id = int(callback.data.split(":")[1])
    user = await db.get_user(callback.from_user.id)
    if not user or user["role"] not in ("dev", "owner", "editor"):
        await callback.answer("Нет прав.", show_alert=True)
        return

    form = await db.set_form_status(form_id, "approved", reject_reason=None)
    if not form:
        await callback.answer("Анкета не найдена.", show_alert=True)
        return

    await db.add_log(
        user_id=callback.from_user.id,
        action_type="APPROVE",
        details=f"Одобрил анкету #{form_id} ({form['name']})",
        form_id=form_id,
    )
    try:
        await bot.send_message(
            chat_id=form["author_id"],
            text=f"✅ Ваша <b>Анкета #{form_id}</b> ({form['name']}) одобрена и добавлена в систему!",
            parse_mode="HTML",
        )
    except Exception:
        pass

    await send_form_card(callback, form, user)
    await callback.answer("Анкета одобрена!")

@router.callback_query(F.data.startswith("mod_reject:"))
async def cb_mod_reject_start(callback: CallbackQuery, state: FSMContext):
    form_id = int(callback.data.split(":")[1])
    user = await db.get_user(callback.from_user.id)
    if not user or user["role"] not in ("dev", "owner", "editor"):
        await callback.answer("Нет прав.", show_alert=True)
        return

    await state.set_state(RejectFormSG.reason)
    await state.update_data(reject_form_id=form_id)
    await callback.message.delete()
    await callback.message.answer(
        f"❌ <b>Отклонение Анкеты #{form_id}</b>\n\n"
        "Напишите причину отказа (она будет отправлена Админу):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(RejectFormSG.reason, F.text)
async def msg_mod_reject_finish(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    form_id = data["reject_form_id"]
    reason = message.text.strip()
    await state.clear()

    form = await db.set_form_status(form_id, "rejected", reject_reason=reason)
    await db.add_log(
        user_id=message.from_user.id,
        action_type="REJECT",
        details=f"Отклонил анкету #{form_id}. Причина: {reason}",
        form_id=form_id,
    )
    if form:
        try:
            await bot.send_message(
                chat_id=form["author_id"],
                text=(
                    f"❌ Ваша <b>Анкета #{form_id}</b> ({form['name']}) отклонена.\n"
                    f"📝 <b>Причина:</b> {reason}\n\n"
                    "Откройте её в разделе «Мои анкеты», исправьте и отправьте повторно."
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    await message.answer(
        f"❌ Анкета #{form_id} отклонена, причина отправлена автору.",
        reply_markup=back_to_menu_kb(),
    )

@router.callback_query(F.data.startswith("edit_form:"))
async def cb_edit_form_menu(callback: CallbackQuery, state: FSMContext):
    form_id = int(callback.data.split(":")[1])
    user = await db.get_user(callback.from_user.id)
    form = await db.get_form(form_id)
    p_tags = await db.get_protected_tags()

    if user["role"] == "editor" and any(
        pt in form.get("tags", "").lower() for pt in p_tags
    ):
        await callback.answer(
            "🔒 Эта анкета защищена спец-тегом. Редактировать могут только Владелец и Разработчик.",
            show_alert=True,
        )
        return

    await state.clear()
    if callback.message.photo or callback.message.video:
        await callback.message.delete()
        await callback.message.answer(
            f"✏️ <b>Редактирование Анкеты #{form_id}</b>\n\nВыберите поле для изменения:",
            reply_markup=edit_fields_kb(form_id),
            parse_mode="HTML",
        )
    else:
        await callback.message.edit_text(
            f"✏️ <b>Редактирование Анкеты #{form_id}</b>\n\nВыберите поле для изменения:",
            reply_markup=edit_fields_kb(form_id),
            parse_mode="HTML",
        )
    await callback.answer()
@router.callback_query(F.data.startswith("del_tags_menu:"))
async def cb_del_tags_menu(callback: CallbackQuery, state: FSMContext):
    form_id = int(callback.data.split(":")[1])
    form = await db.get_form(form_id)
    if not form:
        await callback.answer("Анкета не найдена.", show_alert=True)
        return

    tags_list = _split_tags(form.get("tags", ""))
    if not tags_list:
        await callback.answer("В этой анкете нет тегов для удаления.", show_alert=True)
        return

    await state.update_data(dtag_form_id=form_id, dtag_list=tags_list, dtag_sel=[])
    await callback.message.edit_text(
        f"🗑 <b>Удаление тегов — Анкета #{form_id}</b>\n\n"
        "Нажимайте на теги, чтобы отметить их для удаления, затем нажмите <b>«✅ Подтвердить удаление»</b>:",
        reply_markup=_build_delete_tags_kb(form_id, tags_list, set()),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data.startswith("tog_dtag:"))
async def cb_toggle_delete_tag(callback: CallbackQuery, state: FSMContext):
    _, form_id_str, idx_str = callback.data.split(":")
    form_id, idx = int(form_id_str), int(idx_str)
    data = await state.get_data()

    if data.get("dtag_form_id") != form_id:
        form = await db.get_form(form_id)
        tags_list = _split_tags(form.get("tags", "")) if form else []
        selected = set()
    else:
        tags_list = data.get("dtag_list", [])
        selected = set(data.get("dtag_sel", []))

    if idx in selected:
        selected.remove(idx)
    else:
        selected.add(idx)

    await state.update_data(
        dtag_form_id=form_id, dtag_list=tags_list, dtag_sel=list(selected)
    )
    await callback.message.edit_reply_markup(
        reply_markup=_build_delete_tags_kb(form_id, tags_list, selected)
    )
    await callback.answer()

@router.callback_query(F.data.startswith("exec_dtag:"))
async def cb_execute_delete_tags(callback: CallbackQuery, state: FSMContext):
    form_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    tags_list = data.get("dtag_list", [])
    selected = set(data.get("dtag_sel", []))

    if not selected:
        await callback.answer("Сначала выберите хотя бы один тег!", show_alert=True)
        return

    removed = [t for i, t in enumerate(tags_list) if i in selected]
    remaining = [t for i, t in enumerate(tags_list) if i not in selected]
    new_tags_str = ", ".join(remaining) if remaining else "—"

    updated = await db.update_form_field(form_id, "tags", new_tags_str)
    user = await db.get_user(callback.from_user.id)

    await db.add_log(
        user_id=callback.from_user.id,
        action_type="EDIT",
        details=f"Анкета #{form_id} | Удалил теги: {', '.join(removed)} (остались: {new_tags_str})",
        form_id=form_id,
    )
    await state.clear()
    await callback.answer(f"Удалено тегов: {len(removed)}")
    await send_form_card(callback, updated, user)

@router.callback_query(F.data.startswith("set_field:"))
async def cb_select_field(callback: CallbackQuery, state: FSMContext):
    _, form_id_str, field = callback.data.split(":")
    form_id = int(form_id_str)
    form = await db.get_form(form_id)
    await state.set_state(EditFormSG.new_value)
    await state.update_data(edit_form_id=form_id, edit_field=field)

    label = FIELD_LABELS.get(field, field)
    if field == "media_file_id":
        hint = "Отправьте новое <b>фото</b> или <b>видео</b>:"
    elif field == "age_birth":
        hint = "Введите новую <b>дату рождения</b> в формате <code>ДД.ММ.ГГГГ</code>:"
    elif field == "append_tags":
        cur = form.get("tags", "") if form else ""
        hint = (
            f"Текущие теги: <code>{cur}</code>\n\n"
            "Введите <b>1 или несколько тегов</b>, которые нужно прибавить к существующим:"
        )
    else:
        hint = f"Введите новое значение для поля <b>«{label}»</b>:"

    await callback.message.edit_text(
        f"✏️ Анкета #{form_id} | Поле: <b>{label}</b>\n\n{hint}",
        reply_markup=cancel_kb(f"view_form:{form_id}"),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(EditFormSG.new_value)
async def msg_save_edited_field(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    form_id = data["edit_form_id"]
    field = data["edit_field"]
    old_form = await db.get_form(form_id)
    user = await db.get_user(message.from_user.id)

    if not old_form:
        await state.clear()
        await message.answer("Анкета не найдена.", reply_markup=back_to_menu_kb())
        return

    if field == "media_file_id":
        if message.photo:
            m_type, val = "photo", message.photo[-1].file_id
        elif message.video:
            m_type, val = "video", message.video.file_id
        else:
            await message.answer("⚠️ Пришлите именно фото или видео.")
            return
        updated = await db.update_form_field(form_id, field, val, m_type)
        diff = f"Изменено медиа ({old_form['media_type']} -> {m_type})"
    else:
        if not message.text:
            await message.answer("⚠️ Ожидается текстовое значение.")
            return
        if field == "age_birth":
            val = parse_birth_and_calc_age(message.text)
            if not val:
                await message.answer(
                    "⚠️ Неверный формат! Введите дату рождения в виде <code>ДД.ММ.ГГГГ</code>:",
                    parse_mode="HTML",
                )
                return
            db_field = "age_birth"
        elif field == "target_tg_id":
            val = message.text.strip()
            if not val.isdigit():
                await message.answer("⚠️ ID Telegram должен состоять только из цифр.")
                return
            dup = await db.get_form_by_tg_id(val)
            if dup and dup["id"] != form_id:
                is_vanish = "#vanish" in dup.get("tags", "").lower()
                if is_vanish and user.get("role") not in ("dev", "owner"):
                    await message.answer(
                        "❌ <b>Ошибка!</b> Этот Telegram ID недоступен для установки.",
                        reply_markup=cancel_kb(f"view_form:{form_id}"),
                        parse_mode="HTML",
                    )
                else:
                    await message.answer(
                        f"❌ <b>Ошибка!</b> Пользователь с таким Telegram ID уже существует "
                        f"(<b>Анкета #{dup['id']}</b> — {dup['name']}). Изменить на этот ID нельзя!",
                        reply_markup=cancel_kb(f"view_form:{form_id}"),
                        parse_mode="HTML",
                    )
                return
            db_field = "target_tg_id"
        elif field == "append_tags":
            old_tags = old_form.get("tags", "").strip()
            added = message.text.strip()
            val = f"{old_tags}, {added}" if old_tags and old_tags != "—" else added
            db_field = "tags"
        else:
            val = message.text.strip()
            db_field = field

        old_val = old_form.get(db_field, "")
        updated = await db.update_form_field(form_id, db_field, val)
        label = FIELD_LABELS.get(field, field)
        diff = f"Поле «{label}»: «{old_val}» -> «{val}»"

    await db.add_log(
        user_id=message.from_user.id,
        action_type="EDIT",
        details=f"Анкета #{form_id} | {diff}",
        form_id=form_id,
    )

    if user["role"] == "admin" and old_form["status"] == "rejected":
        updated = await db.set_form_status(form_id, "pending", reject_reason=None)
        await notify_moderators(bot)
        await message.answer(
            f"🔄 Анкета #{form_id} обновлена и повторно отправлена на проверку!"
        )

    await state.clear()
    await send_form_card(message, updated, user)

@router.callback_query(F.data.startswith("del_form:"))
async def cb_delete_form(callback: CallbackQuery):
    form_id = int(callback.data.split(":")[1])
    user = await db.get_user(callback.from_user.id)
    role = user.get("role")
    can_del = role in ("dev", "owner") or (
        role == "editor" and user.get("editor_can_delete")
    )
    if not can_del:
        await callback.answer("У вас нет прав на удаление анкет.", show_alert=True)
        return

    ok = await db.delete_form(form_id)
    if ok:
        await db.add_log(
            user_id=callback.from_user.id,
            action_type="DELETE",
            details=f"Удалил анкету #{form_id}",
            form_id=form_id,
        )
        await callback.message.delete()
        await callback.message.answer(
            f"🗑 <b>Анкета #{form_id}</b> безвозвратно удалена.",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
    else:
        await callback.answer("Не удалось удалить анкету.", show_alert=True)
    await callback.answer()

@router.callback_query(F.data == "my_logs")
async def cb_my_logs(callback: CallbackQuery):
    logs = await db.get_logs(user_id=callback.from_user.id, limit=25)
    if not logs:
        text = "📜 <b>Ваша история действий</b>\n\n<i>Вы ещё не совершали действий с анкетами.</i>"
    else:
        lines = ["📜 <b>Ваши последние 25 действий:</b>\n"]
        for item in logs:
            dt = item["created_at"].strftime("%d.%m %H:%M")
            lines.append(f"• <code>[{dt}]</code> {item['details']}")
        text = "\n".join(lines)

    await callback.message.edit_text(
        text[:4000], reply_markup=back_to_menu_kb(), parse_mode="HTML"
    )
    await callback.answer()
