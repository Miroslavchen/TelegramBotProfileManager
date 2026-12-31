import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")  # Ссылка подключения из Neon.tech

# Главный разработчик (вы) — задаётся через переменную окружения, чтобы никогда не потерять доступ
DEV_IDS = [
    int(x.strip())
    for x in os.getenv("DEV_IDS", "").split(",")
    if x.strip().isdigit()
]

# Названия ролей для красивого вывода в интерфейсе
ROLE_NAMES = {
    "dev": "🛠 Разработчик",
    "owner": "👑 Владелец",
    "editor": "✍️ Редактор",
    "admin": "🛡 Админ",
}
