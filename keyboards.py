from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

def is_form_protected(form: dict, protected_tags: list[str]) -> bool:
    if not protected_tags:
        return False
    form_tags = form.get("tags", "").lower()
    return any(pt in form_tags for pt in protected_tags)

def main_menu_kb(
    user: dict, pending_count: int = 0, has_own_form: bool = False
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    role = user.get("role", "guest")

    if role == "guest":
        if has_own_form:
            kb.button(text="🪪 Моя анкета", callback_data="guest_my_form")
        kb.button(text="🆔 Узнать мой ID", callback_data="my_id")
        kb.adjust(1)
        return kb.as_markup()

    can_create = role in ("dev", "owner", "admin") or (
        role == "editor" and user.get("editor_can_create")
    )
    if can_create:
        kb.button(text="➕ Создать анкету", callback_data="create_form")

    if role == "admin":
        kb.button(text="📂 Мои анкеты", callback_data="list_forms:my")
    else:
        kb.button(text="📚 Все анкеты", callback_data="list_forms:approved")
        kb.button(text="🔍 Поиск анкеты", callback_data="search_form")

    if role in ("dev", "owner", "editor"):
        badge = f" ({pending_count})" if pending_count > 0 else ""
        kb.button(
            text=f"⏳ На проверке{badge}", callback_data="list_forms:pending"
        )

    if role in ("dev", "owner", "editor"):
        kb.button(text="📜 Моя история правок", callback_data="my_logs")

    kb.button(text="📋 Шаблон заполнения", callback_data="show_template")

    if role in ("dev", "owner"):
        kb.button(text="⚙️ Управление и персонал", callback_data="admin_panel")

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

def form_actions_kb(
    form: dict,
    user: dict,
    protected_tags: list[str] | None = None,
    punish_count: int = 0,
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    role = user.get("role")
    fid = form["id"]
    status = form["status"]
    locked_for_editor = role == "editor" and is_form_protected(
        form, protected_tags or []
    )

    if role in ("dev", "owner"):
        kb.button(
            text=f"⚖️ История наказаний ({punish_count})",
            callback_data=f"view_punish:{fid}",
        )

    if status == "pending" and role in ("dev", "owner", "editor"):
        kb.button(text="✅ Одобрить", callback_data=f"mod_approve:{fid}")
        if not locked_for_editor:
            kb.button(text="✏️ Изменить", callback_data=f"edit_form:{fid}")
        kb.button(text="❌ Отклонить", callback_data=f"mod_reject:{fid}")

    elif status == "approved":
        if role in ("dev", "owner"):
            kb.button(text="✏️ Редактировать", callback_data=f"edit_form:{fid}")
        elif role == "editor" and not locked_for_editor:
            kb.button(text="✏️ Редактировать", callback_data=f"edit_form:{fid}")
        elif role == "admin" and form["author_id"] == user["user_id"]:
            kb.button(text="✏️ Изменить", callback_data=f"edit_form:{fid}")
            kb.button(
                text="⚠️ Сообщить об ошибке", callback_data=f"report_form:{fid}"
            )

    elif status == "rejected" and form["author_id"] == user["user_id"]:
        kb.button(
            text="✏️ Исправить и переотправить", callback_data=f"edit_form:{fid}"
        )

    can_del = role in ("dev", "owner") or (
        role == "editor"
        and user.get("editor_can_delete")
        and not locked_for_editor
    )
    if can_del:
        kb.button(text="🗑 Удалить анкету", callback_data=f"del_form:{fid}")

    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    kb.adjust(1, 2, 1)
    return kb.as_markup()

def edit_fields_kb(form_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    fields = [
        ("🖼 Фото / Видео", "media_file_id"),
        ("👤 Имя", "name"),
        ("🎂 Возраст и ДР", "age_birth"),
        ("🆔 ИД ТГ аккаунта", "target_tg_id"),
        ("🏷 Переписать теги", "tags"),
        ("➕ Добавить теги", "append_tags"),
    ]
    for label, field in fields:
        kb.button(text=label, callback_data=f"set_field:{form_id}:{field}")
    kb.button(text="🗑 Удалить теги", callback_data=f"del_tags_menu:{form_id}")
    kb.button(text="🔙 Назад к анкете", callback_data=f"view_form:{form_id}")
    kb.adjust(2, 2, 2, 1, 1)
    return kb.as_markup()

def back_to_menu_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 В главное меню", callback_data="main_menu")
    return kb.as_markup()
