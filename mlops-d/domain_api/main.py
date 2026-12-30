
import os
import json
import uuid
import hashlib
import threading

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, ConfigDict


STATE_FILE = Path(
    os.getenv("STATE_FILE", "/data/service_state.json")
)

# В учебной конфигурации токены передаются через ENV.
# В production следует использовать полноценную систему
# управления секретами и ротацию токенов.
TOKENS = json.loads(
    os.getenv(
        "DOMAIN_TOKENS_JSON",
        '{"dev-alice":"alice","dev-anton":"anton",'
        '"dev-olga":"olga","dev-boris":"boris"}'
    )
)

VALID_SERVICES = {"upload", "auth", "search"}
VALID_PRIORITIES = {"P1", "P2", "P3"}

lock = threading.RLock()


def load_state():
    if not STATE_FILE.exists():
        raise RuntimeError(
            f"State file not found: {STATE_FILE}"
        )

    with STATE_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if data.get("schema_version") != 1:
        raise RuntimeError("Unsupported schema_version")

    # Служебное хранилище идемпотентности.
    # Оно сохраняется в том же JSON, что и обращения.
    data.setdefault("_idempotency", {})

    return data


state = load_state()


def save_state():
    """
    Атомарная запись состояния:
    сначала временный файл, затем os.replace().
    """

    STATE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_file = STATE_FILE.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as f:
        json.dump(
            state,
            f,
            ensure_ascii=False,
            indent=2
        )
        f.flush()
        os.fsync(f.fileno())

    os.replace(temp_file, STATE_FILE)


app = FastAPI(
    title="Building Domain API",
    version="1.0.0"
)


def authenticate(authorization: Optional[str]):
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Authentication required"
        )

    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization scheme"
        )

    token = authorization[len("Bearer "):]

    user_id = TOKENS.get(token)

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid token"
        )

    with lock:
        identity = next(
            (
                x for x in state["identities"]
                if x["user_id"] == user_id
            ),
            None
        )

    if identity is None:
        raise HTTPException(
            status_code=403,
            detail="Identity not found"
        )

    return identity


def get_account_for_identity(identity):
    account = next(
        (
            x for x in state["accounts"]
            if x["tenant_id"] == identity["tenant_id"]
        ),
        None
    )

    if account is None:
        raise HTTPException(
            status_code=404,
            detail="Account not found"
        )

    return account


def check_ticket_access(identity, ticket):
    # Первая граница безопасности:
    # организация обращения должна совпадать.
    if ticket["tenant_id"] != identity["tenant_id"]:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found"
        )

    # Оператор видит все обращения своей организации.
    if identity["role"] == "operator":
        return

    # Обычный пользователь видит только собственные.
    if ticket["user_id"] != identity["user_id"]:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found"
        )


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "building-domain-api"
    }


@app.get("/ready")
def ready():
    with lock:
        return {
            "status": "ready",
            "schema_version": state["schema_version"]
        }


@app.get("/account")
def get_account(
    authorization: Optional[str] = Header(default=None)
):
    identity = authenticate(authorization)

    with lock:
        account = get_account_for_identity(identity)
        return account


@app.get("/service-status/{service_id}")
def get_service_status(
    service_id: str,
    authorization: Optional[str] = Header(default=None)
):
    identity = authenticate(authorization)

    if service_id not in VALID_SERVICES:
        raise HTTPException(
            status_code=400,
            detail="Unknown service_id"
        )

    with lock:
        account = get_account_for_identity(identity)

        result = next(
            (
                x for x in state["service_statuses"]
                if x["service_id"] == service_id
                and x["region"] == account["region"]
            ),
            None
        )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Service status not found"
        )

    return result


@app.get("/tickets")
def list_tickets(
    authorization: Optional[str] = Header(default=None)
):
    identity = authenticate(authorization)

    with lock:
        tickets = list(state["tickets"])

        if identity["role"] == "operator":
            return [
                x for x in tickets
                if x["tenant_id"] == identity["tenant_id"]
            ]

        return [
            x for x in tickets
            if x["user_id"] == identity["user_id"]
            and x["tenant_id"] == identity["tenant_id"]
        ]


@app.get("/tickets/{ticket_id}")
def get_ticket(
    ticket_id: str,
    authorization: Optional[str] = Header(default=None)
):
    identity = authenticate(authorization)

    with lock:
        ticket = next(
            (
                x for x in state["tickets"]
                if x["ticket_id"] == ticket_id
            ),
            None
        )

        if ticket is None:
            raise HTTPException(
                status_code=404,
                detail="Ticket not found"
            )

        check_ticket_access(identity, ticket)

        return ticket


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: str
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=5000)
    priority: str = "P3"


@app.post("/tickets", status_code=201)
def create_ticket(
    payload: TicketCreate,
    authorization: Optional[str] = Header(default=None),
    idempotency_key: str = Header(
        min_length=8,
        max_length=128
    )
):
    identity = authenticate(authorization)

    if payload.service_id not in VALID_SERVICES:
        raise HTTPException(
            status_code=400,
            detail="Unknown service_id"
        )

    if payload.priority not in VALID_PRIORITIES:
        raise HTTPException(
            status_code=400,
            detail="Invalid priority"
        )

    request_data = payload.model_dump()

    request_hash = hashlib.sha256(
        json.dumps(
            request_data,
            sort_keys=True,
            ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()

    # Ключ уникален в пределах пользователя.
    scope = f'{identity["user_id"]}:{idempotency_key}'

    with lock:

        previous = state["_idempotency"].get(scope)

        if previous is not None:

            if previous["request_hash"] != request_hash:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Idempotency key reused "
                        "with different content"
                    )
                )

            return previous["ticket"]

        account = get_account_for_identity(identity)

        ticket = {
            "ticket_id": f"T-{uuid.uuid4().hex[:12]}",
            "user_id": identity["user_id"],
            "tenant_id": identity["tenant_id"],
            "service_id": request_data["service_id"],
            "subject": request_data["subject"],
            "description": request_data["description"],
            "priority": request_data["priority"],
            "status": "open"
        }

        # Новое обращение и ключ идемпотентности
        # записываются одним атомарным обновлением файла.
        state["tickets"].append(ticket)

        state["_idempotency"][scope] = {
            "request_hash": request_hash,
            "ticket": ticket
        }

        try:
            save_state()
        except Exception:
            # Не оставляем изменение в памяти,
            # если запись на диск завершилась ошибкой.
            state["tickets"].remove(ticket)
            del state["_idempotency"][scope]
            raise

        return ticket
