#!/usr/bin/env python3
"""从维基百科气候模板抓取各市气象站气候表，补三线城市气候数据。

模板形如 Template:唐山市气候数据，表内为 12 个月 + 全年的平均高温/低温/降水/日照。
数据期为各地气象局公布的气候平年值（多为 1971-2000 或 1991-2020，因城而异）。
湿度维基没有，留 null；海拔走 elevation API 单独补。
"""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
UA = {"User-Agent": "Mozilla/5.0 (compatible; city-inflow/1.0; data collection)"}


NUM = re.compile(r"[−-]?\d+(?:\.\d+)?")


def to_num(s: str) -> float | None:
    m = NUM.match(s.strip().replace(",", ""))  # 千位分隔符：1,211 → 1211
    return float(m.group().replace("−", "-")) if m else None


def parse_table(html: bytes) -> dict | None:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        return None

    found: dict[str, list[float]] = {}
    for tr in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
        if len(cells) < 13:
            continue
        label = cells[0]
        if "平均高温" in label:
            key = "high"
        elif "平均低温" in label:
            key = "low"
        elif "降水量" in label and "天数" not in label:  # 「平均 降水量 mm」行，「平均降水天数」不算
            key = "precip"
        elif "日照" in label:
            key = "sun"
        elif "濕度" in label or "湿度" in label:
            key = "humidity"
        else:
            continue
        if key in found:
            continue
        vals = [to_num(c) for c in cells[1:13]]  # 前 12 个月
        if all(v is not None for v in vals):
            found[key] = vals
        # 全年值（第 14 列）
        if key in ("precip", "sun", "humidity") and len(cells) > 13:
            y = to_num(cells[13])
            if y is not None:
                found[key + "_year"] = y

    if "high" not in found or "low" not in found:
        return None
    highs, lows = found["high"], found["low"]
    hot_m = max(range(12), key=lambda i: highs[i])
    cold_m = min(range(12), key=lambda i: lows[i])
    return {
        "hottest_high": round(highs[hot_m], 1),
        "hot_month": hot_m + 1,
        "coldest_low": round(lows[cold_m], 1),
        "cold_month": cold_m + 1,
        "summer_high": round(sum(highs[5:8]) / 3, 1),
        "winter_low": round((lows[11] + lows[0] + lows[1]) / 3, 1),
        "precip_mm": found.get("precip_year"),
        "sunshine_h": found.get("sun_year"),
        "humidity": found.get("humidity_year"),
        "elevation": None,  # 海拔另用 DEM 补
        "source": "wiki_met_station",
    }


def fetch_city(name: str, retries: int = 2) -> dict | None:
    page = f"Template:{name}气候数据"
    url = "https://zh.wikipedia.org/wiki/" + urllib.parse.quote(page)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as resp:
                return parse_table(resp.read())
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None


def main() -> None:
    out_path = ROOT / "data/climate.json"
    climate = json.loads(out_path.read_text(encoding="utf-8"))
    cities = climate["cities"]

    ext = json.loads((ROOT / "data/cities_ext.json").read_text(encoding="utf-8"))["cities"]
    todo = [c["name"] for c in ext if c["name"] not in cities or "hottest_high" not in cities[c["name"]]]

    ok, fail = 0, []
    for i, name in enumerate(todo, 1):
        data = fetch_city(name)
        if data:
            cities[name] = data
            ok += 1
            print(f"[{i}/{len(todo)}] {name}: 最热 {data['hot_month']}月 {data['hottest_high']}°C / "
                  f"最冷 {data['cold_month']}月 {data['coldest_low']}°C")
        else:
            fail.append(name)
            print(f"[{i}/{len(todo)}] {name}: 抓取失败")
        time.sleep(1)

    out_path.write_text(json.dumps(climate, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n成功 {ok} 城，失败 {len(fail)}: {fail}")


if __name__ == "__main__":
    main()
