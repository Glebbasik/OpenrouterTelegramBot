# OpenRouter Telegram Bot

Телеграм-бот-чат с LLM через [OpenRouter](https://openrouter.ai) на **aiogram 3**.
Бот отвечает всем пользователям, помнит контекст диалога (SQLite) и умеет разбивать длинные ответы на части. Все админ-команды доступны только владельцу (проверка по `OWNER_ID`).

## Возможности

- Любое текстовое сообщение пересылается модели, ответ возвращается в чат
- **Фото → текст → ответ:** бот распознаёт текст на присланной фотографии (vision-модель `VISION_MODEL`), сохраняет его в историю и отвечает по нему; подпись к фото учитывается как слова пользователя
- **Рендеринг ответов:** Markdown + LaTeX → HTML (KaTeX) → PNG → нарезка на плитки 416×496 → альбом
- Поддержка формул (LaTeX), блоков кода, списков и базового форматирования
- Контекст: последние `MAX_HISTORY` сообщений диалога хранятся в SQLite
- **Модели по умолчанию:** владелец — модель владельца (`MODEL` или сменённая через `/model`), остальные пользователи — `FREE_MODEL` (`openrouter/free`), чтобы не расходовать платный лимит
- Кнопка «Текст» для просмотра полного ответа в текстовом виде

### Команды для всех

- `/start` — справка
- `/clear` — очистка истории диалога

### Команды только для владельца

- `/model` — текущая модель, `/model <model_id>` — сменить модель для всех (сохраняется в SQLite), `/models <подстрока>` — найти model_id
- `/models <подстрока>` — список моделей OpenRouter с фильтром
- `/prompt` — показать/сменить базовые инструкции (системный промпт) прямо в чате; `/prompt reset` — вернуть настройку из запуска
- `/set_users_model <user_id> <model_id>` — назначить модель конкретному пользователю; `reset` — вернуть дефолт
- `/set_model_all <model_id>` — назначить модель всем пользователям сразу; `/set_model_all reset` — сбросить всем
- `/users` — список всех, кто пользовался ботом (число сообщений, последняя активность)
- Системный промпт при запуске настраивается через `SYSTEM_PROMPT`/`SYSTEM_PROMPT_FILE` (см. таблицу ниже)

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
| `MODEL` | `openai/gpt-4o-mini` | Модель владельца |
| `FREE_MODEL` | `openrouter/free` | Дефолтная модель для всех пользователей, кроме владельца |
| `VISION_MODEL` | `google/gemma-4-31b-it:free` | Модель для распознавания текста на фото |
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
- `markdown>=3.5` — Markdown → HTML перед рендерингом
- `numpy>=1.26` — Поиск пустых строк при нарезке на плитки

## Структура проекта

```
bot/
├── config.py               # Settings на pydantic-settings (.env)
├── main.py                 # Сборка Bot + Dispatcher + запуск polling
├── handlers/
│   └── chat.py             # Хэндлеры: /start, /clear, все админ-команды, текстовые сообщения
├── services/
│   ├── history.py          # HistoryStore: история диалогов и настройки в SQLite (aiosqlite)
│   ├── openrouter.py       # OpenRouterClient: запросы к OpenRouter (httpx)
│   └── renderer.py         # MarkdownRenderer: MD+LaTeX → HTML (KaTeX) → PNG → плитки 416×496
```
