
import asyncio

from src.tools.ticket_tools import (
    propose_ticket,
    confirm_ticket_proposal,
)


async def main():
    alice = {
        "user_id": "alice",
        "tenant_id": "aurora",
        "role": "user",
    }

    # Создаём предложение.
    proposal = await propose_ticket(
        user=alice,
        service_id="upload",
        subject="Проверка скорости загрузки",
        description=(
            "Пользователь сообщает о снижении "
            "скорости загрузки файлов."
        ),
        priority="P2",
    )

    print("\n=== PROPOSAL ===")
    print(proposal)

    proposal_id = proposal["proposal_id"]

    # Подтверждаем предложение.
    result = await confirm_ticket_proposal(
        alice,
        proposal_id,
    )

    print("\n=== CONFIRMATION ===")
    print(result)

    # Повторное подтверждение.
    duplicate = await confirm_ticket_proposal(
        alice,
        proposal_id,
    )

    print("\n=== DUPLICATE CONFIRMATION ===")
    print(duplicate)


if __name__ == "__main__":
    asyncio.run(main())
