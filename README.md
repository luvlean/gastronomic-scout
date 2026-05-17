# Gastronomic Scout

Находит кафе и рестораны Москвы по настроению.  
**Данные**: PostgreSQL + OpenStreetMap (три стратегии загрузки).

---

## Быстрый старт

### 1. Зависимости

```bash
pip install -r requirements.txt
```

### 2. PostgreSQL

```bash
# Создать БД (если нет)
createdb gastronomic_scout

# Или через psql
psql -U postgres -c "CREATE DATABASE gastronomic_scout;"
```

Задай строку подключения в переменной окружения (или в `.env`):

```bash
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/gastronomic_scout
```

### 3. Инициализация БД + загрузка данных

```bash
python init_db.py
```

Что происходит:
- Создаётся схема таблицы `restaurants`
- Запрашиваются данные из OpenStreetMap — три стратегии по очереди:
  1. **Overpass API** — несколько зеркал (overpass-api.de, private.coffee, mail.ru, kumi.systems)
  2. **Geofabrik PBF** — скачивает файл OSM и разбирает локально (нужен `osmium-tool`)
  3. **Nominatim search** — fallback, меньше объектов, но не требует ничего
- Если ни одна стратегия не дала результатов — вставляются 32 базовых заведения Москвы
- **При повторном запуске**: OSM-данные обновляются, ручные данные не трогаются
- Ручные данные вставляются **только если в БД нет OSM-записей**

### 4. Запуск приложения

```bash
python app.py
```

Открой [http://localhost:5000](http://localhost:5000)

---

## Опциональные зависимости

### osmium-tool (стратегия 2 — Geofabrik PBF)

Позволяет загружать данные без Overpass, работая с файлами OSM напрямую.

```bash
# Ubuntu / Debian
sudo apt install osmium-tool

# macOS
brew install osmium-tool
```

---

## Переменные окружения

| Переменная | По умолчанию |
|---|---|
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/gastronomic_scout` |

---

## Структура проекта

```
gastronomic-scout/
├── app.py           — Flask-приложение
├── database.py      — PostgreSQL (psycopg2)
├── init_db.py       — инициализация и обогащение БД
├── osm_fetcher.py   — загрузка данных из OSM (3 стратегии)
├── mood_engine.py   — алгоритм расстановки настроений
├── manual_data.py   — 32 базовых заведения (fallback)
├── requirements.txt
├── static/
│   ├── app.js
│   └── style.css
└── templates/
    └── index.html
```
