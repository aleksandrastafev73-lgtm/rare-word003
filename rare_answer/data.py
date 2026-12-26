"""Загрузка вопросов, частот и таблицы рекордов."""
import json
import random
from pathlib import Path

BASE = Path(__file__).resolve().parent


class DataStore:
    def __init__(self):
        self.questions_path = BASE / "questions.json"
        self.freq_path = BASE / "frequencies.json"
        self.scores_path = BASE / "scores.json"
        self.questions = self._load(self.questions_path, {})
        self.frequencies = self._load(self.freq_path, {})
        if not self.questions:
            self.questions = self.default_questions()
            self._save(self.questions_path, self.questions)
        if not self.frequencies:
            self.frequencies = self.default_frequencies()
            self._save(self.freq_path, self.frequencies)
        if not self.scores_path.exists():
            self._save(self.scores_path, [])

    @staticmethod
    def _load(path, default):
        try:
            with path.open("r", encoding="utf-8") as file:
                return json.load(file)
        except (OSError, json.JSONDecodeError):
            return default

    @staticmethod
    def _save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        with temp.open("w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False, indent=2)
        temp.replace(path)

    def random_question(self, used):
        used_text = {x.get("question") for x in used}
        all_questions = [q for group in self.questions.values() for q in group]
        available = [q for q in all_questions if q["text"] not in used_text]
        return dict(random.choice(available or all_questions))

    def frequency(self, category, answer):
        words = self.frequencies.get(category, {})
        key = self.normalize(answer)
        for word, freq in words.items():
            if self.normalize(word) == key:
                return float(freq)
        return None

    @staticmethod
    def normalize(value):
        return " ".join(str(value).casefold().strip().split()).strip(" .,!?:;")

    def learn(self, category, answer):
        key = self.normalize(answer)
        if not key or key in ("/skip", "/hint", "пропуск"):
            return
        words = self.frequencies.setdefault(category, {})
        existing = next((word for word in words if self.normalize(word) == key), None)
        if existing is None:
            words[answer.strip()] = 0.0001
        else:
            words[existing] = min(1.0, float(words[existing]) + 0.00001)
        self._save(self.freq_path, self.frequencies)

    def get_scores(self):
        scores = self._load(self.scores_path, [])
        return sorted(scores, key=lambda x: x.get("score", 0), reverse=True)[:50]

    def save_score(self, names, score, mode):
        scores = self._load(self.scores_path, [])
        scores.append({"players": names, "score": int(score), "mode": mode})
        scores = sorted(scores, key=lambda x: x["score"], reverse=True)[:100]
        self._save(self.scores_path, scores)

    @staticmethod
    def default_questions():
        raw = {
            "Ягоды": ["Назовите ягоду", "Какая ягода растёт в лесу?", "Назовите кислую ягоду"],
            "Планеты": ["Назовите планету Солнечной системы", "Какая планета известна кольцами?", "Назовите каменистую планету"],
            "Животные": ["Назовите дикое животное", "Какое животное живёт в Арктике?", "Назовите ночное животное"],
            "Профессии": ["Назовите необычную профессию", "Кто работает с деревом?", "Назовите профессию в медицине"],
            "Виды спорта": ["Назовите вид спорта", "Какой спорт играют с ракеткой?", "Назовите зимний вид спорта"],
            "Блюда": ["Назовите блюдо из картофеля", "Какое блюдо подают холодным?", "Назовите суп"],
            "Города": ["Назовите европейский город", "Назовите столицу", "Какой город стоит у моря?"],
            "Цветы": ["Назовите садовый цветок", "Какой цветок распускается весной?", "Назовите полевой цветок"],
            "Инструменты": ["Назовите музыкальный инструмент", "Какой инструмент имеет струны?", "Назовите духовой инструмент"],
            "Музыкальные жанры": ["Назовите музыкальный жанр", "Какой жанр связан с импровизацией?", "Назовите жанр электронной музыки"]
        }
        return {cat: [{"category": cat, "text": q} for q in qs] for cat, qs in raw.items()}

    @staticmethod
    def default_frequencies():
        return {
            "Ягоды": {"клубника": 0.45, "малина": 0.32, "черника": 0.18, "смородина": 0.12, "ежевика": 0.08, "крыжовник": 0.04, "клюква": 0.03, "брусника": 0.02, "морошка": 0.004, "княженика": 0.001, "голубика": 0.06, "облепиха": 0.015, "жимолость": 0.008, "ирга": 0.003, "калина": 0.02},
            "Планеты": {"Земля": 0.45, "Марс": 0.4, "Юпитер": 0.3, "Сатурн": 0.25, "Венера": 0.2, "Меркурий": 0.12, "Нептун": 0.08, "Уран": 0.07, "экзопланета": 0.01, "Плутон": 0.1, "Кеплер-186f": 0.001, "Проксима Центавра b": 0.002, "Титан": 0.03, "Европа": 0.04, "Церера": 0.01},
            "Животные": {"кошка": 0.5, "собака": 0.48, "лев": 0.3, "тигр": 0.28, "слон": 0.25, "волк": 0.2, "лиса": 0.18, "выдра": 0.04, "аксолотль": 0.002, "окапи": 0.001, "манул": 0.008, "нарвал": 0.006, "капибара": 0.03, "енот": 0.07, "трубкозуб": 0.001},
            "Профессии": {"врач": 0.45, "учитель": 0.4, "повар": 0.3, "пилот": 0.25, "инженер": 0.2, "пожарный": 0.18, "археолог": 0.05, "сурдопереводчик": 0.004, "энтомолог": 0.003, "реставратор": 0.01, "астроном": 0.04, "кузнец": 0.06, "океанолог": 0.005, "геодезист": 0.008, "картограф": 0.01},
            "Виды спорта": {"футбол": 0.5, "баскетбол": 0.4, "теннис": 0.3, "плавание": 0.28, "хоккей": 0.25, "волейбол": 0.2, "гольф": 0.08, "керлинг": 0.02, "сепактакрау": 0.001, "брумбол": 0.002, "сквош": 0.03, "бадминтон": 0.1, "регби": 0.12, "биатлон": 0.1, "лакросс": 0.015},
            "Блюда": {"пицца": 0.5, "борщ": 0.4, "суши": 0.35, "паста": 0.3, "пельмени": 0.25, "салат": 0.2, "рататуй": 0.04, "окрошка": 0.06, "кулебяка": 0.003, "чак-чак": 0.02, "паэлья": 0.08, "фондю": 0.03, "хаш": 0.01, "кнели": 0.001, "шакшука": 0.015},
            "Города": {"Париж": 0.5, "Лондон": 0.45, "Москва": 0.4, "Рим": 0.35, "Берлин": 0.3, "Стокгольм": 0.12, "Прага": 0.15, "Таллин": 0.04, "Любляна": 0.02, "Ушуаia": 0.001, "Тромсё": 0.01, "Кито": 0.03, "Баку": 0.08, "Порту": 0.07, "Гент": 0.02},
            "Цветы": {"роза": 0.5, "тюльпан": 0.42, "ромашка": 0.35, "подсолнух": 0.3, "пион": 0.2, "лилия": 0.18, "ирис": 0.12, "крокус": 0.05, "эдельвейс": 0.008, "прострел": 0.003, "камнеломка": 0.001, "гладиолус": 0.1, "георгин": 0.06, "настурция": 0.02, "ранункулюс": 0.01},
            "Инструменты": {"гитара": 0.5, "пианино": 0.45, "скрипка": 0.35, "барабаны": 0.3, "флейта": 0.2, "труба": 0.15, "арфа": 0.08, "гобой": 0.02, "диджериду": 0.003, "терменвокс": 0.001, "ситар": 0.01, "калимба": 0.02, "виолончель": 0.1, "мандолина": 0.03, "фагот": 0.01},
            "Музыкальные жанры": {"поп": 0.5, "рок": 0.45, "рэп": 0.4, "джаз": 0.3, "классика": 0.25, "метал": 0.2, "техно": 0.15, "регги": 0.08, "дрилл": 0.03, "фолктроника": 0.001, "нойз": 0.005, "эмбиент": 0.04, "трип-хоп": 0.02, "ска": 0.03, "барокко-поп": 0.002}
        }
