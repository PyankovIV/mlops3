
import httpx

from ..config import settings


SYSTEM_PROMPT = """
Ты — Building Assistant, интеллектуальный помощник по эксплуатации зданий
и поддержке пользователей.

Отвечай на русском языке.
Если у тебя недостаточно информации, прямо сообщи об этом.
Не выдумывай сведения о состоянии сервисов, аккаунтах и обращениях.
"""


async def generate_answer(messages: list[dict]) -> tuple[str, dict]:
    if not settings.deepseek_api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not configured")

    request_messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *messages,
    ]

    async with httpx.AsyncClient(
        timeout=settings.deepseek_timeout
    ) as client:
        response = await client.post(
            f"{settings.deepseek_base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.deepseek_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.deepseek_model,
                "messages": request_messages,
                "stream": False,
                "thinking": {"type": "disabled"},
                "max_tokens": 1024,
                "temperature": 0.2,
            },
        )

        response.raise_for_status()
        data = response.json()

    answer = data["choices"][0]["message"]["content"]

    if not answer or not answer.strip():
        raise RuntimeError("DeepSeek returned an empty answer")

    usage = data.get("usage", {})

    return answer.strip(), {
        "model": data.get("model"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "provider_request_id": data.get("id"),
    }
