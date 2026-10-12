# OpenRouter Telegram Bot

Телеграм-бот-чат с LLM через [OpenRouter](https://openrouter.ai) на **aiogram 3**.
Бот отвечает только владельцу (проверка по `OWNER_ID`), помнит контекст диалога (SQLite) и умеет разбивать длинные ответы на части.

## Возможности

- Любое текстовое сообщение пересылается модели, ответ возвращается в чат
- **Рендеринг ответов:** Markdown + LaTeX → HTML (MathJax) → PNG → нарезка на плитки 416×496 → альбом
- Поддержка формул (LaTeX), блоков кода, списков и базового форматирования
- Контекст: последние `MAX_HISTORY` сообщений диалога хранятся в SQLite
- `/clear` — очистка истории диалога
- `/model` — текущая модель, `/model <model_id>` — сменить модель (сохраняется в SQLite), `/models <подстрока>` — найти model_id
- `/prompt` — показать/сменить базовые инструкции (системный промпт) прямо в чате; `/prompt reset` — вернуть настройку из запуска
- Системный промпт при запуске настраивается через `SYSTEM_PROMPT`/`SYSTEM_PROMPT_FILE` (см. таблицу ниже)
- Кнопка «Текст» для просмотра полного ответа в текстовом виде
- Сообщения других пользователей молча игнорируются

## Быстрый старт

1. Скопируйте шаблон и заполните значения:

   ```bash
   cp .env.example .env
   ```

   - `TG_TOKEN` — токен от [@BotFather](https://t.me/BotFather)
   - `OPENROUTER_API_KEY` — ключ с https://openrouter.ai/keys
   - `OWNER_ID` — ваш Telegram ID (узнать: [@userinfobot](https://t.me/userinfobot))

2. Запуск локально:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium  # Установка Chromium для рендеринга Markdown
   python -m bot.main
   ```

3. Запуск в Docker (с volume для SQLite в `./data`):

   ```bash
   docker compose up -d --build
   ```

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| `TG_TOKEN` | — | Токен бота (обязательно) |
| `OPENROUTER_API_KEY` | — | Ключ OpenRouter (обязательно) |
| `MODEL` | `openai/gpt-4o-mini` | Модель OpenRouter |
| `OWNER_ID` | — | Telegram ID владельца (обязательно) |
| `MAX_HISTORY` | `20` | Сколько последних сообщений отправлять модели |
| `DB_PATH` | `data/history.db` | Путь к файлу SQLite |
| `SYSTEM_PROMPT` | встроенный | Текст системного промпта |
| `SYSTEM_PROMPT_FILE` | — | Путь к файлу с промптом; имеет приоритет над `SYSTEM_PROMPT` |

## Зависимости

- `aiogram>=3.13` — Telegram Bot API фреймворк
- `playwright>=1.40` — Headless Chromium для рендеринга HTML/PNG
- `Pillow>=10.0` — Обработка изображений (нарезка на плитки)
- `httpx>=0.27` — HTTP клиент для запросов к OpenRouter
- `pydantic-settings>=2.3` — Чтение настроек из .env
- `aiosqlite>=0.20` — Асинхронный SQLite для хранения истории

## Структура проекта

```
bot/
├── config.py               # Settings на pydantic-settings (.env)
├── main.py                 # Сборка Bot + Dispatcher + запуск polling
├── handlers/
│   └── chat.py             # Хэндлеры: /start, /clear, текстовые сообщения
├── services/
│   ├── history.py          # HistoryStore: история диалогов в SQLite (aiosqlite)
│   ├── openrouter.py       # OpenRouterClient: запросы к OpenRouter (httpx)
│   ├── renderer.py         # MarkdownRenderer: MD+LaTeX → HTML → PNG → плитки 416×496
│   └── text_display.py     # send_text_with_button: кнопка «Текст» для просмотра полного ответа
└── middlewares/
    └── owner.py            # OwnerOnlyMiddleware: фильтр по OWNER_ID
```
