import asyncio

import pytest

from src.tools import registry


def run(coro):
    return asyncio.run(coro)


def test_unknown_tool():
    result = run(
        registry.execute_tool("unknown_tool", "{}", {})
    )
    assert result == {"error": "unknown_tool"}


def test_invalid_json():
    result = run(
        registry.execute_tool("get_account", "{invalid", {})
    )
    assert result == {"error": "invalid_json_arguments"}


@pytest.mark.parametrize("arguments", ["[]", '"text"', "null"])
def test_arguments_must_be_object(arguments):
    result = run(
        registry.execute_tool("get_account", arguments, {})
    )
    assert result == {"error": "arguments_must_be_object"}


def test_unexpected_arguments():
    result = run(
        registry.execute_tool(
            "get_service_status",
            '{"service_id": "upload", "user_id": "boris"}',
            {},
        )
    )
    assert result == {"error": "unexpected_arguments"}


def test_missing_required_arguments():
    result = run(
        registry.execute_tool("get_ticket", "{}", {})
    )
    assert result == {"error": "missing_required_arguments"}


def test_invalid_argument_type():
    result = run(
        registry.execute_tool(
            "get_service_status",
            '{"service_id": 123}',
            {},
        )
    )
    assert result == {"error": "invalid_argument_type"}


def test_handler_receives_user_and_arguments(monkeypatch):
    user = {
        "user_id": "alice",
        "tenant_id": "aurora",
        "role": "user",
    }

    async def fake_handler(*, user, service_id):
        return {
            "user_id": user["user_id"],
            "service_id": service_id,
        }

    monkeypatch.setitem(
        registry.TOOL_HANDLERS,
        "get_service_status",
        fake_handler,
    )

    result = run(
        registry.execute_tool(
            "get_service_status",
            '{"service_id": "upload"}',
            user,
        )
    )

    assert result == {
        "user_id": "alice",
        "service_id": "upload",
    }


def test_handler_exception_is_hidden(monkeypatch):
    async def failing_handler(*, user):
        raise RuntimeError("internal secret")

    monkeypatch.setitem(
        registry.TOOL_HANDLERS,
        "get_account",
        failing_handler,
    )

    result = run(
        registry.execute_tool("get_account", "{}", {})
    )

    assert result == {"error": "tool_execution_failed"}
