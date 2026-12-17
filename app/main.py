import logging
import os
import secrets
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from dotenv import load_dotenv

from app.database import get_connection, init_db

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("fishing_app")

app = FastAPI(title=os.getenv("APP_TITLE", "Рыболовная фирма"))
security = HTTPBasic()

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "changeme123")


@app.on_event("startup")
def startup_event():
    init_db()
    logger.info("База данных инициализирована, приложение запущено.")


def verify_admin(credentials: HTTPBasicCredentials = Depends(security)):
    is_user_ok = secrets.compare_digest(credentials.username, ADMIN_USER)
    is_pass_ok = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (is_user_ok and is_pass_ok):
        logger.warning(f"Неудачная попытка входа пользователя: {credentials.username}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


class BoatCreate(BaseModel):
    name: str
    reg_number: str
    captain: str
    max_capacity_kg: float = 5000.0


class TripCreate(BaseModel):
    boat_id: int
    bank_name: str
    departure_date: str
    return_date: str


class CatchCreate(BaseModel):
    trip_id: int
    fish_species: str
    weight_kg: float


@app.get("/health")
def health_check():
    conn = get_connection()
    try:
        conn.execute("SELECT 1")
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        logger.error(f"Ошибка проверки здоровья БД: {e}")
        raise HTTPException(status_code=500, detail="Database unavailable")
    finally:
        conn.close()


@app.get("/api/boats")
def list_boats():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM boats ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/api/boats", status_code=201)
def create_boat(boat: BoatCreate, user: str = Depends(verify_admin)):
    if boat.max_capacity_kg <= 0:
        raise HTTPException(status_code=400, detail="Грузоподъёмность должна быть больше 0")
    conn = get_connection()
    try:
        cursor = conn.execute(
            "INSERT INTO boats (name, reg_number, captain, max_capacity_kg) VALUES (?, ?, ?, ?)",
            (boat.name, boat.reg_number, boat.captain, boat.max_capacity_kg)
        )
        conn.commit()
        logger.info(f"Пользователь {user} добавил катер '{boat.name}' ({boat.reg_number})")
        return {"id": cursor.lastrowid, **boat.model_dump()}
    except Exception as e:
        logger.error(f"Ошибка создания катера: {e}")
        raise HTTPException(status_code=400, detail="Катер с таким номером уже существует или данные некорректны")
    finally:
        conn.close()


@app.delete("/api/boats/{boat_id}")
def delete_boat(boat_id: int, user: str = Depends(verify_admin)):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM catches WHERE trip_id IN (SELECT id FROM trips WHERE boat_id = ?)",
            (boat_id,)
        )
        cur.execute("DELETE FROM trips WHERE boat_id = ?", (boat_id,))
        cur.execute("DELETE FROM boats WHERE id = ?", (boat_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Катер не найден")
        logger.info(f"Пользователь {user} удалил катер #{boat_id}")
        return {"status": "deleted", "id": boat_id}
    finally:
        conn.close()


@app.get("/api/trips")
def list_trips():
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT trips.*, boats.name AS boat_name
            FROM trips JOIN boats ON trips.boat_id = boats.id
            ORDER BY trips.id DESC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/api/trips", status_code=201)
def create_trip(trip: TripCreate, user: str = Depends(verify_admin)):
    if trip.return_date < trip.departure_date:
        logger.warning("Попытка создать рейс с датой возврата раньше даты выхода")
        raise HTTPException(status_code=400, detail="Дата возвращения не может быть раньше даты выхода")

    conn = get_connection()
    try:
        boat = conn.execute("SELECT id FROM boats WHERE id = ?", (trip.boat_id,)).fetchone()
        if not boat:
            raise HTTPException(status_code=404, detail="Указанный катер не найден")

        cursor = conn.execute(
            "INSERT INTO trips (boat_id, bank_name, departure_date, return_date) VALUES (?, ?, ?, ?)",
            (trip.boat_id, trip.bank_name, trip.departure_date, trip.return_date)
        )
        conn.commit()
        logger.info(f"Пользователь {user} зарегистрировал рейс #{cursor.lastrowid} на банку '{trip.bank_name}'")
        return {"id": cursor.lastrowid, **trip.model_dump()}
    finally:
        conn.close()


@app.delete("/api/trips/{trip_id}")
def delete_trip(trip_id: int, user: str = Depends(verify_admin)):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM catches WHERE trip_id = ?", (trip_id,))
        cur.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Рейс не найден")
        logger.info(f"Пользователь {user} удалил рейс #{trip_id}")
        return {"status": "deleted", "id": trip_id}
    finally:
        conn.close()


@app.get("/api/catches")
def list_catches():
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT catches.*, trips.bank_name, boats.name AS boat_name
            FROM catches
            JOIN trips ON catches.trip_id = trips.id
            JOIN boats ON trips.boat_id = boats.id
            ORDER BY catches.id DESC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/api/catches", status_code=201)
def create_catch(item: CatchCreate, user: str = Depends(verify_admin)):
    if item.weight_kg <= 0:
        raise HTTPException(status_code=400, detail="Вес улова должен быть положительным")

    conn = get_connection()
    try:
        trip_info = conn.execute("""
            SELECT trips.id, boats.max_capacity_kg
            FROM trips JOIN boats ON trips.boat_id = boats.id
            WHERE trips.id = ?
        """, (item.trip_id,)).fetchone()

        if not trip_info:
            raise HTTPException(status_code=404, detail="Рейс не найден")

        current_weight = conn.execute(
            "SELECT COALESCE(SUM(weight_kg), 0) AS total FROM catches WHERE trip_id = ?",
            (item.trip_id,)
        ).fetchone()["total"]

        if current_weight + item.weight_kg > trip_info["max_capacity_kg"]:
            logger.warning(f"Превышение грузоподъёмности в рейсе #{item.trip_id}")
            raise HTTPException(
                status_code=400,
                detail=f"Превышена грузоподъёмность катера ({trip_info['max_capacity_kg']} кг). Уже загружено: {current_weight} кг."
            )

        cursor = conn.execute(
            "INSERT INTO catches (trip_id, fish_species, weight_kg) VALUES (?, ?, ?)",
            (item.trip_id, item.fish_species, item.weight_kg)
        )
        conn.commit()
        logger.info(f"Пользователь {user} добавил улов: {item.fish_species} ({item.weight_kg} кг) в рейс #{item.trip_id}")
        return {"id": cursor.lastrowid, **item.model_dump()}
    finally:
        conn.close()


@app.get("/", response_class=HTMLResponse)
def web_ui():
    return """
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Рыболовная фирма — Учёт улова</title>
        <style>
            body { font-family: sans-serif; max-width: 960px; margin: 20px auto; padding: 0 15px; background: #f4f7f9; }
            h1 { color: #1b4965; }
            .card { background: white; padding: 15px; margin-bottom: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            input, select, button { padding: 8px; margin: 5px 0; }
            button { background: #1b4965; color: white; border: none; border-radius: 4px; cursor: pointer; }
            button:hover { background: #2c6e91; }
            button.del-btn { background: #c0392b; padding: 5px 10px; }
            button.del-btn:hover { background: #962d22; }
            table { width: 100%; border-collapse: collapse; margin-top: 10px; }
            th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
            th { background: #eef3f7; }
            .err { color: red; font-weight: bold; }
        </style>
    </head>
    <body>
        <h1>🐟 АИС «Рыболовная фирма»</h1>
        <p id="error-box" class="err"></p>

        <div class="card">
            <h3>1. Катера</h3>
            <input id="b-name" placeholder="Название (напр. Борей)">
            <input id="b-num" placeholder="Борт. номер (Р-101)">
            <input id="b-cap" placeholder="Капитан">
            <input id="b-max" type="number" value="5000" placeholder="Макс. вес (кг)">
            <button onclick="addBoat()">Добавить катер</button>
            <table id="boats-table">
                <thead><tr><th>ID</th><th>Название</th><th>Номер</th><th>Капитан</th><th>Лимит (кг)</th><th>Действие</th></tr></thead>
                <tbody></tbody>
            </table>
        </div>

        <div class="card">
            <h3>2. Рейсы</h3>
            <input id="t-boat" type="number" placeholder="ID катера">
            <input id="t-bank" placeholder="Рыболовная банка">
            <input id="t-dep" type="date">
            <input id="t-ret" type="date">
            <button onclick="addTrip()">Добавить рейс</button>
            <table id="trips-table">
                <thead><tr><th>ID</th><th>Катер</th><th>Банка</th><th>Выход</th><th>Возврат</th><th>Действие</th></tr></thead>
                <tbody></tbody>
            </table>
        </div>

        <div class="card">
            <h3>3. Улов</h3>
            <input id="c-trip" type="number" placeholder="ID рейса">
            <input id="c-fish" placeholder="Сорт рыбы (Треска)">
            <input id="c-weight" type="number" placeholder="Вес (кг)">
            <button onclick="addCatch()">Записать улов</button>
            <table id="catches-table">
                <thead><tr><th>ID</th><th>Рейс / Катер</th><th>Банка</th><th>Сорт рыбы</th><th>Вес (кг)</th></tr></thead>
                <tbody></tbody>
            </table>
        </div>

        <script>
            async function loadAll() {
                const boats = await (await fetch('/api/boats')).json();
                document.querySelector('#boats-table tbody').innerHTML = boats.map(b =>
                    `<tr>
                        <td>${b.id}</td>
                        <td>${b.name}</td>
                        <td>${b.reg_number}</td>
                        <td>${b.captain}</td>
                        <td>${b.max_capacity_kg}</td>
                        <td><button class="del-btn" onclick="deleteItem('boats', ${b.id})">Удалить</button></td>
                    </tr>`
                ).join('');

                const trips = await (await fetch('/api/trips')).json();
                document.querySelector('#trips-table tbody').innerHTML = trips.map(t =>
                    `<tr>
                        <td>${t.id}</td>
                        <td>${t.boat_name} (ID:${t.boat_id})</td>
                        <td>${t.bank_name}</td>
                        <td>${t.departure_date}</td>
                        <td>${t.return_date}</td>
                        <td><button class="del-btn" onclick="deleteItem('trips', ${t.id})">Удалить</button></td>
                    </tr>`
                ).join('');

                const catches = await (await fetch('/api/catches')).json();
                document.querySelector('#catches-table tbody').innerHTML = catches.map(c =>
                    `<tr><td>${c.id}</td><td>#${c.trip_id} (${c.boat_name})</td><td>${c.bank_name}</td><td>${c.fish_species}</td><td>${c.weight_kg}</td></tr>`
                ).join('');
            }

            async function postData(url, body) {
                document.getElementById('error-box').innerText = '';
                const res = await fetch(url, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body)
                });
                if (!res.ok) {
                    const err = await res.json();
                    document.getElementById('error-box').innerText = 'Ошибка: ' + (err.detail || res.statusText);
                } else {
                    loadAll();
                }
            }

            async function deleteItem(entity, id) {
                document.getElementById('error-box').innerText = '';
                if (!confirm('Удалить запись #' + id + '?')) return;
                const res = await fetch(`/api/${entity}/${id}`, { method: 'DELETE' });
                if (!res.ok) {
                    const err = await res.json().catch(() => ({}));
                    document.getElementById('error-box').innerText = 'Ошибка удаления: ' + (err.detail || res.statusText);
                } else {
                    loadAll();
                }
            }

            function addBoat() {
                postData('/api/boats', {
                    name: document.getElementById('b-name').value,
                    reg_number: document.getElementById('b-num').value,
                    captain: document.getElementById('b-cap').value,
                    max_capacity_kg: Number(document.getElementById('b-max').value)
                });
            }

            function addTrip() {
                postData('/api/trips', {
                    boat_id: Number(document.getElementById('t-boat').value),
                    bank_name: document.getElementById('t-bank').value,
                    departure_date: document.getElementById('t-dep').value,
                    return_date: document.getElementById('t-ret').value
                });
            }

            function addCatch() {
                postData('/api/catches', {
                    trip_id: Number(document.getElementById('c-trip').value),
                    fish_species: document.getElementById('c-fish').value,
                    weight_kg: Number(document.getElementById('c-weight').value)
                });
            }

            loadAll();
        </script>
    </body>
    </html>
    """