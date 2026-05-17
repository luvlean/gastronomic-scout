"""
init_db.py
==========
Запустить перед стартом приложения:

    python init_db.py

Логика:
  1. Создаёт схему PostgreSQL
  2. Пробует загрузить реальные данные из OSM (три стратегии)
  3. Если OSM недоступен — вставляет 32 базовых заведения
     (только если OSM-данных в БД ещё нет)
  4. При повторном запуске — обновляет OSM-данные, не трогает ручные записи
"""

import sys
from database import Database
from osm_fetcher import fetch_osm_places
from manual_data import get_manual_places


def run(osm_limit: int = 500):
    print("=" * 55)
    print("Gastronomic Scout — инициализация БД")
    print("=" * 55)

    db = Database()
    total_before = db.count()
    osm_before = db.osm_count()
    print(f"Записей в БД: {total_before} (из них OSM: {osm_before})")

    print("\n[1/2] Загрузка из OpenStreetMap…")
    osm_places = fetch_osm_places(limit=osm_limit)

    if osm_places:
        ins, upd = db.upsert_osm(osm_places)
        print(f"      ✓ OSM: получено {len(osm_places)}, добавлено {ins}, обновлено {upd}")
    else:
        print("      ✗ OSM недоступен — все источники не ответили")

    print("\n[2/2] Базовые заведения…")
    osm_now = db.osm_count()
    if osm_now > 0:
        print(f"      В БД уже есть {osm_now} OSM-записей → базовые заведения пропускаем")
    else:
        manual = get_manual_places()
        db.insert_manual_batch(manual)
        print(f"      OSM-данных нет → вставлено {len(manual)} базовых заведений")

    total_after = db.count()
    print(f"\n{'='*55}")
    print(f"Итого в БД: {total_after} заведений")
    print("=" * 55)


if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    run(osm_limit=limit)
