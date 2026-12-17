# Fishing Farm System (FastAPI + SQLite)- учет  промыслового флота


Веб-приложение учёта катеров, рейсов и улова на **FastAPI** и **SQLite** с базовой аутентификацией (`HTTPBasic`), проверками бизнес-логики и веб-интерфейсом.

## Быстрый запуск

```cmd
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

После запуска доступны:
* Веб-интерфейс: `http://127.0.0.1:8000/`
* Интерактивная документация API (Swagger): `http://127.0.0.1:8000/docs`
* Проверка состояния сервиса: `http://127.0.0.1:8000/health`

## Основные эндпоинты API

* `GET /health` — проверка статуса приложения.
* `GET /api/boats`, `POST /api/boats`, `DELETE /api/boats/{boat_id}` — работа с катерами.
* `GET /api/trips`, `POST /api/trips`, `DELETE /api/trips/{trip_id}` — работа с рейсами (проверка дат и существования катера).
* `GET /api/catches`, `POST /api/catches`, `DELETE /api/catches/{catch_id}` — учёт улова (проверка лимита грузоподъёмности катера за рейс).

## Схема базы данных (SQLite)

* **`boats`** — катера: `id` (`PK`), `name`, `board_number` (`UNIQUE`), `captain`, `max_capacity` (`> 0`).
* **`trips`** — рейсы: `id` (`PK`), `boat_id` (`FK -> boats.id`), `bank_name`, `departure_date`, `return_date` (`return_date >= departure_date`).
* **`catches`** — улов: `id` (`PK`), `trip_id` (`FK -> trips.id`), `fish_type`, `weight` (суммарный вес за рейс не превышает `max_capacity` катера).

Связи: `boats (1) -> trips (N) -> catches (N)`. При удалении записи родителя связанные дочерние записи удаляются каскадно.

## Правила внесения изменений

* **Ветки:** `main` — стабильная ветка, `develop` — ветка разработки, новые задачи ведутся в ветках `feature/...` и вливаются в `develop` через Pull Request.
* **Проверки перед коммитом/PR:** запуск `uvicorn app.main:app --reload`, проверка `/health` и `/docs`, контроль `git status`.
* **Запрещено:** коммитить `venv/`, `__pycache__/`, файлы БД (`*.db`, `*.sqlite*`) и `.env` с секретами, а также пушить напрямую в `main` без согласования.
* **Приёмка:** проверка изменений в PR, слияние в `develop`, затем выпуск релиза в `main` с тегом версии.
