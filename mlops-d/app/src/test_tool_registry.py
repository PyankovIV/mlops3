
import asyncio
import json

from src.tools.registry import TOOLS, execute_tool


async def main():
    alice = {
        "user_id": "alice",
        "tenant_id": "aurora",
        "role": "user",
    }

    print("AVAILABLE TOOLS:")
    print([tool["function"]["name"] for tool in TOOLS])

    print("\n=== GET ACCOUNT ===")
    result = await execute_tool(
        "get_account",
        "{}",
        alice,
    )
    print(result)

    print("\n=== SERVICE STATUS ===")
    result = await execute_tool(
        "get_service_status",
        json.dumps({"service_id": "upload"}),
        alice,
    )
    print(result)

    print("\n=== UNKNOWN TOOL ===")
    result = await execute_tool(
        "delete_database",
        "{}",
        alice,
    )
    print(result)

    print("\n=== INVALID ARGUMENTS ===")
    result = await execute_tool(
        "get_account",
        '{"user_id": "boris"}',
        alice,
    )
    print(result)
    print("\n=== MISSING ARGUMENT ===")
    result = await execute_tool(
        "get_ticket",
        "{}",
        alice,
    )
    print(result)

    print("\n=== INVALID ARGUMENT TYPE ===")
    result = await execute_tool(
        "get_ticket",
        '{"ticket_id": 123}',
        alice,
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
