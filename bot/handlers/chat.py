import asyncio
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
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Just send me a message and I'll reply with rendered cards.\n\n"
        "/model — show or switch the model: /model <model_id>\n"
        "/models — search available models: /models <substring>\n"
        "/prompt — show or set the base instructions: /prompt <text>\n"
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
    command: CommandObject,
) -> None:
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
    command: CommandObject,
) -> None:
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
    command: CommandObject,
) -> None:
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


@router.message(F.text)
async def handle_chat(message: Message, history: HistoryStore,
                      openrouter: OpenRouterClient, renderer: MarkdownRenderer,
                      max_history: int, system_prompt: str, default_model: str) -> None:
    await message.bot.send_chat_action(message.chat.id, "upload_photo")
    await history.add(message.chat.id, "user", message.text)
    messages = await history.get_recent(message.chat.id, max_history)
    model = await history.get_setting("model") or default_model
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


@router.callback_query(F.data.startswith("txt:"))
async def show_text(cb: CallbackQuery, history: HistoryStore) -> None:
    text = await history.get_by_id(cb.message.chat.id, int(cb.data[4:]))
    await cb.answer()
    for chunk in split_chunks(text or "Текст не найден."):
        await cb.message.answer(chunk)
