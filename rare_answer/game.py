"""Правила и состояние раундов игры «Редкий ответ»."""
import math
import time
import re


class GameEngine:
    ROUND_SECONDS = 15
    RECONNECT_SECONDS = 30

    def __init__(self, store):
        self.store = store

    def start_round(self, room):
        if len(room["players"]) < room.get("max_players", 2):
            room["phase"] = "waiting"
            return
        question = self.store.random_question(room["history"])
        room["round_data"] = {
            "question": question, "deadline": time.time() + self.ROUND_SECONDS,
            "answers": {}, "turn": 0, "chain": [], "round_score": 0,
            "round_result": None, "started": time.time()
        }
        room["phase"] = "playing"

    def hint(self, room):
        rd = room.get("round_data")
        if not rd:
            return "Подсказка пока недоступна."
        return "Категория: " + rd["question"]["category"] + "."

    @staticmethod
    def normalize(answer):
        return " ".join(answer.casefold().strip().split()).strip(" .,!?:;")

    @staticmethod
    def validate_answer(category, answer):
        # Локальная эвристическая проверка, не подключённая нейросеть.
        value = " ".join(str(answer).strip().split())
        if len(value) < 2:
            return False, "Ответ слишком короткий."
        if len(value) > 70:
            return False, "Ответ слишком длинный."
        if not re.search(r"[A-Za-zА-Яа-яЁё]", value):
            return False, "Ответ должен содержать слово, а не только символы или цифры."
        if re.search(r"(.)\\1{4,}", value, flags=re.IGNORECASE):
            return False, "Похоже на случайный набор повторяющихся символов."
        if len(re.findall(r"[^A-Za-zА-Яа-яЁё0-9 -]", value)) > 3:
            return False, "В ответе слишком много специальных символов."
        return True, "Ответ принят локальной проверкой."

    def evaluate(self, category, answer):
        freq = self.store.frequency(category, answer)
        rare = freq is None
        if rare:
            freq = 0.0001
        score = max(0, min(100, int(100 - 90 * math.log10(freq * 1000 + 1))))
        return {"answer": answer, "freq": freq, "score": score, "rare": rare, "poison": freq > 0.5}

    def submit(self, room, pid, answer):
        rd = room.get("round_data")
        if room["phase"] != "playing" or not rd:
            raise ValueError("Сейчас нельзя отправить ответ.")
        if time.time() > rd["deadline"]:
            self.tick(room)
            raise ValueError("Время вышло.")
        valid, reason = self.validate_answer(rd["question"]["category"], answer)
        if not valid:
            raise ValueError("Проверка ответа: " + reason)
        mode = room["mode"]
        if mode == "team":
            if pid in rd["answers"]:
                raise ValueError("Вы уже отправили ответ. Ждём второго игрока.")
            result = self.evaluate(rd["question"]["category"], answer)
            rd["answers"][pid] = result
            self.store.learn(rd["question"]["category"], answer)
            if len(rd["answers"]) == len(room["players"]):
                self.finish_team(room)
        elif mode == "duel":
            players = list(room["players"])
            if pid in rd["answers"]:
                raise ValueError("Вы уже отправили ответ.")
            if len(rd["answers"]) == 0:
                if pid != players[0]:
                    raise ValueError("Сначала отвечает создатель комнаты.")
                rd["answers"][pid] = {"raw": answer, "role": "answer"}
                rd["deadline"] = time.time() + self.ROUND_SECONDS
            else:
                if pid == players[0]:
                    raise ValueError("Создатель уже отправил загаданное слово.")
                if pid in rd["answers"]:
                    raise ValueError("Вы уже отправили ответ.")
                target = rd["answers"][players[0]]["raw"]
                guessed = self.normalize(answer) == self.normalize(target)
                rd["answers"][pid] = {"role": "guess", "answer": answer, "score": 25 if guessed else 0, "guessed": guessed}
                if len(rd["answers"]) == len(players):
                    actual = self.evaluate(rd["question"]["category"], target)
                    actual["guess_bonus"] = sum(x.get("score", 0) for key, x in rd["answers"].items() if key != players[0])
                    actual["guessed"] = any(x.get("guessed", False) for key, x in rd["answers"].items() if key != players[0])
                    rd["answers"][players[0]] = actual
                    self.store.learn(rd["question"]["category"], target)
                    self.finish_duel(room)
        else:
            players = list(room["players"])
            expected = players[rd["turn"] % len(players)]
            if pid != expected:
                raise ValueError("Сейчас очередь другого игрока.")
            previous = rd["chain"][-1] if rd["chain"] else None
            current = self.evaluate(rd["question"]["category"], answer)
            if current["poison"] or (previous and current["score"] <= previous["score"]):
                rd["chain"].append({"player": pid, **current, "failed": True})
                self.finish_chain(room, failed=pid)
                return
            rd["chain"].append({"player": pid, **current, "failed": False})
            self.store.learn(rd["question"]["category"], answer)
            rd["turn"] += 1
            rd["deadline"] = time.time() + self.ROUND_SECONDS
            if rd["turn"] >= len(players) * 2:
                self.finish_chain(room, failed=None)

    def finish_team(self, room):
        rd = room["round_data"]
        players = list(room["players"])
        answers = [rd["answers"][pid] for pid in players]
        normalized = [self.normalize(a.get("answer", "")) for a in answers]
        same = len(set(normalized)) < len(normalized)
        poison = any(a.get("poison", False) for a in answers)
        raw = sum(a.get("score", 0) for a in answers)
        multiplier = 0 if poison else (0.5 if same else 1.2)
        total = int(raw * multiplier)
        rd["round_score"] = total
        rd["round_result"] = {"type": "team", "same": same, "poison": poison, "multiplier": multiplier, "total": total}
        self.complete(room)

    def finish_duel(self, room):
        rd = room["round_data"]
        players = list(room["players"])
        a = rd["answers"][players[0]]
        poison = a.get("poison", False)
        bonus = a.get("guess_bonus", 0)
        total = 0 if poison else a.get("score", 0) + bonus
        rd["round_score"] = total
        rd["round_result"] = {"type": "duel", "poison": poison, "total": total, "guessed": a.get("guessed", False), "bonus": bonus}
        self.complete(room)

    def finish_chain(self, room, failed):
        rd = room["round_data"]
        earned = sum(x["score"] for x in rd["chain"] if not x.get("failed"))
        rd["round_score"] = earned
        rd["round_result"] = {"type": "chain", "failed": failed, "total": earned, "turns": len(rd["chain"])}
        self.complete(room)

    def complete(self, room):
        rd = room["round_data"]
        room["score"] += rd["round_score"]
        rd["deadline"] = None
        room["phase"] = "results"
        summary = {
            "round": room["round"], "question": rd["question"]["text"],
            "category": rd["question"]["category"], "mode": room["mode"],
            "round_score": rd["round_score"], "team_total": room["score"],
            "answers": rd["answers"], "chain": rd["chain"], "result": rd["round_result"]
        }
        room["history"].append(summary)
        if room["round"] >= room["total_rounds"]:
            room["finished"] = True
            room["phase"] = "finished"
            names = [p["name"] for p in room["players"].values()]
            self.store.save_score(names, room["score"], room["mode"])

    def tick(self, room):
        rd = room.get("round_data")
        if not rd or not rd.get("deadline"):
            return
        now = time.time()
        # Если игрок пропал, даём ему 30 секунд на возвращение.
        disconnected = [p for p in room["players"].values() if now - p["last_seen"] > self.RECONNECT_SECONDS]
        if disconnected:
            room["phase"] = "disconnected"
            return
        if room["phase"] == "disconnected":
            room["phase"] = "playing"
        if room["phase"] != "playing":
            return
        if now >= rd["deadline"]:
            if room["mode"] == "team":
                for pid in room["players"]:
                    if pid not in rd["answers"]:
                        rd["answers"][pid] = {"answer": "—", "freq": 0, "score": 0, "rare": False, "poison": False, "timeout": True}
                self.finish_team(room)
            elif room["mode"] == "duel":
                players = list(room["players"])
                if len(rd["answers"]) == 0:
                    rd["round_score"] = 0
                    rd["round_result"] = {"type": "duel", "total": 0, "guessed": False, "bonus": 0, "poison": False}
                    self.complete(room)
                else:
                    target = rd["answers"][players[0]].get("raw", "—")
                    for player_id in players[1:]:
                        rd["answers"].setdefault(player_id, {"role": "guess", "answer": "—", "score": 0, "timeout": True})
                    actual = self.evaluate(rd["question"]["category"], target)
                    actual["guess_bonus"] = sum(x.get("score", 0) for key, x in rd["answers"].items() if key != players[0])
                    actual["guessed"] = any(x.get("guessed", False) for key, x in rd["answers"].items() if key != players[0])
                    actual["timeout"] = True
                    rd["answers"][players[0]] = actual
                    self.store.learn(rd["question"]["category"], target)
                    self.finish_duel(room)
            else:
                self.finish_chain(room, failed=list(room["players"])[rd["turn"] % len(room["players"])])

    def skip(self, room, pid):
        rd = room.get("round_data")
        if room["phase"] != "playing" or not rd:
            raise ValueError("Сейчас нельзя пропустить вопрос.")
        if room["mode"] == "team":
            if pid in rd["answers"]:
                raise ValueError("Вы уже ответили.")
            rd["answers"][pid] = {"answer": "Пропуск", "score": 0, "freq": 0, "rare": False, "poison": False, "skip": True}
            if len(rd["answers"]) == len(room["players"]):
                self.finish_team(room)
        elif room["mode"] == "duel":
            players = list(room["players"])
            if pid == players[0] and not rd["answers"]:
                rd["round_result"] = {"type": "duel", "total": 0, "guessed": False, "bonus": 0, "poison": False}
                self.complete(room)
            elif pid != players[0] and len(rd["answers"]) >= 1:
                rd["answers"][pid] = {"role": "guess", "answer": "Пропуск", "score": 0}
                if len(rd["answers"]) == len(players):
                    target = rd["answers"][players[0]]["raw"]
                    actual = self.evaluate(rd["question"]["category"], target)
                    actual["guess_bonus"] = sum(x.get("score", 0) for key, x in rd["answers"].items() if key != players[0])
                    actual["guessed"] = False
                    rd["answers"][players[0]] = actual
                    self.store.learn(rd["question"]["category"], target)
                    self.finish_duel(room)
            else:
                raise ValueError("Сейчас пропуск недоступен.")
        else:
            expected = list(room["players"])[rd["turn"] % len(room["players"])]
            if pid != expected:
                raise ValueError("Сейчас очередь другого игрока.")
            self.finish_chain(room, failed=pid)

    def advance(self, room):
        if room["finished"]:
            return
        room["round"] += 1
        self.start_round(room)

    def public_state(self, room, pid):
        rd = room.get("round_data")
        players = [{"name": p["name"], "online": time.time() - p["last_seen"] <= self.RECONNECT_SECONDS,
                    "me": key == pid} for key, p in room["players"].items()]
        data = {
            "room_id": room["id"], "mode": room["mode"], "players": players,
            "round": room["round"], "total_rounds": room["total_rounds"],
            "score": room["score"], "phase": room["phase"], "is_host": pid == room["host"],
            "finished": room["finished"], "history": room["history"]
        }
        if rd:
            data["question"] = rd["question"]["text"]
            data["category"] = rd["question"]["category"]
            data["deadline"] = rd["deadline"]
            data["seconds_left"] = max(0, int(rd["deadline"] - time.time() + 0.999)) if rd["deadline"] else 0
            data["submitted"] = pid in rd["answers"] or (room["mode"] == "chain" and list(room["players"])[rd["turn"] % len(room["players"])] != pid)
            data["my_turn"] = room["mode"] != "chain" or list(room["players"])[rd["turn"] % len(room["players"])] == pid
            data["answer_count"] = len(rd["answers"])
            data["player_count"] = len(room["players"])
            data["max_players"] = room.get("max_players", 2)
            data["rarity"] = None
            data["round_result"] = rd["round_result"]
            # До окончания раунда чужие ответы не раскрываются.
            if room["phase"] in ("results", "finished"):
                data["answers"] = rd["answers"]
                data["chain"] = rd["chain"]
                data["result"] = rd["round_result"]
                for answer_data in data["answers"].values():
                    if "freq" in answer_data:
                        f = answer_data["freq"]
                        answer_data["rarity"] = ("Обычная" if f >= .20 else "Редкая" if f >= .05 else "Эпическая" if f >= .01 else "Мифическая" if f >= .003 else "Легендарная" if f >= .0008 else "Мастер")
        return data
