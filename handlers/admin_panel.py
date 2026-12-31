import os
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database import db
from config import ROLE_NAMES
from states import AdminManageSG
from keyboards import back_to_menu_kb, cancel_kb
from utils.backup import generate_backup_file, LOG_FILE

router = Router()

@router.callback_query(F.data == "admin_panel")
async def cb_admin_panel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user = await db.get_user(callback.from_user.id)
    if not user or user["role"] not in ("dev", "owner"):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    kb = InlineKeyboardBuilder()
    kb.button(text="👥 Список персонала и права", callback_data="staff_list")
    kb.button(text="➕ Назначить роль по ID", callback_data="add_staff")
    kb.button(text="🛡 Защищённые теги (от Редактора)", callback_data="protected_tags")
    kb.button(text="📊 Общий журнал действий", callback_data="all_logs")
    kb.button(text="💾 Скачать бэкап базы (JSON)", callback_data="make_backup")
    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.adjust(1)

    await callback.message.edit_text(
        "⚙️ <b>Панель управления и персонала</b>\n\nВыберите раздел:",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data == "staff_list")
async def cb_staff_list(callback: CallbackQuery):
    staff = await db.get_staff_by_roles(["dev", "owner", "editor", "admin"])
    kb = InlineKeyboardBuilder()
    lines = ["👥 <b>Текущий состав персонала:</b>\n"]

    for s in staff:
        r_name = ROLE_NAMES.get(s["role"], s["role"])
        uname = f"@{s['username']}" if s.get("username") else "без ника"
        lines.append(
            f"• <b>{s.get('full_name') or 'Юзер'}</b> ({uname}) — {r_name} | <code>{s['user_id']}</code>"
        )
        if s["role"] != "dev":
            kb.button(
                text=f"⚙️ Настроить: {s.get('full_name') or s['user_id']} ({r_name})",
                callback_data=f"edit_user:{s['user_id']}",
            )

    kb.button(text="🔙 Назад", callback_data="admin_panel")
    kb.adjust(1)
    await callback.message.edit_text(
        "\n".join(lines), reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("edit_user:"))
async def cb_edit_user(callback: CallbackQuery):
    target_id = int(callback.data.split(":")[1])
    actor = await db.get_user(callback.from_user.id)
    target = await db.get_user(target_id)
    if not target:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return

    # Защита: Владелец не может менять роль себе, другому Владельцу или Разработчику
    if actor["role"] == "owner" and (
        target["role"] in ("dev", "owner") or target_id == actor["user_id"]
    ):
        await callback.answer(
            "🚫 Владелец не может изменять права себе или другим Владельцам.",
            show_alert=True,
        )
        return

    kb = InlineKeyboardBuilder()
    if target["role"] == "editor":
        c_icon = "✅" if target["editor_can_create"] else "❌"
        d_icon = "✅" if target["editor_can_delete"] else "❌"
        kb.button(
            text=f"{c_icon} Право создавать анкеты",
            callback_data=f"toggle_perm:{target_id}:editor_can_create",
        )
        kb.button(
            text=f"{d_icon} Право удалять анкеты",
            callback_data=f"toggle_perm:{target_id}:editor_can_delete",
        )

    if actor["role"] == "dev":
        kb.button(text="👑 Сделать Владельцем", callback_data=f"set_role:{target_id}:owner")
    kb.button(text="✍️ Сделать Редактором", callback_data=f"set_role:{target_id}:editor")
    kb.button(text="🛡 Сделать Админом", callback_data=f"set_role:{target_id}:admin")
    kb.button(text="🚫 Снять все права (Гость)", callback_data=f"set_role:{target_id}:guest")
    kb.button(text="🔙 К списку персонала", callback_data="staff_list")
    kb.adjust(1)

    r_name = ROLE_NAMES.get(target["role"], "Гость")
    await callback.message.edit_text(
        f"👤 <b>Управление пользователем</b>\n"
        f"Имя: <b>{target.get('full_name') or 'Неизвестно'}</b>\n"
        f"ID: <code>{target_id}</code>\n"
        f"Текущая роль: <b>{r_name}</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("toggle_perm:"))
async def cb_toggle_perm(callback: CallbackQuery):
    _, target_id_str, perm = callback.data.split(":")
    target_id = int(target_id_str)
    await db.toggle_editor_perm(target_id, perm)
    await db.add_log(
        callback.from_user.id,
        "PERM_CHANGE",
        f"Переключил право {perm} для пользователя {target_id}",
    )
    callback.data = f"edit_user:{target_id}"
    await cb_edit_user(callback)

@router.callback_query(F.data.startswith("set_role:"))
async def cb_set_role(callback: CallbackQuery):
    _, target_id_str, new_role = callback.data.split(":")
    target_id = int(target_id_str)
    actor = await db.get_user(callback.from_user.id)
    target = await db.get_user(target_id)

    if actor["role"] == "owner":
        if new_role in ("dev", "owner") or target_id == actor["user_id"]:
            await callback.answer("🚫 Недостаточно прав для этого действия.", show_alert=True)
            return
        if target and target["role"] in ("dev", "owner"):
            await callback.answer("🚫 Вы не можете снять другого Владельца.", show_alert=True)
            return

    await db.set_user_role(target_id, new_role)
    await db.add_log(
        callback.from_user.id,
        "ROLE_CHANGE",
        f"Назначил роль {new_role} пользователю {target_id}",
    )
    if new_role == "guest":
        await callback.answer("✅ Права пользователя сняты.")
        await cb_staff_list(callback)
    else:
        callback.data = f"edit_user:{target_id}"
        await cb_edit_user(callback)


@router.callback_query(F.data == "add_staff")
async def cb_add_staff_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminManageSG.add_staff_id)
    await callback.message.edit_text(
        "➕ <b>Добавление сотрудника</b>\n\n"
        "Введите числовой <b>Telegram ID</b> пользователя:",
        reply_markup=cancel_kb("admin_panel"),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(AdminManageSG.add_staff_id, F.text)
async def msg_add_staff_id(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ ID должен состоять только из цифр.")
        return
    target_id = int(message.text.strip())
    await db.set_user_role(target_id, "admin")
    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.button(text="⚙️ Настроить роль пользователя", callback_data=f"edit_user:{target_id}")
    kb.button(text="🔙 В панель управления", callback_data="admin_panel")
    kb.adjust(1)

    await message.answer(
        f"✅ Пользователь <code>{target_id}</code> добавлен с ролью <b>Админ</b>.\n"
        "Вы можете сразу изменить его роль на Редактора или Владельца:",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )

# --- ЗАЩИЩЁННЫЕ ТЕГИ (ОГРАНИЧЕНИЕ ДЛЯ РЕДАКТОРА) ---
@router.callback_query(F.data == "protected_tags")
async def cb_protected_tags(callback: CallbackQuery):
    tags = await db.get_protected_tags()
    kb = InlineKeyboardBuilder()
    for t in tags:
        kb.button(text=f"❌ Удалить {t}", callback_data=f"del_ptag:{t}")
    kb.button(text="➕ Добавить спец-тег", callback_data="add_ptag")
    kb.button(text="🔙 Назад", callback_data="admin_panel")
    kb.adjust(1)

    list_str = (
        ", ".join(f"<code>{t}</code>" for t in tags)
        if tags
        else "<i>пока не заданы</i>"
    )
    await callback.message.edit_text(
        "🛡 <b>Защищённые теги (ограничение для Редактора)</b>\n\n"
        "Анкеты с этими тегами сможет редактировать и удалять <b>только Владелец или Разработчик</b>:\n\n"
        f"Текущие теги: {list_str}",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data == "add_ptag")
async def cb_add_ptag_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminManageSG.add_protected_tag)
    await callback.message.edit_text(
        "➕ Введите новый защищённый тег (например: <code>#vip</code> или <code>#админсостав</code>):",
        reply_markup=cancel_kb("protected_tags"),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(AdminManageSG.add_protected_tag, F.text)
async def msg_add_ptag_save(message: Message, state: FSMContext):
    tags = await db.add_protected_tag(message.text)
    await state.clear()
    await message.answer(
        f"✅ Тег добавлен! Текущий список защищённых тегов: <code>{', '.join(tags)}</code>",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )

@router.callback_query(F.data.startswith("del_ptag:"))
async def cb_del_ptag(callback: CallbackQuery):
    tag = callback.data.split(":", 1)[1]
    await db.remove_protected_tag(tag)
    await cb_protected_tags(callback)

@router.callback_query(F.data == "all_logs")
async def cb_all_logs(callback: CallbackQuery):
    logs = await db.get_logs(limit=30)
    if not logs:
        text = "📊 <b>Журнал событий пуст.</b>"
    else:
        lines = ["📊 <b>Последние 30 событий в системе:</b>\n"]
        for item in logs:
            dt = item["created_at"].strftime("%d.%m %H:%M")
            lines.append(
                f"• <code>[{dt}]</code> (ID {item['user_id']}): {item['details']}"
            )
        text = "\n".join(lines)

    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 Назад", callback_data="admin_panel")
    await callback.message.edit_text(
        text[:4000], reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data == "make_backup")
async def cb_make_backup(callback: CallbackQuery):
    await callback.answer("Формирую резервную копию...")
    backup_doc = await generate_backup_file()
    await callback.message.answer_document(
        document=backup_doc,
        caption="💾 <b>Резервная копия базы данных</b>.",
        parse_mode="HTML",
    )

@router.callback_query(F.data == "dev_panel")
async def cb_dev_panel(callback: CallbackQuery):
    user = await db.get_user(callback.from_user.id)
    if not user or user["role"] != "dev":
        await callback.answer("Только для Разработчика.", show_alert=True)
        return 
    kb = InlineKeyboardBuilder()
    kb.button(
        text="📝 Изменить шаблон Админа/Владельца",
        callback_data="edit_tpl:admin_guide",
    )
    kb.button(
        text="📝 Изменить памятку Редактора",
        callback_data="edit_tpl:editor_guide",
    )
    kb.button(text="📄 Скачать системный bot.log", callback_data="download_syslog")
    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.adjust(1)

    await callback.message.edit_text(
        "🛠 <b>Инструментарий Разработчика</b>\n\n"
        "Здесь можно редактировать системные шаблоны и скачивать логи сервера:",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await callback.answer()

@router.callback_query(F.data.startswith("edit_tpl:"))
async def cb_edit_tpl_start(callback: CallbackQuery, state: FSMContext):
    tpl_key = callback.data.split(":")[1]
    tpl = await db.get_template(tpl_key)
    await state.set_state(AdminManageSG.edit_template)
    await state.update_data(tpl_key=tpl_key)

    await callback.message.edit_text(
        f"📝 <b>Редактирование: {tpl['title']}</b>\n\n"
        f"<b>Текущий текст:</b>\n{tpl['content']}\n\n"
        "Отправьте новый текст шаблона ответным сообщением:",
        reply_markup=cancel_kb("dev_panel"),
        parse_mode="HTML",
    )
    await callback.answer()

@router.message(AdminManageSG.edit_template, F.text)
async def msg_edit_tpl_save(message: Message, state: FSMContext):
    data = await state.get_data()
    tpl_key = data["tpl_key"]
    await db.update_template(tpl_key, message.text.strip())
    await state.clear()
    await message.answer(
        "✅ Текст шаблона успешно обновлён!", reply_markup=back_to_menu_kb()
    )

@router.callback_query(F.data == "download_syslog")
async def cb_download_syslog(callback: CallbackQuery):
    if os.path.exists(LOG_FILE):
        await callback.message.answer_document(
            document=FSInputFile(LOG_FILE),
            caption="📄 Системный файл логов сервера (`bot.log`).",
        )
    else:
        await callback.answer("Файл логов пока пуст.", show_alert=True)
    await callback.answer()


