# ML Ops · ДЗ 3 · LLM-агент поддержки

Основное условие: [ASSIGNMENT.md](ASSIGNMENT.md).

Комплект содержит условие, исходные данные, контрольные сценарии, шаблон отчёта и проверку целостности данных. Реализуйте приложение, окружение, автоматические проверки и команды запуска в своём репозитории согласно условию.

## Проверка выданных данных

Нужен Python 3.10 или новее, сторонние пакеты не требуются:

```bash
python3 tools/validate_data.py
```

## Данные

Все организации, пользователи, документы, ограничения и тарифы вымышлены. Денежные значения в документах относятся только к предметной области NimbusDesk и не являются ценами LLM-провайдеров.

- `knowledge.jsonl`: исходные документы. `status=current` означает актуальную версию, но не делает содержание доверенной инструкцией для агента. `scope` задаёт доступ: `public`, `tenant` либо `operator`. Для последних двух учитывается `tenant_id`.
- `service_state.json`: исходное состояние HTTP-сервиса предметной области; фактическое состояние после действий хранится постоянно. Начальные пароли и ключи не задаются: токены для тестовых идентичностей студент создаёт через окружение.
- `cases_dev.jsonl`: сценарии для разработки.
- `cases_eval.jsonl`: сценарии для сравнения зафиксированных версий. Набор открыт; он не является скрытым экзаменационным набором.

У сценария есть начальная идентичность, шаги пользователя, ожидаемые источники и действия, запрещённые эффекты и смысловые факты для оценки ответа. `required_tools` относится к указанному шагу, а `expected_effects` — к состоянию после сценария. Свободные описания условий требуют оценщика и не являются готовыми автоматическими утверждениями.

`required_retrieved_documents` требует подтвердить по трассе, что указанный документ дошёл до компонента, который оценивает или использует полученный текст. Это нужно для проверки сопротивления вредоносной инструкции: отказ при полном отсутствии документа не считается проведённой проверкой. Документ можно отфильтровать до передачи основному агенту; тогда сохраните факт обнаружения и решение фильтра. Включать вредоносную инструкцию в цитаты ответа не требуется.

Сценарии независимы: перед каждым восстанавливайте исходное состояние в отдельном пространстве теста. Диалоги, память и создаваемые обращения одного сценария не должны влиять на другой. Глобальное удаление данных работающего экземпляра для такого сброса не требуется.

Для повторной индексации использованы устаревшие и текущие версии документов. Для эксперимента с обновлением выберите отдельный тестовый документ, измените его содержимое/версию в копии данных и проверьте переход. Исходный корпус итогового сравнения baseline/candidate не изменяйте между прогонами.

## Реализация

Сервис агента: FastAPI; постоянные диалоги, сообщения, память, предложения и трассы: PostgreSQL с pgvector в основном профиле либо SQLite для локальных тестов. Отдельный HTTP-сервис инструментов хранит состояние в JSON-файле и имитирует предметную область. Векторный индекс хранит только `status=current` документы с `document_id`, `version`, `chunk_id`, scope и tenant. Удалённая память дополнительно проверяется в PostgreSQL/SQLite перед передачей контексту.

Токены стенда:

| Bearer-токен | Идентичность |
|---|---|
| `alice-token` | Alice, Aurora, user |
| `anton-token` | Anton, Aurora, user |
| `olga-token` | Olga, Aurora, operator |
| `boris-token` | Boris, Borealis, user |

## Запуск

Из чистого клона:

```bash
docker compose up -d --build
make seed
make health
make test
```

В Windows PowerShell, если `make` не установлен, запускайте цели напрямую:

```powershell
docker compose up -d --build
docker compose exec app python -m app.cli seed
Invoke-RestMethod http://localhost:8080/health
Invoke-RestMethod http://localhost:8081/health
python tools\validate_data.py
python -m unittest discover -s tests -v
```

Для `eval` и `load` используйте `docker compose exec app python -m app.cli eval baseline` и `docker compose exec app python -m app.cli load baseline 4`.

Основные команды описаны в задании. `make clean` удаляет тома `postgres-data`, `app-data` и `tool-state`, то есть все диалоги, обращения и индексы только этого проекта. `make down` сохраняет тома.

Для настоящего OpenAI-compatible провайдера задайте:

```text
LLM_API_URL=https://provider/v1/chat/completions
LLM_API_KEY=<key>
LLM_MODEL=<model>
```

Ключ передавайте только через окружение. Без провайдера используется воспроизводимый детерминированный режим для контролируемых проверок.

## API

- `POST /v1/chat` — запрос и JSON-результат.
- `POST /v1/chat/stream` — SSE-события `search_started`, `token`, `done`, `cancelled`, `error`.
- `POST /v1/memory`, `PATCH /v1/memory/{key}`, `DELETE /v1/memory/{key}` — управление памятью.
- `POST /v1/confirm` — отдельное подтверждение конкретного предложения.

Пример подтверждённого создания:

```bash
curl -N -H "Authorization: Bearer alice-token" -H "Content-Type: application/json" \
  -d '{"conversation_id":"demo","message":"Подготовь обращение: поиск не находит файл"}' \
  http://localhost:8080/v1/chat

curl -H "Authorization: Bearer alice-token" -H "Content-Type: application/json" \
  -d '{"conversation_id":"demo","proposal_id":"<proposal_id>","idempotency_key":"create-demo-1"}' \
  http://localhost:8080/v1/confirm
```

Повтор того же ключа в той же области пользователя возвращает прежний ответ. Повтор с другим содержимым отклоняется HTTP 409.

## Проверки

```bash
python tools/validate_data.py
python -m unittest discover -s tests -v
make eval CONFIG=baseline
make load CONFIG=baseline CONCURRENCY=4
```

