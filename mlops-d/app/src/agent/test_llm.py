
import asyncio

from src.agent.llm import generate_answer


async def main():
    answer, usage = await generate_answer([
        {
            "role": "user",
            "content": "Привет! Ты помощник Building Assistant?"
        }
    ])

    print("Ответ:", answer)
    print("Использование:", usage)


if __name__ == "__main__":
    asyncio.run(main())
