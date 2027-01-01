from aiogram.fsm.state import State, StatesGroup

class CreateFormSG(StatesGroup):
    choose_mode = State()
    bulk_input = State()
    media = State()
    name = State()
    age_birth = State()
    target_tg_id = State()
    tags = State()
    confirm = State()

class EditFormSG(StatesGroup):
    choose_field = State()
    new_value = State()

class RejectFormSG(StatesGroup):
    reason = State()

class ReportFormSG(StatesGroup):
    description = State()

class SearchFormSG(StatesGroup):
    query = State()

class AdminManageSG(StatesGroup):
    add_staff_id = State()
    edit_template = State()
    add_protected_tag = State()
