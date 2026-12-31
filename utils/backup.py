import json
import logging
from datetime import datetime
from aiogram.types import BufferedInputFile
from database import db

LOG_FILE = "bot.log"


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def _json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


async def generate_backup_file() -> BufferedInputFile:
    data = await db.export_all_data()
    raw_json = json.dumps(
        data, ensure_ascii=False, indent=2, default=_json_serializer
    )
    now_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
    filename = f"backup_anketa_{now_str}.json"
    return BufferedInputFile(raw_json.encode("utf-8"), filename=filename)
