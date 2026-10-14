import asyncio
import io
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    BufferedInputFile, CallbackQuery, InlineKeyboardButton,
    InlineKeyboardMarkup, Message,
)

from bot.services.history import HistoryStore
from bot.services.openrouter import OpenRouterClient, OpenRouterError
from bot.services.renderer import MarkdownRenderer

router = Router()
log = logging.getLogger(__name__)
RENDER_TIMEOUT = 20


def _is_owner(message: Message, owner_id: int) -> bool:
    """Админские команды доступны только владельцу бота."""
    return message.from_user is not None and message.from_user.id == owner_id


def split_chunks(text: str, limit: int = 4096) -> list[str]:
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


def text_kb(reply_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Текст", callback_data=f"txt:{reply_id}")]
    ])


@router.message(Command("start"))
async def cmd_start(message: Message, owner_id: int) -> None:
    if _is_owner(message, owner_id):
        await message.answer(
            "Just send me a message and I'll reply with rendered cards.\n\n"
            "/model — show or switch the model: /model <model_id>\n"
            "/models — search available models: /models <substring>\n"
            "/prompt — show or set the base instructions: /prompt <text>\n"
            "/set_users_model — set a model for a user: /set_users_model <user_id> <model_id>\n"
            "/clear — clear the chat history"
        )
    else:
        await message.answer(
            "Just send me a message and I'll reply with rendered cards.\n\n"
            "/clear — clear the chat history"
        )


@router.message(Command("clear"))
async def cmd_clear(message: Message, history: HistoryStore) -> None:
    await history.clear(message.chat.id)
    await message.answer("Chat history cleared.")


@router.message(Command("model"))
async def cmd_model(
    message: Message,
    history: HistoryStore,
    openrouter: OpenRouterClient,
    default_model: str,
    owner_id: int,
    command: CommandObject,
) -> None:
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return

    arg = (command.args or "").strip()
    if not arg:
        current = await history.get_setting("model") or default_model
        await message.answer(
            f"Current model: {current}\n"
            "Switch: /model <model_id> (e.g. /model openai/gpt-4o-mini)\n"
            "Find a model_id: /models <substring>"
        )
        return

    available = await openrouter.list_models()
    if available and arg not in available:
        hints = [m for m in available if arg.lower() in m.lower()][:5]
        text = f"Model \"{arg}\" not found on OpenRouter."
        if hints:
            text += "\nDid you mean:\n" + "\n".join(f"• {m}" for m in hints)
        await message.answer(text)
        return

    await history.set_setting("model", arg)
    note = "" if available else "\n(could not verify the model list — set without checking)"
    await message.answer(f"Model switched: {arg}{note}")


@router.message(Command("models"))
async def cmd_models(
    message: Message,
    openrouter: OpenRouterClient,
    owner_id: int,
    command: CommandObject,
) -> None:
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return

    query = (command.args or "").strip().lower()
    available = await openrouter.list_models()
    if not available:
        await message.answer("Could not fetch the OpenRouter model list.")
        return
    if query:
        available = [m for m in available if query in m.lower()]
    shown = available[:15]
    text = "OpenRouter models:\n" + "\n".join(f"• {m}" for m in shown)
    if len(available) > 15:
        text += f"\n…and {len(available) - 15} more — narrow it down: /models <substring>"
    await message.answer(text)


@router.message(Command("prompt"))
async def cmd_prompt(
    message: Message,
    history: HistoryStore,
    system_prompt: str,
    owner_id: int,
    command: CommandObject,
) -> None:
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return

    arg = (command.args or "").strip()
    if not arg:
        current = await history.get_setting("system_prompt") or system_prompt
        shown = current if len(current) <= 800 else current[:800] + "…"
        await message.answer(
            "Current base instructions (sent with every message):\n\n"
            f"{shown}\n\n"
            "Change: /prompt <text>\nReset to the startup default: /prompt reset"
        )
        return

    if arg.lower() == "reset":
        await history.set_setting("system_prompt", "")
        await message.answer("Base instructions reset to the startup default.")
        return

    await history.set_setting("system_prompt", arg)
    await message.answer(f"Base instructions updated ({len(arg)} chars).")


@router.message(Command("set_users_model"))
async def cmd_set_users_model(
    message: Message,
    history: HistoryStore,
    openrouter: OpenRouterClient,
    owner_id: int,
    command: CommandObject,
) -> None:
    """Админ назначает модель OpenRouter конкретному пользователю.

    /set_users_model — список назначенных моделей
    /set_users_model <user_id> — текущая модель пользователя
    /set_users_model <user_id> <model_id> — назначить модель
    /set_users_model <user_id> reset — вернуть модель по умолчанию
    """
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return

    parts = (command.args or "").split()
    if not parts:
        models = await history.list_user_models()
        if not models:
            await message.answer(
                "No per-user models configured yet.\n"
                "Usage: /set_users_model <user_id> <model_id>"
            )
            return
        text = "Models per user:\n" + "\n".join(
            f"• {uid}: {model}" for uid, model in sorted(models.items())
        )
        await message.answer(text)
        return

    try:
        user_id = int(parts[0])
    except ValueError:
        await message.answer(
            "Usage: /set_users_model <user_id> [<model_id>]\n"
            "Without a model — shows the current model for the user."
        )
        return

    if len(parts) == 1:
        current = await history.get_user_model(user_id)
        await message.answer(
            f"Current model for user {user_id}: "
            f"{current or '(not set — uses the default model)'}"
        )
        return

    model = parts[1]
    if model.lower() in ("reset", "clear", "default"):
        await history.clear_user_model(user_id)
        await message.answer(f"Model for user {user_id} reset — they'll use the default model.")
        return

    available = await openrouter.list_models()
    if available and model not in available:
        hints = [m for m in available if model.lower() in m.lower()][:5]
        text = f"Model \"{model}\" not found on OpenRouter."
        if hints:
            text += "\nDid you mean:\n" + "\n".join(f"• {m}" for m in hints)
        await message.answer(text)
        return

    await history.set_user_model(user_id, model)
    note = "" if available else "\n(could not verify the model list — set without checking)"
    await message.answer(f"Model for user {user_id} switched to: {model}{note}")


@router.message(Command("users"))
async def cmd_users(message: Message, history: HistoryStore, owner_id: int) -> None:
    """Админ: список всех, кто пользовался ботом (chat_id, сообщений, последняя активность)."""
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return
    chats = await history.list_chats()
    if not chats:
        await message.answer("No users yet.")
        return
    text = "Users:\n" + "\n".join(
        f"• {chat_id}: {n} msgs, last {ts}" for chat_id, n, ts in chats
    )
    await message.answer(text)


@router.message(Command("set_model_all"))
async def cmd_set_model_all(
    message: Message,
    history: HistoryStore,
    openrouter: OpenRouterClient,
    owner_id: int,
    command: CommandObject,
) -> None:
    """Админ: назначить одну модель всем, кто пользовался ботом.

    /set_model_all <model_id> — назначить всем
    /set_model_all reset — сбросить всем на дефолтную
    """
    if not _is_owner(message, owner_id):
        await message.answer("This command is only available to the admin.")
        return

    model = (command.args or "").strip()
    if not model:
        await message.answer("Usage: /set_model_all <model_id>")
        return

    chats = [c for c, _, _ in await history.list_chats() if c != owner_id]
    if not chats:
        await message.answer("No users yet.")
        return

    if model.lower() in ("reset", "clear", "default"):
        for chat_id in chats:
            await history.clear_user_model(chat_id)
        await message.answer(f"Model reset for {len(chats)} users — they'll use the default.")
        return

    available = await openrouter.list_models()
    if available and model not in available:
        hints = [m for m in available if model.lower() in m.lower()][:5]
        text = f"Model \"{model}\" not found on OpenRouter."
        if hints:
            text += "\nDid you mean:\n" + "\n".join(f"• {m}" for m in hints)
        await message.answer(text)
        return

    for chat_id in chats:
        await history.set_user_model(chat_id, model)
    note = "" if available else "\n(could not verify the model list — set without checking)"
    await message.answer(f"Model switched to {model} for {len(chats)} users.{note}")


async def _answer(
    message: Message,
    user_text: str,
    history: HistoryStore,
    openrouter: OpenRouterClient,
    renderer: MarkdownRenderer,
    max_history: int,
    system_prompt: str,
    default_model: str,
    free_model: str,
    owner_id: int,
) -> None:
    await message.bot.send_chat_action(message.chat.id, "upload_photo")
    await history.add(message.chat.id, "user", user_text)
    messages = await history.get_recent(message.chat.id, max_history)
    # модель назначенная админом > модель по умолчанию: у владельца — глобальная/MODEL,
    # у остальных — free-модель (экономим платный лимит)
    user_id = message.from_user.id if message.from_user else message.chat.id
    model = await history.get_user_model(user_id)
    if not model:
        if _is_owner(message, owner_id):
            model = await history.get_setting("model") or default_model
        else:
            model = free_model
    system = await history.get_setting("system_prompt") or system_prompt
    try:
        reply = await openrouter.chat_completion(messages, model=model, system_prompt=system)
    except OpenRouterError as exc:
        await message.answer(f"Не получилось получить ответ: {exc}")
        return
    reply_id = await history.add(message.chat.id, "assistant", reply)

    try:
        tiles = await asyncio.wait_for(renderer.render(reply), RENDER_TIMEOUT)
    except Exception:
        log.exception("render failed")
        for chunk in split_chunks(reply):
            await message.answer(chunk)
        return

    # по одной картинке отдельными сообщениями — листаются строго по порядку
    n = len(tiles)
    for i, tile in enumerate(tiles):
        await message.answer_photo(
            BufferedInputFile(tile, f"{i + 1}.png"),
            caption=f"{i + 1}/{n}" if n > 1 else None,
            reply_markup=text_kb(reply_id) if i == n - 1 else None,
        )
        if i < n - 1:
            await asyncio.sleep(0.4)  # лимиты Telegram на частоту сообщений


@router.message(F.text)
async def handle_chat(message: Message, history: HistoryStore,
                      openrouter: OpenRouterClient, renderer: MarkdownRenderer,
                      max_history: int, system_prompt: str, default_model: str,
                      free_model: str, owner_id: int) -> None:
    await _answer(message, message.text, history, openrouter, renderer,
                  max_history, system_prompt, default_model, free_model, owner_id)


@router.message(F.photo)
async def handle_photo(message: Message, history: HistoryStore,
                       openrouter: OpenRouterClient, renderer: MarkdownRenderer,
                       max_history: int, system_prompt: str, default_model: str,
                       free_model: str, vision_model: str, owner_id: int) -> None:
    """Фото -> vision-модель извлекает текст -> обычный пайплайн отвечает по нему."""
    await message.bot.send_chat_action(message.chat.id, "upload_photo")
    buffer = io.BytesIO()
    await message.bot.download(message.photo[-1], destination=buffer)  # [−1] — макс. разрешение
    try:
        extracted = await openrouter.extract_text(buffer.getvalue(), "image/jpeg")
    except OpenRouterError as exc:
        await message.answer(f"Не получилось распознать текст на изображении: {exc}")
        return
    # подпись к фото — слова пользователя (например, вопрос), учитываем её перед текстом
    text = f"{message.caption}\n\n{extracted}" if message.caption else extracted
    await _answer(message, text, history, openrouter, renderer,
                  max_history, system_prompt, default_model, free_model, owner_id)


@router.callback_query(F.data.startswith("txt:"))
async def show_text(cb: CallbackQuery, history: HistoryStore) -> None:
    text = await history.get_by_id(cb.message.chat.id, int(cb.data[4:]))
    await cb.answer()
    for chunk in split_chunks(text or "Текст не найден."):
        await cb.message.answer(chunk)
