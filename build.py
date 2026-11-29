#!/usr/bin/env python3
"""把 ECharts / GeoJSON / 迁徙数据 / 存量数据内联进单文件 index.html。"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).parent
ASSETS = ROOT / "assets"
DATA = ROOT / "data"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--migration", default="data/migration.json")
    ap.add_argument("--out", default="index.html")
    args = ap.parse_args()

    template = (ROOT / "template.html").read_text(encoding="utf-8")
    echarts_js = (ASSETS / "echarts.min.js").read_text(encoding="utf-8")
    geo = json.loads((ASSETS / "china_geo.json").read_text(encoding="utf-8"))
    migration = json.loads((ROOT / args.migration).read_text(encoding="utf-8"))

    stock_file = DATA / "stock.json"
    stock = {"cities": {}}
    if stock_file.exists():
        stock = json.loads(stock_file.read_text(encoding="utf-8"))

    prov_file = DATA / "province_stock.json"
    province = {"provinces": {}}
    if prov_file.exists():
        province = json.loads(prov_file.read_text(encoding="utf-8"))

    climate_file = DATA / "climate.json"
    climate = {"cities": {}, "provinces": {}}
    if climate_file.exists():
        climate = json.loads(climate_file.read_text(encoding="utf-8"))

    ext_file = DATA / "cities_ext.json"
    ext_cities = []
    if ext_file.exists():
        ext_cities = [
            {"name": c["name"], "tier": "三线", "lng": c["lng"], "lat": c["lat"], "province": c["province"]}
            for c in json.loads(ext_file.read_text(encoding="utf-8"))["cities"]
        ]

    app = {
        "generated": migration["generated"],
        "date_range": migration["date_range"],
        "dates": migration["dates"],
        "cities": migration["cities"] + ext_cities,
        "stock": stock.get("cities", {}),
        "province": province.get("provinces", {}),
        "provinceResident": province.get("resident", {}),
        "climate": climate.get("cities", {}),
        "climateProvince": climate.get("provinces", {}),
    }

    html = (template
            .replace("/*__ECHARTS_LIB__*/", echarts_js)
            .replace("/*__GEO_DATA__*/", json.dumps(geo, ensure_ascii=False, separators=(",", ":")))
            .replace("/*__APP_DATA__*/", json.dumps(app, ensure_ascii=False, separators=(",", ":"))))

    out = ROOT / args.out
    out.write_text(html, encoding="utf-8")
    size_mb = out.stat().st_size / 1024 / 1024
    with_stock = sum(1 for v in app["stock"].values() if v.get("net_inflow_wan") is not None)
    print(f"写出 {out} ({size_mb:.2f} MB)")
    print(f"城市 {len(app['cities'])} 个，存量数据 {with_stock} 个，日期 {app['date_range'][0]} ~ {app['date_range'][1]}")


if __name__ == "__main__":
    main()
