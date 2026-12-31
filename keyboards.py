from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_kb(user: dict, pending_count: int = 0) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    role = user.get("role", "guest")

    if role == "guest":
        kb.button(text="🆔 Узнать мой ID", callback_data="my_id")
        return kb.as_markup()

    # Кнопка создания анкеты (для Админа, Владельца, Разраба и Редактора с правом)
    can_create = role in ("dev", "owner", "admin") or (
        role == "editor" and user.get("editor_can_create")
    )
    if can_create:
        kb.button(text="➕ Создать анкету", callback_data="create_form")

    # Просмотр анкет
    if role == "admin":
        kb.button(text="📂 Мои анкеты", callback_data="list_forms:my")
    else:
        kb.button(text="📚 Все анкеты", callback_data="list_forms:approved")
        kb.button(text="🔍 Поиск анкеты", callback_data="search_form")

    # Очередь модерации (Владелец, Редактор, Разработчик)
    if role in ("dev", "owner", "editor"):
        badge = f" ({pending_count})" if pending_count > 0 else ""
        kb.button(
            text=f"⏳ На проверке{badge}", callback_data="list_forms:pending"
        )

    # История действий для Редактора (и старших ролей)
    if role in ("dev", "owner", "editor"):
        kb.button(text="📜 Моя история правок", callback_data="my_logs")

    # Шаблон-памятка
    kb.button(text="📋 Шаблон заполнения", callback_data="show_template")

    # Панель управления (Владелец и Разработчик)
    if role in ("dev", "owner"):
        kb.button(text="⚙️ Управление и персонал", callback_data="admin_panel")

    # Инструменты Разработчика
    if role == "dev":
        kb.button(text="🛠 Панель Разработчика", callback_data="dev_panel")

    kb.adjust(1)
    return kb.as_markup()


def cancel_kb(back_cb: str = "main_menu") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data=back_cb)
    return kb.as_markup()


def confirm_create_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Подтвердить и отправить", callback_data="confirm_form_yes")
    kb.button(text="🔄 Заполнить заново", callback_data="create_form")
    kb.button(text="❌ Отмена", callback_data="main_menu")
    kb.adjust(1)
    return kb.as_markup()


def form_actions_kb(form: dict, user: dict) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    role = user.get("role")
    fid = form["id"]
    status = form["status"]

    # Модерация ожидающей анкеты
    if status == "pending" and role in ("dev", "owner", "editor"):
        kb.button(text="✅ Одобрить", callback_data=f"mod_approve:{fid}")
        kb.button(text="✏️ Изменить", callback_data=f"edit_form:{fid}")
        kb.button(text="❌ Отклонить", callback_data=f"mod_reject:{fid}")

    # Редактирование одобренной анкеты
    elif status == "approved":
        if role in ("dev", "owner", "editor"):
            kb.button(text="✏️ Редактировать", callback_data=f"edit_form:{fid}")
        elif role == "admin" and form["author_id"] == user["user_id"]:
            kb.button(text="✏️ Изменить", callback_data=f"edit_form:{fid}")
            kb.button(
                text="⚠️ Сообщить об ошибке", callback_data=f"report_form:{fid}"
            )

    # Редактирование отклонённой анкеты админом
    elif status == "rejected" and form["author_id"] == user["user_id"]:
        kb.button(
            text="✏️ Исправить и переотправить", callback_data=f"edit_form:{fid}"
        )

    # Удаление анкеты
    can_del = role in ("dev", "owner") or (
        role == "editor" and user.get("editor_can_delete")
    )
    if can_del:
        kb.button(text="🗑 Удалить анкету", callback_data=f"del_form:{fid}")

    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.adjust(2, 1)
    return kb.as_markup()


def edit_fields_kb(form_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    fields = [
        ("🖼 Фото / Видео", "media_file_id"),
        ("👤 Имя", "name"),
        ("🎂 Возраст и ДР", "age_birth"),
        ("🆔 ИД ТГ аккаунта", "target_tg_id"),
        ("🏷 Теги", "tags"),
    ]
    for label, field in fields:
        kb.button(text=label, callback_data=f"set_field:{form_id}:{field}")
    kb.button(text="🔙 Назад к анкете", callback_data=f"view_form:{form_id}")
    kb.adjust(2, 2, 1, 1)
    return kb.as_markup()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    return kb.as_markup()
