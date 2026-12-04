# -*- coding: utf-8 -*-
"""Офлайн-кэш тайлов подложки карты для LAN-развёртывания без интернета.

Сервер дашборда (192.168.105.151) выхода в интернет не имеет — подложка «спутник»
качается этим скриптом на ПК с интернетом и складывается в public/tiles/<source>/z/x/y.jpg
(в git не коммитится — см. .gitignore), затем выкладывается на сервер вместе с dist.

Источник по умолчанию — публичный тайловый сервис Esri World Imagery (тот же, что использует
офлайн-редактор полива; атрибуция обязательна). Область — охват зон посадок + отступ.

Запуск из корня репо:
  python tools/fetch_offline_tiles.py --dry          # только посчитать тайлы
  python tools/fetch_offline_tiles.py                # скачать z12..z17
  python tools/fetch_offline_tiles.py --zmax 18 --out dist/tiles
Существующие тайлы не перекачиваются — повторный запуск докачивает только недостающие.
"""
import argparse
import json
import math
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {
    # Leaflet-шаблон; для скачивания {z}/{x}/{y} разворачиваем сами
    "esri": {
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Esri, Maxar, Earthstar Geographics",
        "ext": "jpg",
    },
}
# охват зон посадок (tools/map_assets.py → zones.geojson) + отступ
BBOX = (44.49407, 33.54601, 44.55617, 33.67406)  # lat_min, lon_min, lat_max, lon_max
# Стартовый вид карты = охват зон (+2 %), т.е. кромка выходит за охват на ~½ тайла, а на узком
# (портретном) экране — заметной полосой к северу/югу. Для низких масштабов кэш берём с запасом:
# иначе на LAN без интернета по краям стартового вида пустые тайлы (04.12: 4 из 16 на z13).
# На z15+ пользователь работает внутри охвата — хватает малого отступа (--pad).
PAD_BY_ZOOM = {12: 0.04, 13: 0.04, 14: 0.02}


def pad_for(z: int, pad: float) -> float:
    return max(pad, PAD_BY_ZOOM.get(z, 0.0))


def deg2num(lat: float, lon: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    lat_r = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n)
    return x, y


def tiles_for(z: int, bbox: tuple, pad: float) -> list[tuple[int, int, int]]:
    x0, y1 = deg2num(bbox[0] - pad, bbox[1] - pad, z)
    x1, y0 = deg2num(bbox[2] + pad, bbox[3] + pad, z)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def fetch(url: str, dest: Path, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "agro-scada-lite offline tiles (one-time small-area cache)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            if len(data) < 100:
                return "tiny(%d)" % len(data)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return "ok"
        except Exception as e:  # noqa: BLE001 — сеть
            err = str(e)[:80]
            time.sleep(1 + attempt)
    return "ERR " + err


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="esri", choices=sorted(SOURCES))
    ap.add_argument("--zmin", type=int, default=12)
    ap.add_argument("--zmax", type=int, default=17, help="макс. масштаб кэша (17 ≈ 1.2 м/px)")
    ap.add_argument("--pad", type=float, default=0.0025, help="отступ от охвата зон, градусы")
    ap.add_argument("--out", default=str(ROOT / "public" / "tiles"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    src = SOURCES[args.source]
    base = src["url"]
    out = Path(args.out) / args.source
    tiles = []
    for z in range(args.zmin, args.zmax + 1):
        tz = tiles_for(z, BBOX, pad_for(z, args.pad))
        print("z%d: %d тайлов" % (z, len(tz)))
        tiles += tz
    todo = [t for t in tiles if not (out / ("%d" % t[0]) / ("%d" % t[1]) / ("%d.%s" % (t[2], src["ext"]))).exists()]
    print("всего %d, нужно скачать %d → %s" % (len(tiles), len(todo), out))
    if args.dry:
        return 0

    stats = {"ok": 0}
    t0 = time.time()

    def work(t):
        z, x, y = t
        url = base.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
        res = fetch(url, out / ("%d" % z) / ("%d" % x) / ("%d.%s" % (y, src["ext"])))
        stats[res.split(" ")[0]] = stats.get(res.split(" ")[0], 0) + 1
        return res

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, _ in enumerate(ex.map(work, todo), 1):
            if i % 200 == 0:
                print("  %d / %d  %s  %.0f c" % (i, len(todo), stats, time.time() - t0))
    size = sum(p.stat().st_size for p in out.rglob("*." + src["ext"]))
    meta = {"source": args.source, "url": base, "attribution": src["attribution"], "bbox": list(BBOX),
            "zmin": args.zmin, "zmax": args.zmax, "tiles": len(tiles), "bytes": size, "fetched_at": time.strftime("%Y-%m-%d %H:%M")}
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print("готово:", stats, "| %.1f МБ | %.0f c" % (size / 1048576, time.time() - t0))
    return 0 if not any(k.startswith("ERR") for k in stats) else 1


if __name__ == "__main__":
    sys.exit(main())
