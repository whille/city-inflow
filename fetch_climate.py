#!/usr/bin/env python3
"""抓取 49 城 + 省级（省会代表）近十年气温，输出 data/climate.json。

数据源：Open-Meteo Archive（ERA5 再分析），2015-2024 逐日。
指标：夏季（6-8月）日最高温均值；冬季（12/1/2月）日最低温均值。
注：ERA5 为再分析格点数据，城市热岛效应会比实测偏低 1-3°C，用于横向比较足够。
"""
import argparse
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from fetch_migration import COORDS, CITIES

API = "https://archive-api.open-meteo.com/v1/archive"
START, END = "2015-01-01", "2024-12-31"

# 不在 49 城中的省会（省级气候用省会代表）
EXTRA_CAPITALS = {
    "长春市": (125.32, 43.90),
    "太原市": (112.55, 37.87),
    "呼和浩特市": (111.75, 40.84),
    "西宁市": (101.78, 36.62),
    "银川市": (106.27, 38.47),
    "拉萨市": (91.11, 29.97),
    "海口市": (110.35, 20.02),
}

PROVINCE_CAPITAL = {
    "北京市": "北京市", "天津市": "天津市", "河北省": "石家庄市", "山西省": "太原市",
    "内蒙古自治区": "呼和浩特市", "辽宁省": "沈阳市", "吉林省": "长春市", "黑龙江省": "哈尔滨市",
    "上海市": "上海市", "江苏省": "南京市", "浙江省": "杭州市", "安徽省": "合肥市",
    "福建省": "福州市", "江西省": "南昌市", "山东省": "济南市", "河南省": "郑州市",
    "湖北省": "武汉市", "湖南省": "长沙市", "广东省": "广州市", "广西壮族自治区": "南宁市",
    "海南省": "海口市", "重庆市": "重庆市", "四川省": "成都市", "贵州省": "贵阳市",
    "云南省": "昆明市", "西藏自治区": "拉萨市", "陕西省": "西安市", "甘肃省": "兰州市",
    "青海省": "西宁市", "宁夏回族自治区": "银川市", "新疆维吾尔自治区": "乌鲁木齐市",
}


def fetch_city(name: str, lng: float, lat: float, retries: int = 3) -> dict:
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lng,
        "start_date": START, "end_date": END,
        "daily": "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,"
                 "precipitation_sum,sunshine_duration",
        "timezone": "Asia/Shanghai",
    })
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(f"{API}?{q}", timeout=90) as resp:
                data = json.loads(resp.read())
            daily = data["daily"]
            dates = daily["time"]
            tmax, tmin = daily["temperature_2m_max"], daily["temperature_2m_min"]
            summer = [v for d, v in zip(dates, tmax) if v is not None and d[5:7] in ("06", "07", "08")]
            winter = [v for d, v in zip(dates, tmin) if v is not None and d[5:7] in ("12", "01", "02")]
            if not summer or not winter:
                raise RuntimeError("empty series")
            years = len({d[:4] for d in dates})
            humidity = [v for v in daily["relative_humidity_2m_mean"] if v is not None]
            precip = sum(v for v in daily["precipitation_sum"] if v is not None)
            sun_h = sum(v for v in daily["sunshine_duration"] if v is not None) / 3600

            # 最热月 / 最冷月：按逐月均值取极值月，避免 6-8 月均值被雨季摊薄
            by_month_high, by_month_low = {}, {}
            for d, mx, mn in zip(dates, tmax, tmin):
                m = int(d[5:7])
                if mx is not None:
                    by_month_high.setdefault(m, []).append(mx)
                if mn is not None:
                    by_month_low.setdefault(m, []).append(mn)
            avg_high = {m: sum(v) / len(v) for m, v in by_month_high.items()}
            avg_low = {m: sum(v) / len(v) for m, v in by_month_low.items()}
            hot_m = max(avg_high, key=avg_high.get)
            cold_m = min(avg_low, key=avg_low.get)

            return {
                "summer_high": round(sum(summer) / len(summer), 1),
                "winter_low": round(sum(winter) / len(winter), 1),
                "hottest_high": round(avg_high[hot_m], 1),
                "hot_month": hot_m,
                "coldest_low": round(avg_low[cold_m], 1),
                "cold_month": cold_m,
                "humidity": round(sum(humidity) / len(humidity), 0) if humidity else None,
                "elevation": data.get("elevation"),
                "precip_mm": round(precip / years),
                "sunshine_h": round(sun_h / years),
                "hot_days": round(sum(1 for v in tmax if v is not None and v > 35) / years, 1),
                "cold_days": round(sum(1 for v in tmin if v is not None and v < 0) / years, 1),
                "days": len(dates),
            }
        except Exception as e:  # 网络抖动/限流重试，最终失败需抛出
            last = e
            time.sleep(15 * (attempt + 1) if "429" in str(e) else 3 * (attempt + 1))
    raise RuntimeError(f"{name} failed: {last}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/climate.json")
    ap.add_argument("--sleep", type=float, default=2.0)
    args = ap.parse_args()

    targets = [(n, *COORDS[n]) for n, _ in CITIES] + [(n, *xy) for n, xy in EXTRA_CAPITALS.items()]
    ext_path = Path(__file__).parent / "data/cities_ext.json"
    if ext_path.exists():
        ext = json.loads(ext_path.read_text(encoding="utf-8"))["cities"]
        have = {t[0] for t in targets}
        targets += [(c["name"], c["lng"], c["lat"]) for c in ext if c["name"] not in have]
    out_path = Path(args.out)
    cities: dict[str, dict] = {}
    if out_path.exists():  # 断点续跑，避免 429 后整批重来
        cities = json.loads(out_path.read_text(encoding="utf-8")).get("cities", {})
        print(f"断点续跑：已有 {len(cities)} 城")
    for i, (name, lng, lat) in enumerate(targets, 1):
        if name in cities and "humidity" in cities[name]:  # 旧版只有温度，缺湿度则重拉
            print(f"[{i}/{len(targets)}] {name}: 跳过")
            continue
        cities[name] = fetch_city(name, lng, lat)
        print(f"[{i}/{len(targets)}] {name}: 夏 {cities[name]['summer_high']}°C / 冬 {cities[name]['winter_low']}°C "
              f"/ 湿 {cities[name]['humidity']}% / 海拔 {cities[name]['elevation']}m")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"cities": cities}, ensure_ascii=False), encoding="utf-8")  # 增量落盘，429 中断不丢进度
        time.sleep(args.sleep)

    provinces = {prov: cities[cap] for prov, cap in PROVINCE_CAPITAL.items()}

    out = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "window": f"{START} ~ {END}",
        "note": "最热月 = 逐月日最高温均值取最高月（页面优先用它，回退到 summer_high）；"
                "最冷月同理取月均日最低温最低月；夏季 = 6-8 月日最高温均值；冬季 = 12/1/2 月日最低温均值；湿度 = 日均相对湿度年均值；"
                "降水/日照为年均值；hot_days = 年均 >35°C 天数，cold_days = 年均 <0°C 天数；"
                "省级用省会城市代表。来源 Open-Meteo Archive（ERA5），受城市热岛影响可能比市区实测低 1-3°C；"
                "elevation 为 ERA5 格点海拔（约 25km 分辨率），山区城市与市区实际海拔可能有偏差。",
        "cities": cities,
        "provinces": provinces,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {args.out}: 城市 {len(cities)} 个，省级 {len(provinces)} 个")


if __name__ == "__main__":
    main()
