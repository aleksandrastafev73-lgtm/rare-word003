"""Flask-приложение игры «Редкий ответ»."""
import secrets
import threading
import time
from flask import Flask, jsonify, render_template, request, session
from game import GameEngine
from data import DataStore

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
store = DataStore()
engine = GameEngine(store)
rooms = {}
rooms_lock = threading.RLock()


def error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def get_room(room_id):
    room = rooms.get(room_id.upper())
    if not room:
        return None
    return room


def player_context(room_id):
    room = get_room(room_id)
    pid = session.get("player_id")
    if not room or not pid or pid not in room["players"]:
        return None, None
    return room, pid


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/room/<room_id>")
def game_page(room_id):
    return render_template("game.html", room_id=room_id.upper())


@app.get("/results/<room_id>")
def results_page(room_id):
    return render_template("results.html", room_id=room_id.upper())


@app.get("/api/leaderboard")
def leaderboard():
    return jsonify({"ok": True, "scores": store.get_scores()})


@app.post("/api/create")
def create_room():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "team")
    if mode not in ("team", "duel", "chain"):
        return error("Неизвестный режим игры.")
    try:
        max_players = int(data.get("max_players", 2))
    except (TypeError, ValueError):
        max_players = 2
    if not 2 <= max_players <= 8:
        return error("Можно выбрать от 2 до 8 игроков.")
    room_id = secrets.token_hex(3).upper()
    pid = secrets.token_hex(12)
    now = time.time()
    with rooms_lock:
        rooms[room_id] = {
            "id": room_id, "mode": mode, "max_players": max_players,
            "players": {pid: {"name": clean_name(data.get("name"), "Игрок 1"), "joined": now, "last_seen": now}},
            "host": pid, "round": 1, "total_rounds": 10, "score": 0, "history": [],
            "phase": "waiting", "round_data": None, "created": now, "finished": False
        }
    session["player_id"] = pid
    session["room_id"] = room_id
    return jsonify({"ok": True, "room_id": room_id, "player_id": pid})


def clean_name(value, fallback):
    name = str(value or "").strip()[:18]
    return name or fallback


@app.post("/api/join")
def join_room():
    data = request.get_json(silent=True) or {}
    room_id = str(data.get("room_id", "")).strip().upper()
    name = clean_name(data.get("name"), "Игрок 2")
    with rooms_lock:
        room = get_room(room_id)
        if not room:
            return error("Комната не найдена. Проверьте код.")
        if len(room["players"]) >= room.get("max_players", 2):
            return error("В комнате уже максимальное количество игроков.")
        if room["finished"]:
            return error("Эта игра уже завершена.")
        pid = secrets.token_hex(12)
        room["players"][pid] = {"name": name, "joined": time.time(), "last_seen": time.time()}
        session["player_id"] = pid
        session["room_id"] = room_id
        if len(room["players"]) == room.get("max_players", 2):
            engine.start_round(room)
    return jsonify({"ok": True, "room_id": room_id, "player_id": pid})


@app.get("/api/state/<room_id>")
def state(room_id):
    with rooms_lock:
        room, pid = player_context(room_id)
        if not room:
            return error("Вы не подключены к этой комнате.", 403)
        room["players"][pid]["last_seen"] = time.time()
        engine.tick(room)
        return jsonify({"ok": True, "state": engine.public_state(room, pid)})


@app.post("/api/submit/<room_id>")
def submit(room_id):
    data = request.get_json(silent=True) or {}
    answer = str(data.get("answer", "")).strip()
    with rooms_lock:
        room, pid = player_context(room_id)
        if not room:
            return error("Сессия комнаты потеряна. Войдите по коду ещё раз.", 403)
        room["players"][pid]["last_seen"] = time.time()
        if answer == "/hint":
            return jsonify({"ok": True, "hint": engine.hint(room)})
        if answer == "/skip":
            engine.skip(room, pid)
            return jsonify({"ok": True, "state": engine.public_state(room, pid)})
        if not answer:
            return error("Введите ответ или используйте /skip.")
        try:
            engine.submit(room, pid, answer)
        except ValueError as exc:
            return error(str(exc))
        return jsonify({"ok": True, "state": engine.public_state(room, pid)})


@app.post("/api/next/<room_id>")
def next_round(room_id):
    with rooms_lock:
        room, pid = player_context(room_id)
        if not room:
            return error("Комната не найдена.", 404)
        if pid != room["host"]:
            return error("Следующий раунд может начать создатель комнаты.", 403)
        if room["phase"] != "results":
            return error("Раунд ещё не завершён.")
        engine.advance(room)
        return jsonify({"ok": True, "state": engine.public_state(room, pid)})


@app.post("/api/restart/<room_id>")
def restart(room_id):
    with rooms_lock:
        room, pid = player_context(room_id)
        if not room:
            return error("Комната не найдена.", 404)
        if pid != room["host"]:
            return error("Начать заново может создатель комнаты.", 403)
        room.update({"round": 1, "score": 0, "history": [], "phase": "waiting", "round_data": None, "finished": False})
        engine.start_round(room)
        return jsonify({"ok": True, "state": engine.public_state(room, pid)})


if __name__ == "__main__":
    print("Редкий ответ: http://localhost:5000")
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
