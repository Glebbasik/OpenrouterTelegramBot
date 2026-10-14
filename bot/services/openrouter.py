import base64

import httpx


class OpenRouterError(Exception):
    """Ошибка при обращении к OpenRouter API."""


SYSTEM_PROMPT = (
    "Отвечай кратко: ответ показывается на маленьком экране Apple Watch. "
    "Формулы пиши только в \\( ... \\) для строчных и \\[ ... \\] для блочных. "
    "Длинные формулы разбивай на несколько коротких строк (ширина экрана ~25 символов формулы). "
    "Не используй Markdown-таблицы шире 3 колонок и окружения \\begin{document}."
)

OCR_PROMPT = (
    "Извлеки весь текст с изображения. Верни только текст, без комментариев, "
    "сохрани исходный язык и структуру (абзацы, списки). Формулы перепиши в LaTeX."
)


class OpenRouterClient:
    """Клиент OpenRouter Chat Completions на httpx.AsyncClient."""

    def __init__(
        self, api_key: str, model: str, vision_model: str = "", timeout: float = 120.0
    ) -> None:
        self._model = model
        self._vision_model = vision_model
        self._client = httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-Title": "OpenRouter Telegram Bot",
            },
            timeout=timeout,
        )

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        system_prompt: str | None = None,
    ) -> str:
        """Отправляет сообщения в модель и возвращает текст ответа."""
        try:
            response = await self._client.post(
                "/chat/completions",
                json={
                    "model": model or self._model,
                    "messages": [
                        {
                            "role": "system",
                            "content": system_prompt if system_prompt is not None else SYSTEM_PROMPT,
                        },
                        *messages,
                    ],
                },
            )
        except httpx.RequestError as exc:
            raise OpenRouterError(f"не удалось подключиться к OpenRouter: {exc}") from exc

        if response.status_code != 200:
            raise OpenRouterError(
                f"OpenRouter вернул ошибку {response.status_code}: {self._error_detail(response)}"
            )

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise OpenRouterError(f"неожиданный формат ответа: {response.text[:500]}") from exc

        if not content:
            raise OpenRouterError("модель вернула пустой ответ")
        return content

    async def extract_text(self, image_bytes: bytes, mime: str = "image/jpeg") -> str:
        """Распознаёт текст на изображении через vision-модель, возвращает текст."""
        b64 = base64.b64encode(image_bytes).decode()
        try:
            response = await self._client.post(
                "/chat/completions",
                json={
                    "model": self._vision_model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                                },
                                {"type": "text", "text": OCR_PROMPT},
                            ],
                        }
                    ],
                },
            )
        except httpx.RequestError as exc:
            raise OpenRouterError(f"не удалось подключиться к OpenRouter: {exc}") from exc

        if response.status_code != 200:
            raise OpenRouterError(
                f"OpenRouter вернул ошибку {response.status_code}: {self._error_detail(response)}"
            )

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise OpenRouterError(f"неожиданный формат ответа: {response.text[:500]}") from exc

        if not content or not content.strip():
            raise OpenRouterError("не удалось распознать текст на изображении")
        return content.strip()

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return response.text[:500]
        error = body.get("error")
        message = error.get("message") if isinstance(error, dict) else error
        return str(message or body)[:500]

    async def list_models(self) -> list[str]:
        """ID моделей, доступных на OpenRouter; при любой ошибке — пустой список."""
        try:
            response = await self._client.get("/models")
            response.raise_for_status()
            return [m["id"] for m in response.json().get("data", [])]
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError, KeyError, TypeError):
            return []

    async def close(self) -> None:
        await self._client.aclose()
