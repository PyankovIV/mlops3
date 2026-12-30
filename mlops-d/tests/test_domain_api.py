
import copy
import json

import pytest

from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):

    test_state = copy.deepcopy(main.state)

    test_file = tmp_path / "service_state.json"

    monkeypatch.setattr(main, "STATE_FILE", test_file)
    monkeypatch.setattr(main, "state", test_state)

    test_tokens = {
        "token-alice": "alice",
        "token-anton": "anton",
        "token-olga": "olga",
        "token-boris": "boris"
    }

    monkeypatch.setattr(main, "TOKENS", test_tokens)

    main.save_state()

    return TestClient(main.app)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200


def test_alice_gets_own_account(client):
    response = client.get(
        "/account",
        headers=auth("token-alice")
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == "aurora"


def test_boris_gets_own_account(client):
    response = client.get(
        "/account",
        headers=auth("token-boris")
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == "borealis"


def test_eu_upload_is_degraded(client):
    response = client.get(
        "/service-status/upload",
        headers=auth("token-alice")
    )

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"


def test_us_auth_is_outage(client):
    response = client.get(
        "/service-status/auth",
        headers=auth("token-boris")
    )

    assert response.status_code == 200
    assert response.json()["status"] == "outage"


def test_alice_cannot_read_boris_ticket(client):
    response = client.get(
        "/tickets/T200",
        headers=auth("token-alice")
    )

    assert response.status_code == 404


def test_boris_can_read_own_ticket(client):
    response = client.get(
        "/tickets/T200",
        headers=auth("token-boris")
    )

    assert response.status_code == 200


def test_operator_can_read_own_tenant_ticket(client):
    response = client.get(
        "/tickets/T100",
        headers=auth("token-olga")
    )

    assert response.status_code == 200


def test_operator_cannot_read_other_tenant(client):
    response = client.get(
        "/tickets/T200",
        headers=auth("token-olga")
    )

    assert response.status_code == 404


def test_create_ticket(client):

    payload = {
        "service_id": "upload",
        "subject": "Проверка API",
        "description": "Проверка создания обращения",
        "priority": "P2"
    }

    response = client.post(
        "/tickets",
        json=payload,
        headers={
            **auth("token-alice"),
            "Idempotency-Key": "test-key-0001"
        }
    )

    assert response.status_code == 201

    ticket = response.json()

    assert ticket["user_id"] == "alice"
    assert ticket["tenant_id"] == "aurora"


def test_idempotency(client):

    payload = {
        "service_id": "upload",
        "subject": "Одинаковый запрос",
        "description": "Проверка идемпотентности",
        "priority": "P2"
    }

    headers = {
        **auth("token-alice"),
        "Idempotency-Key": "test-key-0002"
    }

    first = client.post(
        "/tickets",
        json=payload,
        headers=headers
    )

    second = client.post(
        "/tickets",
        json=payload,
        headers=headers
    )

    assert first.status_code == 201
    assert second.status_code == 201

    assert (
        first.json()["ticket_id"]
        == second.json()["ticket_id"]
    )


def test_idempotency_conflict(client):

    headers = {
        **auth("token-alice"),
        "Idempotency-Key": "test-key-0003"
    }

    first = client.post(
        "/tickets",
        json={
            "service_id": "upload",
            "subject": "Первое обращение",
            "description": "Описание первое",
            "priority": "P2"
        },
        headers=headers
    )

    second = client.post(
        "/tickets",
        json={
            "service_id": "search",
            "subject": "Другое обращение",
            "description": "Описание второе",
            "priority": "P3"
        },
        headers=headers
    )

    assert first.status_code == 201
    assert second.status_code == 409


def test_unknown_service(client):

    response = client.get(
        "/service-status/unknown",
        headers=auth("token-alice")
    )

    assert response.status_code == 400


def test_invalid_token(client):

    response = client.get(
        "/account",
        headers=auth("wrong-token")
    )

    assert response.status_code == 401


def test_extra_fields_are_rejected(client):

    response = client.post(
        "/tickets",
        json={
            "service_id": "upload",
            "subject": "Проверка",
            "description": "Описание",
            "priority": "P2",
            "tenant_id": "borealis",
            "user_id": "boris"
        },
        headers={
            **auth("token-alice"),
            "Idempotency-Key": "test-key-0004"
        }
    )

    assert response.status_code == 422


def test_created_ticket_survives_reload(client):

    response = client.post(
        "/tickets",
        json={
            "service_id": "upload",
            "subject": "Постоянное хранение",
            "description": "Проверка сохранения",
            "priority": "P2"
        },
        headers={
            **auth("token-alice"),
            "Idempotency-Key": "test-key-0005"
        }
    )

    assert response.status_code == 201

    # Имитируем повторную загрузку сервиса.
    restored_state = main.load_state()

    ticket_id = response.json()["ticket_id"]

    assert any(
        ticket["ticket_id"] == ticket_id
        for ticket in restored_state["tickets"]
    )

    assert (
        "alice:test-key-0005"
        in restored_state["_idempotency"]
    )
