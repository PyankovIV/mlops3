import asyncio

from src.tools.domain_tools import (
    get_account,
    get_service_status,
    search_tickets,
    get_ticket,
)


async def main():
    alice = {
        "user_id": "alice",
        "tenant_id": "aurora",
        "role": "user",
    }

    olga = {
        "user_id": "olga",
        "tenant_id": "aurora",
        "role": "operator",
    }

    print("\n=== ACCOUNT ===")
    print(await get_account(alice))

    print("\n=== SERVICE STATUS ===")
    print(await get_service_status(alice, "upload"))

    print("\n=== ALICE TICKETS ===")
    print(await search_tickets(alice))

    print("\n=== OLGA TICKETS ===")
    print(await search_tickets(olga))

    print("\n=== GET TICKET T100 ===")
    print(await get_ticket(alice, "T100"))

    print("\n=== ACCESS CONTROL TEST ===")
    print(await get_ticket(alice, "T200"))


if __name__ == "__main__":
    asyncio.run(main())