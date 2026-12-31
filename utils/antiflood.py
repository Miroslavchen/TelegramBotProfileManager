import time
from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery

class AntiFloodMiddleware(BaseMiddleware):
    def __init__(self, rate_limit: float = 0.7):
        # Минимальная пауза между действиями одного пользователя (в секундах)
        self.rate_limit = rate_limit
        self.last_time: Dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if not user:
            return await handler(event, data)

        now = time.monotonic()
        user_id = user.id
        last = self.last_time.get(user_id, 0.0)

        # Если пользователь шлёт запросы быстрее, чем раз в 0.7 сек — блокируем
        if now - last < self.rate_limit:
            if isinstance(event, CallbackQuery):
                await event.answer("⏳ Не так быстро!", show_alert=False)
            return None

        self.last_time[user_id] = now

        # Очищаем старые записи из памяти, чтобы не расходовать ОЗУ при атаке с кучи аккаунтов
        if len(self.last_time) > 5000:
            cutoff = now - 60.0
            self.last_time = {
                uid: ts for uid, ts in self.last_time.items() if ts > cutoff
            }

        return await handler(event, data)
