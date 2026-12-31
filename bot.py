import asyncio
import logging
from aiogram import Bot, Dispatcher
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import BOT_TOKEN, DEV_IDS
from database import db
from utils.backup import setup_logging, generate_backup_file
from utils.antiflood import AntiFloodMiddleware
from handlers import start, forms_create, forms_view, moderation, admin_panel

async def scheduled_daily_backup(bot: Bot):
    """Автоматически отправляет бэкап базы Разработчикам и Владельцам раз в сутки."""
    try:
        backup_doc = await generate_backup_file()
        staff = await db.get_staff_by_roles(["dev", "owner"])
        recipients = {s["user_id"] for s in staff} | set(DEV_IDS)
        for uid in recipients:
            try:
                await bot.send_document(
                    chat_id=uid,
                    document=backup_doc,
                    caption="⏰ <b>Ежедневный автоматический бэкап базы анкет</b>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        logging.info("Ежедневный бэкап успешно отправлен.")
    except Exception as e:
        logging.error(f"Ошибка при создании авто-бэкапа: {e}")

async def main():
    setup_logging()
    if not BOT_TOKEN:
        raise ValueError("Не задан BOT_TOKEN в переменных окружения!")

    await db.connect()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    # Подключаем антифлуд-защиту (не чаще 1 действия в 0.7 сек на человека)
    antiflood = AntiFloodMiddleware(rate_limit=0.7)
    dp.message.middleware(antiflood)
    dp.callback_query.middleware(antiflood)

    # Подключаем все модули-обработчики
    dp.include_router(start.router)
    dp.include_router(forms_create.router)
    dp.include_router(forms_view.router)
    dp.include_router(moderation.router)
    dp.include_router(admin_panel.router)

    # Запускаем планировщик авто-бэкапов каждые 24 часа
    scheduler = AsyncIOScheduler()
    scheduler.add_job(scheduled_daily_backup, "interval", hours=24, args=[bot])
    scheduler.start()

    logging.info("Бот запущен и готов к работе!")
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        await db.close()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())

