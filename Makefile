.PHONY: test api ui db seed

test:
	cd backend && python -m pytest

api:
	cd backend && uvicorn app.main:app --reload --port 8000

ui:
	cd frontend && npm run dev

db:
	docker compose up -d postgres

seed:
	cd backend && alembic upgrade head && python -m app.seed
