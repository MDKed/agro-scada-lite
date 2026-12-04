# -*- coding: utf-8 -*-
"""Сборка статических слоёв функциональной карты из исходников офлайн-редактора полива
(«Золотая Балка»: C:\\agent_stuff\\map_editor — README.md там описывает схему данных).

Что делает:
  data/zones.js        (const ZONES_GEOJSON / ZONES_POINTS) → public/map/zones.geojson,
                                                              public/map/zones-points.geojson
  data/drawing_meta.js (const DRAWINGS — калибровки чертежей) → public/map/drawings.json
  assets/drawing.png, assets/drawing_d.png                  → public/map/*.png

Координаты — WGS84 [lon, lat] в GeoJSON; посты дашборда живут в БД (posts.lat/lon),
зоны/чертежи — статические слои подложки.

Запуск из корня репо:  python tools/map_assets.py [--src <папка map_editor>]
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_MAP = ROOT / "public" / "map"


def parse_const(text: str, name: str) -> dict:
    """const NAME = {json}; — объект читаем JSON-декодером (в файле несколько констант)."""
    m = re.search(r"const\s+%s\s*=\s*" % name, text)
    if not m:
        raise SystemExit("const %s not found" % name)
    obj, _ = json.JSONDecoder().raw_decode(text, text.index("{", m.end()))
    return obj


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=r"C:\agent_stuff\map_editor", help="папка офлайн-редактора полива")
    args = ap.parse_args()
    src = Path(args.src)
    PUBLIC_MAP.mkdir(parents=True, exist_ok=True)

    zones_js = (src / "data" / "zones.js").read_text(encoding="utf-8")
    zones = parse_const(zones_js, "ZONES_GEOJSON")
    points = parse_const(zones_js, "ZONES_POINTS")
    (PUBLIC_MAP / "zones.geojson").write_text(json.dumps(zones, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (PUBLIC_MAP / "zones-points.geojson").write_text(json.dumps(points, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    meta_js = (src / "data" / "drawing_meta.js").read_text(encoding="utf-8")
    drawings = parse_const(meta_js, "DRAWINGS")
    for key, d in drawings.items():
        name = Path(d["img"]).name
        shutil.copyfile(src / "assets" / name, PUBLIC_MAP / name)
        d["img"] = "map/" + name          # путь относительно base приложения (/dash/)
    (PUBLIC_MAP / "drawings.json").write_text(json.dumps(drawings, ensure_ascii=False, indent=1), encoding="utf-8")

    print("zones:", len(zones.get("features", [])), "| points:", len(points.get("features", [])),
          "| drawings:", ", ".join("%s %sx%s %s м/px rot %s°" % (k, v["sizePx"][0], v["sizePx"][1], v["mPerPx"], v["rotCss"]) for k, v in drawings.items()))
    print("→", PUBLIC_MAP)
    return 0


if __name__ == "__main__":
    sys.exit(main())
