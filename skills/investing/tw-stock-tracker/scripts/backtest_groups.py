"""回測分組統計：分數分層、高低分組差距、同週與逐季比較。純計算，不輸出；由 backtest_report 匯入並重新匯出。"""

import statistics
from datetime import datetime

import track

MIN_GROUP = 5           # 組內樣本低於此數只標示不足，不給數字


def summarize(returns):
    """(樣本數, 上漲比例 %, 平均 %, 中位數 %)；空清單回 None。"""
    if not returns:
        return None
    up_ratio = sum(1 for value in returns if value > 0) / len(returns) * 100
    return len(returns), up_ratio, statistics.mean(returns), statistics.median(returns)


def bucket_stats(samples):
    output = []
    for low, high, label in track.BUCKETS:
        stats = summarize([r["return_pct"] for r in samples if low <= r["score"] < high])
        if stats:
            output.append((label, stats))
    return output


def score_spread(samples, bull, bear):
    """高分組（≥ bull）平均報酬 − 低分組（< bear）。任一組不足 MIN_GROUP 回 None。"""
    high = [r["return_pct"] for r in samples if r["score"] >= bull]
    low = [r["return_pct"] for r in samples if r["score"] < bear]
    if len(high) < MIN_GROUP or len(low) < MIN_GROUP:
        return None, len(high), len(low)
    return statistics.mean(high) - statistics.mean(low), len(high), len(low)


def week_of(day):
    return datetime.strptime(day, "%Y-%m-%d").isocalendar()[:2]


def same_week_spreads(samples, bull, bear):
    """[(週, 高分組平均 − 低分組平均)]，只取兩組都有樣本的週。

    同週內比較，兩組面對同一段大盤，排除「高分樣本剛好集中在多頭時期」的時點差異。
    """
    by_week = {}
    for row in samples:
        by_week.setdefault(week_of(row["as_of"]), []).append(row)
    output = []
    for week, rows in sorted(by_week.items()):
        high = [r["return_pct"] for r in rows if r["score"] >= bull]
        low = [r["return_pct"] for r in rows if r["score"] < bear]
        if high and low:
            output.append((week, statistics.mean(high) - statistics.mean(low)))
    return output


def summarize_spreads(spreads):
    """(週數, 高分組勝出週比例 %, 平均差 %)；週數不足 MIN_GROUP 回 None。"""
    if len(spreads) < MIN_GROUP:
        return None
    values = [value for _, value in spreads]
    return (len(values), sum(1 for v in values if v > 0) / len(values) * 100,
            statistics.mean(values))


def quarter_of(day):
    return "%sQ%d" % (day[:4], (int(day[5:7]) - 1) // 3 + 1)


def quarterly_spreads(samples, bull, bear):
    """逐季的同週比較摘要：[(季, summarize_spreads 結果或 None, 週數)]。"""
    by_quarter = {}
    for week, value in same_week_spreads(samples, bull, bear):
        monday = datetime.fromisocalendar(week[0], week[1], 1).strftime("%Y-%m-%d")
        by_quarter.setdefault(quarter_of(monday), []).append((week, value))
    return [(quarter, summarize_spreads(spreads), len(spreads))
            for quarter, spreads in sorted(by_quarter.items())]
