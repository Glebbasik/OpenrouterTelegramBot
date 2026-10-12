import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher

from bot.config import Settings
from bot.handlers import chat
from bot.middlewares.owner import OwnerOnlyMiddleware
from bot.services.history import HistoryStore
from bot.services.openrouter import SYSTEM_PROMPT, OpenRouterClient
from bot.services.renderer import MarkdownRenderer


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )

    settings = Settings()
    logging.info("Запуск бота (модель: %s, владелец: %s)", settings.model, settings.owner_id)

    # Системный промпт: файл имеет приоритет, затем SYSTEM_PROMPT, иначе встроенный
    system_prompt = settings.system_prompt
    if settings.system_prompt_file:
        try:
            system_prompt = Path(settings.system_prompt_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            logging.warning(
                "Не удалось прочитать SYSTEM_PROMPT_FILE (%s): %s", settings.system_prompt_file, exc
            )
    if not system_prompt:
        system_prompt = SYSTEM_PROMPT
    logging.info("Системный промпт: %d символов", len(system_prompt))

    history = HistoryStore(settings.db_path)
    await history.connect()

    openrouter = OpenRouterClient(
        api_key=settings.openrouter_api_key.get_secret_value(),
        model=settings.model,
    )

    bot = Bot(token=settings.tg_token.get_secret_value())
    dp = Dispatcher()

    dp.message.middleware(OwnerOnlyMiddleware(settings.owner_id))
    dp.callback_query.middleware(OwnerOnlyMiddleware(settings.owner_id))
    dp.include_router(chat.router)

    renderer = MarkdownRenderer()
    await renderer.start()  # Запускаем браузер заранее

    dp["history"] = history
    dp["openrouter"] = openrouter
    dp["renderer"] = renderer
    dp["max_history"] = settings.max_history
    dp["system_prompt"] = system_prompt
    dp["default_model"] = settings.model

    try:
        await dp.start_polling(bot)
    finally:
        await renderer.stop()
        await openrouter.close()
        await history.close()


if __name__ == "__main__":
    asyncio.run(main())
