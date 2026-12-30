.PHONY: up down logs ps health llm-health seed test

COMPOSE = docker compose

# Собрать образы и запустить все сервисы
up:
	$(COMPOSE) up -d --build

# Остановить сервисы, сохранив данные
down:
	$(COMPOSE) down

# Показать логи всех сервисов
logs:
	$(COMPOSE) logs -f --tail=100

# Показать состояние сервисов
ps:
	$(COMPOSE) ps

health:
	@echo "=== Application readiness ==="
	@curl -sS -i http://localhost:8000/health/ready
	@echo ""
	@echo "=== Application and LLM configuration ==="
	@curl -sS http://localhost:8000/health
	@echo ""
	@echo "=== Domain API ==="
	@curl -sS http://localhost:8001/ready
	@echo ""
	@echo "=== Docker services ==="
	@$(COMPOSE) ps
	@echo ""
	@echo "=== DeepSeek API ==="
	@$(COMPOSE) exec -T app python -m src.check_llm
llm-health:
	$(COMPOSE) exec -T app python -m src.check_llm
seed:
	$(COMPOSE) exec -T postgres psql -v ON_ERROR_STOP=1 -U assistant -d assistant < postgres/seed.sql
	$(COMPOSE) exec -T app python -m src.rag.ingest
test:
	$(COMPOSE) run --rm --no-deps \
		-e STATE_FILE=/tmp/service_state.json \
		-e PYTHONPATH=/app \
		-v "$(CURDIR)/tests:/tests:ro" \
		-v "$(CURDIR)/data/domain/service_state.json:/tmp/service_state.json:ro" \
		building-api \
		pytest -q -p no:cacheprovider /tests/test_domain_api.py
	$(COMPOSE) run --rm --no-deps \
		-e PYTHONPATH=/app \
		-v "$(CURDIR)/app/src/test_registry_unit.py:/tests/test_registry_unit.py:ro" \
		app \
		pytest -q -p no:cacheprovider /tests/test_registry_unit.py
