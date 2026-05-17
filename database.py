import os
import psycopg2
import psycopg2.extras

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/gastronomic_scout"
)

_DDL = """
CREATE TABLE IF NOT EXISTS restaurants (
    id          SERIAL PRIMARY KEY,
    osm_id      BIGINT,
    name        TEXT NOT NULL,
    cuisine     TEXT        DEFAULT '',
    price_range TEXT        DEFAULT '',
    atmosphere  TEXT        DEFAULT '',
    description TEXT        DEFAULT '',
    address     TEXT        DEFAULT '',
    latitude    DOUBLE PRECISION DEFAULT 55.7558,
    longitude   DOUBLE PRECISION DEFAULT 37.6173,
    rating      DOUBLE PRECISION DEFAULT 0,
    tags        TEXT        DEFAULT '',
    phone       TEXT        DEFAULT '',
    website     TEXT        DEFAULT '',
    moods       TEXT        DEFAULT '',
    source      TEXT        DEFAULT 'manual'
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_restaurants_osm_id
    ON restaurants (osm_id) WHERE osm_id IS NOT NULL;
"""


def get_connection():
    return psycopg2.connect(DATABASE_URL)


def init_schema():
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(_DDL)
                for stmt in [
                    "ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS phone   TEXT DEFAULT '';",
                    "ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS website TEXT DEFAULT '';",
                    "ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS moods   TEXT DEFAULT '';",
                    "ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS osm_id  BIGINT;",
                    "ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS source  TEXT DEFAULT 'manual';",
                ]:
                    cur.execute(stmt)
    finally:
        conn.close()


def _to_dict(row: dict) -> dict:
    row["tags"] = [t.strip() for t in (row.get("tags") or "").split(",") if t.strip()]
    row["moods"] = [m.strip() for m in (row.get("moods") or "").split(",") if m.strip()]
    row["latitude"] = float(row.get("latitude") or 55.7558)
    row["longitude"] = float(row.get("longitude") or 37.6173)
    row["rating"] = float(row.get("rating") or 0)
    row["phone"] = row.get("phone") or ""
    row["website"] = row.get("website") or ""
    return row


class Database:
    def __init__(self):
        init_schema()

    def _q(self, sql, params=None, fetch="all"):
        conn = get_connection()
        try:
            with conn:
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(sql, params)
                    if fetch == "all":
                        return [_to_dict(dict(r)) for r in cur.fetchall()]
                    if fetch == "one":
                        r = cur.fetchone()
                        return _to_dict(dict(r)) if r else None
        finally:
            conn.close()

    def count(self) -> int:
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM restaurants")
                return cur.fetchone()[0]
        finally:
            conn.close()

    def osm_count(self) -> int:
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM restaurants WHERE source='osm'")
                return cur.fetchone()[0]
        finally:
            conn.close()

    def search_restaurants(self, mood_keywords: str) -> list:
        keywords = [k.strip().lower() for k in mood_keywords.replace(",", " ").split() if k.strip()]
        if not keywords:
            return []
        conds, params = [], []
        for kw in keywords:
            conds.append(
                "(LOWER(name) LIKE %s OR LOWER(cuisine) LIKE %s OR LOWER(atmosphere) LIKE %s"
                " OR LOWER(description) LIKE %s OR LOWER(tags) LIKE %s OR LOWER(moods) LIKE %s)"
            )
            params.extend([f"%{kw}%"] * 6)
        sql = f"SELECT * FROM restaurants WHERE {' OR '.join(conds)} ORDER BY rating DESC"
        return self._q(sql, params)

    def get_all_restaurants(self) -> list:
        return self._q("SELECT * FROM restaurants ORDER BY rating DESC")

    def get_restaurant_by_id(self, rid: int):
        return self._q("SELECT * FROM restaurants WHERE id=%s", (rid,), fetch="one")

    def upsert_osm(self, places: list) -> tuple[int, int]:
        ins = upd = 0
        conn = get_connection()
        try:
            with conn:
                with conn.cursor() as cur:
                    for p in places:
                        cur.execute("SELECT id FROM restaurants WHERE osm_id=%s", (p["osm_id"],))
                        if cur.fetchone():
                            cur.execute("""
                                UPDATE restaurants SET
                                    name=%s, cuisine=%s, price_range=%s, atmosphere=%s,
                                    description=%s, address=%s, latitude=%s, longitude=%s,
                                    tags=%s, phone=%s, website=%s, moods=%s, source='osm'
                                WHERE osm_id=%s
                            """, (p["name"], p["cuisine"], p["price_range"], p["atmosphere"],
                                  p["description"], p["address"], p["latitude"], p["longitude"],
                                  p["tags"], p["phone"], p["website"], p["moods"], p["osm_id"]))
                            upd += 1
                        else:
                            cur.execute("""
                                INSERT INTO restaurants
                                    (osm_id,name,cuisine,price_range,atmosphere,description,
                                     address,latitude,longitude,rating,tags,phone,website,moods,source)
                                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'osm')
                            """, (p["osm_id"], p["name"], p["cuisine"], p["price_range"],
                                  p["atmosphere"], p["description"], p["address"],
                                  p["latitude"], p["longitude"], p.get("rating", 0),
                                  p["tags"], p["phone"], p["website"], p["moods"]))
                            ins += 1
        finally:
            conn.close()
        return ins, upd

    def insert_manual_batch(self, places: list):
        conn = get_connection()
        try:
            with conn:
                with conn.cursor() as cur:
                    for p in places:
                        cur.execute(
                            "SELECT id FROM restaurants WHERE name=%s AND source='manual'",
                            (p["name"],)
                        )
                        if cur.fetchone():
                            continue
                        cur.execute("""
                            INSERT INTO restaurants
                                (name,cuisine,price_range,atmosphere,description,
                                 address,latitude,longitude,rating,tags,phone,website,moods,source)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'manual')
                        """, (p["name"], p["cuisine"], p["price_range"], p["atmosphere"],
                              p["description"], p["address"], p["latitude"], p["longitude"],
                              p.get("rating", 0), p["tags"], p.get("phone", ""),
                              p.get("website", ""), p.get("moods", "")))
        finally:
            conn.close()
