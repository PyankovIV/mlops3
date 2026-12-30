
import json
from .knowledge_tools import search_knowledge
from ..agent.memory import save_memory_fact
from ..agent.memory import save_memory_fact, delete_memory_fact

from .domain_tools import (
    get_account,
    get_service_status,
    search_tickets,
    get_ticket,
)

from .ticket_tools import propose_ticket


# Схемы инструментов, передаваемые DeepSeek API.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_account",
            "description": (
                "Получить информацию об аккаунте организации: "
                "тариф, регион и использование хранилища."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_service_status",
            "description": (
                "Получить состояние сервиса в регионе организации."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service_id": {
                        "type": "string",
                        "enum": ["upload", "auth", "search"],
                    },
                },
                "required": ["service_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tickets",
            "description": (
                "Получить список заявок, доступных текущему пользователю."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket",
            "description": (
                "Получить заявку по её идентификатору. "
                "Доступ проверяется Domain API."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_id": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 64,
                    },
                },
                "required": ["ticket_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_ticket",
            "description": (
                "Создать предложение новой заявки. "
                "Не создаёт реальную заявку: требуется отдельное "
                "подтверждение пользователя."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service_id": {
                        "type": "string",
                        "enum": ["upload", "auth", "search"],
                    },
                    "subject": {
                        "type": "string",
                        "minLength": 3,
                        "maxLength": 200,
                    },
                    "description": {
                        "type": "string",
                        "minLength": 3,
                        "maxLength": 5000,
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["P1", "P2", "P3"],
                    },
                },
                "required": [
                    "service_id",
                    "subject",
                    "description",
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": (
                "Сохранить устойчивый факт о текущем пользователе "
                "в его персональную память. Используй только для "
                "фактов, которые пользователь явно попросил запомнить, "
                "или сообщил как долгосрочное предпочтение. "
                "Не сохраняй пароли, токены и секреты."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact_text": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                    },
                },
                "required": ["fact_text"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_memory",
            "description": (
                "Удалить сохранённый факт из персональной памяти "
                "текущего пользователя. Используй только по явной "
                "просьбе пользователя удалить или забыть этот факт."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact_text": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                    },
                },
                "required": ["fact_text"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": (
                "Поиск по базе знаний Building Assistant. "
                "Используй для вопросов о тарифах, ограничениях, "
                "правилах работы, настройках и инструкциях. "
                "Возвращает только документы, доступные текущему "
                "пользователю. Учитывай версии и цитируй источники."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                        "description": "Поисковый запрос на русском языке."
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
]

async def save_memory(user: dict, fact_text: str) -> dict:
    return await save_memory_fact(
        user_id=user["user_id"],
        fact_text=fact_text,
    )
async def delete_memory(user: dict, fact_text: str) -> dict:
    return await delete_memory_fact(
        user_id=user["user_id"],
        fact_text=fact_text,
    )

# Разрешённые инструменты.
# Пользователь передаётся отдельно из серверного контекста.
TOOL_HANDLERS = {
    "get_account": get_account,
    "get_service_status": get_service_status,
    "search_tickets": search_tickets,
    "get_ticket": get_ticket,
    "propose_ticket": propose_ticket,
    "search_knowledge": search_knowledge,
    "save_memory": save_memory,
    "delete_memory": delete_memory,
}


async def execute_tool(
    name: str,
    arguments: str,
    user: dict,
) -> dict:

    handler = TOOL_HANDLERS.get(name)

    if handler is None:
        return {"error": "unknown_tool"}

    try:
        args = json.loads(arguments)
    except (json.JSONDecodeError, TypeError):
        return {"error": "invalid_json_arguments"}

    if not isinstance(args, dict):
        return {"error": "arguments_must_be_object"}

    # Проверяем аргументы по разрешённым параметрам.
    allowed_arguments = {
        "get_account": set(),
        "get_service_status": {"service_id"},
        "search_tickets": set(),
        "get_ticket": {"ticket_id"},
        "propose_ticket": {
            "service_id",
            "subject",
            "description",
            "priority",
        },
        "search_knowledge": {"query"},
        "save_memory": {"fact_text"},
        "delete_memory": {"fact_text"},
    }

    allowed = allowed_arguments[name]

    if set(args) - allowed:
        return {"error": "unexpected_arguments"}
    
    
    required_arguments = {
        "get_account": set(),
        "get_service_status": {"service_id"},
        "search_tickets": set(),
        "get_ticket": {"ticket_id"},
        "propose_ticket": {
            "service_id",
            "subject",
            "description",
        },
        "search_knowledge": {"query"},
        "save_memory": {"fact_text"},
        "delete_memory": {"fact_text"},
    }

    required = required_arguments[name]

    if not required.issubset(args):
        return {"error": "missing_required_arguments"}

    # Все аргументы инструментов должны быть строками.
    if not all(
        isinstance(value, str)
        for value in args.values()
    ):
        return {"error": "invalid_argument_type"}

    if name in {"get_account", "search_tickets"} and args:
        return {"error": "arguments_not_allowed"}

    try:
        result = await handler(user=user, **args)
        return result

    except Exception:
        # Не раскрываем модели внутренние ошибки и секреты.
        return {"error": "tool_execution_failed"}
    
    
