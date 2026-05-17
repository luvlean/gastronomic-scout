"""
osm_fetcher.py
==============
Получает кафе/рестораны Москвы тремя способами (по очереди):

  1. Overpass API  — несколько зеркал, пробуем по очереди
  2. Geofabrik OSM Export + osmium  — скачивает PBF и парсит локально
  3. Nominatim geocoding  — ищет по имени (fallback, даёт меньше данных)

Если ни один способ не сработал — возвращает пустой список,
и приложение покажет только ручные заведения из MANUAL_RESTAURANTS.
"""

from __future__ import annotations
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
from typing import Optional

# ─── Настройки ───────────────────────────────────────────────────────────────

MOSCOW_BBOX = (55.55, 37.32, 55.92, 37.97)  # south, west, north, east
REQUEST_TIMEOUT = 45
USER_AGENT = "gastronomic-scout/2.0 (github.com/Luvl3an/gastronomic-scout)"

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]

AMENITY_FILTER = "restaurant|cafe|fast_food|bar|pub|food_court|bakery|ice_cream"

# ─── Mood-правила (общие для всех источников) ────────────────────────────────

_MOOD_RULES: dict[str, dict] = {
    "романтика": dict(amenity=[], cuisine=["french", "italian", "seafood", "european"],
                      kw=["romantic", "candlelight", "panorama", "wine", "fine"]),
    "быстро": dict(amenity=["fast_food", "food_court"],
                   cuisine=["burger", "pizza", "sandwich", "kebab"],
                   kw=["fast", "quick", "takeaway"]),
    "тусовка": dict(amenity=["bar", "pub", "nightclub"], cuisine=[],
                    kw=["beer", "cocktail", "party", "music", "live"]),
    "семья": dict(amenity=["restaurant", "cafe", "food_court"],
                  cuisine=["russian", "georgian", "uzbek", "pizza", "italian"],
                  kw=["family", "kids", "children", "traditional"]),
    "работа": dict(amenity=["cafe", "bakery"], cuisine=["coffee", "tea"],
                   kw=["wifi", "wi-fi", "cowork", "quiet", "breakfast"]),
    "экзотика": dict(amenity=[],
                     cuisine=["japanese", "chinese", "asian", "thai", "korean",
                              "turkish", "uzbek", "georgian", "mexican", "indian", "seafood"],
                     kw=["exotic", "eastern", "sushi", "wok"]),
    "премиум": dict(amenity=[], cuisine=["french", "european", "seafood"],
                    kw=["premium", "vip", "gourmet", "fine dining", "tasting", "panorama"]),
    "уют": dict(amenity=["cafe", "bakery", "ice_cream"],
                cuisine=["coffee", "dessert", "cake"],
                kw=["cozy", "warm", "dessert", "cake", "homemade"]),
    "мясо": dict(amenity=[], cuisine=["steak", "barbecue", "grill", "american"],
                 kw=["meat", "grill", "steak", "bbq", "kebab", "shashlik"]),
    "улица": dict(amenity=["fast_food"], cuisine=["kebab", "burger", "hot_dog", "crepe"],
                  kw=["street", "outdoor", "night", "cheap"]),
    "вечеринка": dict(amenity=["bar", "pub", "nightclub"], cuisine=[],
                      kw=["cocktail", "dj", "dance", "late", "night"]),
    "дешево": dict(amenity=["fast_food", "food_court", "canteen"],
                   cuisine=["pizza", "kebab", "burger"],
                   kw=["cheap", "budget", "student", "canteen", "affordable"]),
    "история": dict(amenity=[], cuisine=["russian"],
                    kw=["historic", "soviet", "traditional", "heritage", "classic"]),
}


def infer_moods(tags: dict) -> str:
    amenity = tags.get("amenity", "").lower()
    cuisine = tags.get("cuisine", "").lower()
    desc = (tags.get("description", "") + " " + tags.get("name", "")).lower()
    matched: set[str] = set()
    for mood, r in _MOOD_RULES.items():
        if any(a in amenity for a in r["amenity"] if a):
            matched.add(mood)
        if any(c in cuisine for c in r["cuisine"] if c):
            matched.add(mood)
        if any(k in desc for k in r["kw"] if k):
            matched.add(mood)
    if tags.get("outdoor_seating") == "yes":
        matched.add("улица")
    if tags.get("wifi") in ("yes", "free") or "wifi" in desc:
        matched.add("работа")
    if tags.get("live_music") == "yes":
        matched |= {"тусовка", "вечеринка"}
    return ",".join(sorted(matched)) if matched else "семья"


def _infer_atmosphere(tags: dict) -> str:
    a = tags.get("amenity", "")
    if a in ("bar", "pub", "nightclub"):   return "неформальная"
    if a in ("fast_food", "food_court"):   return "быстрая"
    c = tags.get("cuisine", "").lower()
    if any(x in c for x in ("french", "japanese", "italian")): return "романтичная"
    if a == "cafe":                        return "уютная"
    return "семейная"


def _infer_price(tags: dict) -> str:
    lvl = str(tags.get("price_level") or tags.get("stars") or "")
    if lvl in ("1", "$"):              return "бюджетный"
    if lvl in ("3", "4", "5", "$$$", "$$$$"): return "высокий"
    return "средний"


def _normalize_element(el: dict) -> Optional[dict]:
    tags = el.get("tags", {})
    name = tags.get("name") or tags.get("name:ru") or tags.get("name:en")
    if not name:
        return None
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lon = el.get("lon") or (el.get("center") or {}).get("lon")
    if not lat or not lon:
        return None
    street = tags.get("addr:street", "")
    house = tags.get("addr:housenumber", "")
    city = tags.get("addr:city", "Москва")
    address = ", ".join(filter(None, [f"{street} {house}".strip(), city])) or "Москва"
    cuisine = tags.get("cuisine", tags.get("amenity", ""))
    phone = (tags.get("phone") or tags.get("contact:phone") or "").strip()
    website = (tags.get("website") or tags.get("contact:website") or "").strip()
    osm_tags = ",".join(filter(None, [tags.get("amenity", ""), tags.get("cuisine", "")]))
    return {
        "osm_id": el["id"],
        "name": name,
        "cuisine": cuisine,
        "price_range": _infer_price(tags),
        "atmosphere": _infer_atmosphere(tags),
        "description": tags.get("description") or f"{cuisine} · {tags.get('amenity', '')}".strip(" ·"),
        "address": address,
        "latitude": float(lat),
        "longitude": float(lon),
        "rating": float(tags.get("stars") or 0),
        "tags": osm_tags,
        "phone": phone,
        "website": website,
        "moods": infer_moods(tags),
    }


# ─── Стратегия 1: Overpass (несколько зеркал) ────────────────────────────────

def _overpass_query(limit: int) -> str:
    s, w, n, e = MOSCOW_BBOX
    return f"""
[out:json][timeout:40];
(
  node["amenity"~"^({AMENITY_FILTER})$"]({s},{w},{n},{e});
  way["amenity"~"^({AMENITY_FILTER})$"]({s},{w},{n},{e});
);
out center {limit};
"""


def _fetch_via_overpass(limit: int) -> list[dict]:
    query = _overpass_query(limit).encode()
    for mirror in OVERPASS_MIRRORS:
        try:
            print(f"[OSM] Пробую Overpass зеркало: {mirror}")
            req = urllib.request.Request(
                mirror,
                data=query,
                headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                raw = json.loads(resp.read().decode())
            elements = raw.get("elements", [])
            places = [p for el in elements if (p := _normalize_element(el))]
            print(f"[OSM] Overpass {mirror}: получено {len(places)} заведений")
            if places:
                return places
        except Exception as e:
            print(f"[OSM] Зеркало недоступно ({mirror}): {e}")
            time.sleep(1)
    return []


# ─── Стратегия 2: Geofabrik PBF + osmium-tool ────────────────────────────────

GEOFABRIK_PBF_URL = (
    "https://download.geofabrik.de/russia/central-fed-district-latest.osm.pbf"
)


def _osmium_available() -> bool:
    return shutil.which("osmium") is not None


def _fetch_via_pbf(limit: int) -> list[dict]:
    """
    Скачивает PBF Центрального округа (~200 МБ) и вырезает Москву через osmium.
    Требует: osmium-tool (apt install osmium-tool / brew install osmium-tool).
    """
    if not _osmium_available():
        print("[OSM] osmium-tool не установлен — пропускаю PBF стратегию")
        print("[OSM] Установить: sudo apt install osmium-tool  /  brew install osmium-tool")
        return []

    tmpdir = tempfile.mkdtemp(prefix="scout_osm_")
    pbf_path = os.path.join(tmpdir, "moscow.pbf")
    json_path = os.path.join(tmpdir, "moscow.json")
    s, w, n, e = MOSCOW_BBOX
    bbox_str = f"{w},{s},{e},{n}"

    try:
        print(f"[OSM] Скачиваю PBF с Geofabrik: {GEOFABRIK_PBF_URL}")
        req = urllib.request.Request(GEOFABRIK_PBF_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as resp, open(pbf_path, "wb") as f:
            shutil.copyfileobj(resp, f)
        print("[OSM] PBF скачан, извлекаю Москву…")

        subprocess.run([
            "osmium", "extract",
            "--bbox", bbox_str,
            "--output", pbf_path + ".crop.pbf",
            "--overwrite",
            pbf_path,
        ], check=True, capture_output=True)

        subprocess.run([
            "osmium", "tags-filter",
            pbf_path + ".crop.pbf",
            f"n/amenity={AMENITY_FILTER.replace('|', ',')}",
            f"w/amenity={AMENITY_FILTER.replace('|', ',')}",
            "--output", pbf_path + ".filtered.pbf",
            "--overwrite",
        ], check=True, capture_output=True)

        subprocess.run([
            "osmium", "export",
            pbf_path + ".filtered.pbf",
            "--output", json_path,
            "--output-format", "geojsonseq",
            "--overwrite",
        ], check=True, capture_output=True)

        places: list[dict] = []
        with open(json_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    feat = json.loads(line)
                    props = feat.get("properties", {})
                    coords = feat.get("geometry", {}).get("coordinates", [None, None])
                    el = {
                        "id": props.get("@id", 0),
                        "lat": coords[1],
                        "lon": coords[0],
                        "tags": {k: v for k, v in props.items() if not k.startswith("@")},
                    }
                    p = _normalize_element(el)
                    if p:
                        places.append(p)
                        if len(places) >= limit:
                            break
                except Exception:
                    continue
        print(f"[OSM] PBF: извлечено {len(places)} заведений")
        return places

    except Exception as e:
        print(f"[OSM] Ошибка PBF стратегии: {e}")
        return []
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ─── Стратегия 3: Nominatim search ───────────────────────────────────────────

NOMINATIM_BASE = "https://nominatim.openstreetmap.org"
NOMINATIM_QUERIES = [
    "restaurant Moscow", "cafe Moscow", "bar Moscow",
    "fast food Moscow", "pub Moscow", "bakery Moscow",
]


def _fetch_via_nominatim(limit: int) -> list[dict]:
    """
    Nominatim /search — даёт меньше объектов, но работает без Overpass.
    Rate-limit: 1 запрос/сек, без API-ключа.
    """
    places: list[dict] = []
    seen: set[int] = set()

    for q in NOMINATIM_QUERIES:
        if len(places) >= limit:
            break
        try:
            url = (
                f"{NOMINATIM_BASE}/search"
                f"?q={urllib.parse.quote(q)}"
                f"&format=json&addressdetails=1&extratags=1"
                f"&limit=50"
                f"&bounded=1"
                f"&viewbox={MOSCOW_BBOX[1]},{MOSCOW_BBOX[2]},{MOSCOW_BBOX[3]},{MOSCOW_BBOX[0]}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                items = json.loads(resp.read().decode())

            for item in items:
                osm_id = int(item.get("osm_id") or 0)
                if osm_id in seen:
                    continue
                seen.add(osm_id)
                tags = {
                    "name": item.get("display_name", "").split(",")[0],
                    "amenity": item.get("type", ""),
                    "cuisine": item.get("extratags", {}).get("cuisine", ""),
                    "phone": item.get("extratags", {}).get("phone", ""),
                    "website": item.get("extratags", {}).get("website", ""),
                    "addr:street": item.get("address", {}).get("road", ""),
                    "addr:housenumber": item.get("address", {}).get("house_number", ""),
                    "addr:city": item.get("address", {}).get("city", "Москва"),
                }
                el = {
                    "id": osm_id,
                    "lat": float(item.get("lat", 0)),
                    "lon": float(item.get("lon", 0)),
                    "tags": tags,
                }
                p = _normalize_element(el)
                if p:
                    places.append(p)
            time.sleep(1.1)
        except Exception as e:
            print(f"[Nominatim] Ошибка ({q}): {e}")

    print(f"[Nominatim] Получено {len(places)} заведений")
    return places


# ─── Публичный интерфейс ──────────────────────────────────────────────────────

def fetch_osm_places(limit: int = 500) -> list[dict]:
    """
    Пробует все стратегии по порядку, возвращает первый успешный результат.
    Если все стратегии не дали данных — возвращает [].
    """
    places = _fetch_via_overpass(limit)
    if places:
        return places

    places = _fetch_via_pbf(limit)
    if places:
        return places

    places = _fetch_via_nominatim(limit)
    return places


import urllib.parse  # noqa: E402  (после определений, чтобы не ломать структуру)
