#!/usr/bin/env python3
"""人口净流入率 × 房价累计涨幅的相关性分析。

- 人口：data/stock.json 的 2024 年末净流入率 = 净流入 / 常住人口
- 房价：70 城新建商品住宅销售价格指数（2006-2024），每年 12 月同比连乘 = 累计涨幅
- 数据源：https://github.com/hugohe3/70cityprice（国家统计局 70 城月度指数）
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).parent
CSV_PATH = "/tmp/70city.csv"


def load_price_cum(start_year=2007, end_year=2024, min_years=15):
    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")))
    dec_yoy: dict[str, dict[int, float]] = {}
    for r in rows:
        if r["FixedBase"] != "同比" or not r["CommodityHouseIDX"]:
            continue
        if r["DATE"][5:7] != "12":
            continue
        dec_yoy.setdefault(r["CITY"], {})[int(r["DATE"][:4])] = float(r["CommodityHouseIDX"])
    out = {}
    for city, ys in dec_yoy.items():
        years = [y for y in sorted(ys) if start_year <= y <= end_year]
        if len(years) < min_years:
            continue
        p = 1.0
        for y in years:
            p *= ys[y] / 100
        out[city] = (p - 1) * 100, len(years)  # 累计涨幅 %
    return out


def pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / n
    sx = (sum((x - mx) ** 2 for x in xs) / n) ** 0.5
    sy = (sum((y - my) ** 2 for y in ys) / n) ** 0.5
    return cov / (sx * sy)


def spearman(xs, ys):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for pos, i in enumerate(order):
            r[i] = pos + 1
        return r
    return pearson(rank(xs), rank(ys))


def run_analysis(start_year: int, min_years: int, label: str, detail: bool = False):
    price = load_price_cum(start_year=start_year, min_years=min_years)
    stock = json.loads((ROOT / "data/stock.json").read_text(encoding="utf-8"))["cities"]

    # 全国基准：70 城累计涨幅的均值与中位数，用于算「相对全国的超额涨幅」
    all_cums = sorted(v[0] for v in price.values())
    national_mean = sum(all_cums) / len(all_cums)
    national_med = all_cums[len(all_cums) // 2]

    pairs = []  # (city, net_rate, abs_cum, excess_vs_mean)
    for name, s in stock.items():
        short = name.replace("市", "")
        if short not in price or not s.get("resident_wan"):
            continue
        net_rate = s["net_inflow_wan"] / s["resident_wan"] * 100
        cum, _ = price[short]
        pairs.append((short, net_rate, cum, cum - national_mean))
    pairs.sort(key=lambda p: -p[1])

    xs = [p[1] for p in pairs]
    r_abs = pearson(xs, [p[2] for p in pairs])
    r_exc = pearson(xs, [p[3] for p in pairs])
    rho_abs = spearman(xs, [p[2] for p in pairs])
    rho_exc = spearman(xs, [p[3] for p in pairs])

    print(f"=== {label} · {len(pairs)} 城 ===")
    print(f"全国 70 城累计涨幅：均值 {national_mean:+.0f}%  中位数 {national_med:+.0f}%")
    print(f"  绝对涨幅   vs 净流入率：Pearson {r_abs:+.3f}   Spearman {rho_abs:+.3f}")
    print(f"  超额涨幅   vs 净流入率：Pearson {r_exc:+.3f}   Spearman {rho_exc:+.3f}   ← 剔除全国普涨")
    hi = sorted(p[3] for p in pairs if p[1] >= 20)
    lo = sorted(p[3] for p in pairs if p[1] < 20)
    if hi:
        print(f"  净流入率 ≥20%（{len(hi)} 城）：超额涨幅中位数 {hi[len(hi)//2]:+.0f}%")
    if lo:
        print(f"  净流入率 <20%（{len(lo)} 城）：超额涨幅中位数 {lo[len(lo)//2]:+.0f}%")
    print()
    if detail:
        print(f"{'城市':<6} {'净流入率%':>8} {'绝对涨幅%':>10} {'超额涨幅%':>10}")
        for name, nr, cum, exc in pairs:
            print(f"{name:<6} {nr:>8.1f} {cum:>10.1f} {exc:>10.1f}")
        print()


def write_scatter(pairs, r, rho, title_label: str, out_path: Path, national_mean: float) -> None:
    echarts = (ROOT / "assets/echarts.min.js").read_text(encoding="utf-8")
    data = [[round(p[1], 1), round(p[3], 1), p[0], round(p[2], 1)] for p in pairs]  # x, 超额, 城市, 绝对涨幅
    xs = [d[0] for d in data]
    ys = [d[1] for d in data]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx
    line = [[round(min(xs), 1), round(slope * min(xs) + intercept, 1)],
            [round(max(xs), 1), round(slope * max(xs) + intercept, 1)]]

    html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>净流入率 × 房价涨幅</title>
<style>
  body { margin: 0; font-family: system-ui, -apple-system, "PingFang SC", sans-serif; background: #f9f9f7; }
  #c { width: 100vw; height: 100vh; }
</style></head>
<body><div id="c"></div>
<script>__ECHARTS__</script>
<script>
const DATA = __DATA__, LINE = __LINE__;
const chart = echarts.init(document.getElementById('c'));
chart.setOption({
  backgroundColor: 'transparent',
  title: {
    text: '人口净流入率 × 房价超额涨幅（__LABEL__）',
    subtext: '__N__ 城 · 超额 = 城市涨幅 − 全国 70 城均值 __NAT__% · r = __R__ · ρ = __RHO__',
    left: 'center', top: 18,
    textStyle: { fontSize: 17, color: '#0b0b0b' },
    subtextStyle: { fontSize: 12, color: '#898781' }
  },
  grid: { left: 78, right: 48, top: 96, bottom: 64 },
  tooltip: {
    backgroundColor: '#fcfcfb', borderColor: '#c3c2b7', borderWidth: 0.5,
    textStyle: { color: '#0b0b0b', fontSize: 12 },
    formatter: p => p.seriesType === 'scatter'
      ? `<b>${p.value[2]}</b><br>净流入率 ${p.value[0]}%<br>超额涨幅 ${p.value[1]}%（绝对 ${p.value[3]}%）`
      : ''
  },
  xAxis: {
    type: 'value', name: '2024 净流入率（%，净流入 ÷ 常住）',
    nameLocation: 'middle', nameGap: 34,
    nameTextStyle: { color: '#52514e', fontSize: 12 },
    axisLine: { lineStyle: { color: '#c3c2b7' } },
    axisLabel: { color: '#898781' },
    splitLine: { lineStyle: { color: '#e1e0d9', width: 0.5 } }
  },
  yAxis: {
    type: 'value', name: '相对全国均值的超额涨幅（%）',
    nameLocation: 'middle', nameGap: 52,
    nameTextStyle: { color: '#52514e', fontSize: 12 },
    axisLine: { lineStyle: { color: '#c3c2b7' } },
    axisLabel: { color: '#898781' },
    splitLine: { lineStyle: { color: '#e1e0d9', width: 0.5 } }
  },
  series: [
    {
      type: 'scatter', data: DATA, symbolSize: 11,
      itemStyle: { color: '#2a78d6', opacity: 0.85, borderColor: '#fcfcfb', borderWidth: 1 },
      label: {
        show: true, position: 'right', fontSize: 10, color: '#52514e',
        formatter: p => ['西安','重庆','温州','北京','上海','深圳','哈尔滨','泉州'].includes(p.value[2]) ? p.value[2] : ''
      }
    },
    {
      type: 'line', data: LINE, showSymbol: false, silent: true,
      lineStyle: { type: 'dashed', color: '#898781', width: 1.5 },
      markLine: {
        silent: true, symbol: 'none',
        lineStyle: { color: '#c3c2b7', width: 1, type: 'solid' },
        label: { formatter: '全国平均', color: '#898781', fontSize: 10, position: 'insideEndTop' },
        data: [{ yAxis: 0 }]
      }
    }
  ]
});
window.addEventListener('resize', () => chart.resize());
</script></body></html>"""
    html = (html.replace("__ECHARTS__", echarts)
                .replace("__DATA__", json.dumps(data, ensure_ascii=False))
                .replace("__LINE__", json.dumps(line))
                .replace("__LABEL__", title_label)
                .replace("__N__", str(len(data)))
                .replace("__R__", f"{r:+.3f}")
                .replace("__RHO__", f"{rho:+.3f}")
                .replace("__NAT__", f"{national_mean:.0f}"))
    out_path.write_text(html, encoding="utf-8")
    print(f"写出 {out_path}")


def main():
    run_analysis(2007, 15, "2007-2024 房价累计涨幅（近 19 年）")
    run_analysis(2016, 8, "2016-2024 房价累计涨幅（近 9 年）")
    run_analysis(2007, 15, "明细", detail=True)

    price = load_price_cum(start_year=2007, min_years=15)
    stock = json.loads((ROOT / "data/stock.json").read_text(encoding="utf-8"))["cities"]
    national_mean = sum(v[0] for v in price.values()) / len(price)
    pairs = []
    for name, s in stock.items():
        short = name.replace("市", "")
        if short in price and s.get("resident_wan"):
            cum = price[short][0]
            pairs.append((short, s["net_inflow_wan"] / s["resident_wan"] * 100, cum, cum - national_mean))
    xs = [p[1] for p in pairs]
    ys = [p[3] for p in pairs]
    write_scatter(pairs, pearson(xs, ys), spearman(xs, ys), "2007-2024 近 19 年",
                  ROOT / "correlation.html", national_mean)


if __name__ == "__main__":
    main()
