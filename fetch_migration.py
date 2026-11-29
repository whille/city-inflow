#!/usr/bin/env python3
"""抓取百度迁徙城市迁入/迁出占比 + 城市坐标，输出 data/migration.json。

数据口径：cityrank 返回的 value = 该城市迁入(迁出)量占全国总量的百分比，
分母相同，因此 net = 迁入占比 - 迁出占比 可跨城市横向比较。
"""
import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HEADERS = {
    "Referer": "https://qianxi.baidu.com/",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
}
BASE = "https://huiyan.baidu.com/migration"

# 第一财经城市分级榜单（2024/2025 版）：一线 4 + 新一线 15 + 二线 30
TIER1 = ["上海市", "北京市", "深圳市", "广州市"]
NEW_TIER1 = ["成都市", "杭州市", "重庆市", "武汉市", "苏州市", "西安市", "南京市",
             "长沙市", "天津市", "郑州市", "东莞市", "无锡市", "宁波市", "青岛市", "合肥市"]
TIER2 = ["佛山市", "昆明市", "沈阳市", "济南市", "厦门市", "大连市", "福州市", "温州市",
         "常州市", "哈尔滨市", "石家庄市", "南昌市", "泉州市", "南宁市", "贵阳市", "金华市",
         "嘉兴市", "南通市", "徐州市", "乌鲁木齐市", "惠州市", "潍坊市", "珠海市", "烟台市",
         "临沂市", "洛阳市", "中山市", "兰州市", "台州市", "绍兴市"]
CITIES = ([(n, "一线") for n in TIER1]
          + [(n, "新一线") for n in NEW_TIER1]
          + [(n, "二线") for n in TIER2])

# 城市行政中心近似坐标 [lng, lat]，仅用于地图散点定位
COORDS = {
    "上海市": [121.47, 31.23], "北京市": [116.41, 39.90], "深圳市": [114.06, 22.55],
    "广州市": [113.26, 23.13], "成都市": [104.07, 30.57], "杭州市": [120.16, 30.27],
    "重庆市": [106.55, 29.56], "武汉市": [114.31, 30.59], "苏州市": [120.59, 31.30],
    "西安市": [108.94, 34.34], "南京市": [118.80, 32.06], "长沙市": [112.94, 28.23],
    "天津市": [117.20, 39.08], "郑州市": [113.63, 34.75], "东莞市": [113.75, 23.02],
    "无锡市": [120.31, 31.49], "宁波市": [121.55, 29.87], "青岛市": [120.38, 36.07],
    "合肥市": [117.23, 31.82], "佛山市": [113.12, 23.02], "昆明市": [102.83, 24.88],
    "沈阳市": [123.43, 41.80], "济南市": [117.12, 36.65], "厦门市": [118.09, 24.48],
    "大连市": [121.62, 38.91], "福州市": [119.30, 26.08], "温州市": [120.70, 28.00],
    "常州市": [119.97, 31.81], "哈尔滨市": [126.53, 45.80], "石家庄市": [114.51, 38.04],
    "南昌市": [115.86, 28.68], "泉州市": [118.68, 24.87], "南宁市": [108.37, 22.82],
    "贵阳市": [106.63, 26.65], "金华市": [119.65, 29.08], "嘉兴市": [120.75, 30.75],
    "南通市": [120.89, 31.98], "徐州市": [117.28, 34.26], "乌鲁木齐市": [87.62, 43.83],
    "惠州市": [114.42, 23.11], "潍坊市": [119.16, 36.71], "珠海市": [113.58, 22.27],
    "烟台市": [121.45, 37.46], "临沂市": [118.35, 35.10], "洛阳市": [112.45, 34.62],
    "中山市": [113.39, 22.52], "兰州市": [103.83, 36.06], "台州市": [121.42, 28.66],
    "绍兴市": [120.58, 30.00],
}


def fetch_jsonp(url: str, retries: int = 3) -> dict:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", "ignore")
            body = re.sub(r"^\s*\w+\((.*)\)\s*$", r"\1", raw, flags=re.S)
            data = json.loads(body)
            if data.get("errno") != 0:
                raise RuntimeError(f"errno={data.get('errno')} {data.get('errmsg')}")
            return data
        except Exception as e:  # 网络抖动重试，最终失败需向上抛出
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"fetch failed after {retries} retries: {url} -> {last_err}")


def get_lastdate() -> str:
    d = fetch_jsonp(f"{BASE}/lastdate.jsonp?dt=city")
    return d["data"]["lastdate"]


def get_cityrank(date_str: str, move_type: str) -> dict[str, float]:
    d = fetch_jsonp(f"{BASE}/cityrank.jsonp?dt=country&type={move_type}&date={date_str}")
    return {c["city_name"]: c["value"] for c in d["data"]["list"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90, help="回溯天数")
    ap.add_argument("--sleep", type=float, default=0.4, help="请求间隔秒")
    ap.add_argument("--out", default="data/migration.json")
    args = ap.parse_args()

    last = get_lastdate()
    end = datetime.strptime(last, "%Y%m%d").date()
    start = end - timedelta(days=args.days - 1)
    print(f"数据区间: {start} ~ {end} ({args.days} 天), lastdate={last}")

    names = [n for n, _ in CITIES]
    series: dict[str, dict[str, list[float | None]]] = {
        n: {"in": [], "out": [], "net": []} for n in names
    }
    dates: list[str] = []

    day = start
    while day <= end:
        ds = day.strftime("%Y%m%d")
        ins = get_cityrank(ds, "move_in")
        time.sleep(args.sleep)
        outs = get_cityrank(ds, "move_out")
        time.sleep(args.sleep)
        dates.append(day.isoformat())
        for n in names:
            i = ins.get(n)
            o = outs.get(n)
            series[n]["in"].append(i)
            series[n]["out"].append(o)
            series[n]["net"].append(round(i - o, 4) if i is not None and o is not None else None)
        print(f"  {ds}: in={len(ins)} out={len(outs)}")
        day += timedelta(days=1)

    cities = []
    for n, tier in CITIES:
        missing = sum(1 for v in series[n]["net"] if v is None)
        cities.append({
            "name": n,
            "tier": tier,
            "lng": COORDS[n][0],
            "lat": COORDS[n][1],
            "missing_days": missing,
            **series[n],
        })

    out = {"generated": datetime.now().isoformat(timespec="seconds"),
           "date_range": [dates[0], dates[-1]],
           "dates": dates,
           "cities": cities}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = Path(args.out).stat().st_size / 1024
    print(f"写出 {args.out} ({size_kb:.0f} KB), 城市数 {len(cities)}")
    for c in cities:
        if c["missing_days"]:
            print(f"  [缺失] {c['name']}: {c['missing_days']}/{len(dates)} 天未上榜")


if __name__ == "__main__":
    main()
