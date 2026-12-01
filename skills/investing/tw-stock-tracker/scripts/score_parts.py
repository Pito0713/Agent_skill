"""六維評分的各分項計分函式（純函式，只吃指標值、回傳分數）。

配分定義見 references/scoring-rubric.md；由 score.evaluate 組合，score 模組亦重新匯出這些名稱。
"""


def score_trend(close, ma5, ma20, ma60):
    """趨勢 25 分：站上月線 10 + 短中多頭 8 + 中長多頭 7。"""
    points = 0
    if ma20 and close > ma20:
        points += 10
    if ma5 and ma20 and ma5 > ma20:
        points += 8
    if ma20 and ma60 and ma20 > ma60:
        points += 7
    return points


def score_bias(bias_pct):
    """乖離 20 分：進場點核心，適度負乖離最佳、追高歸零。"""
    for threshold, points in [(-12, 8), (-8, 14), (-3, 20), (0, 17),
                              (3, 12), (8, 7), (15, 3)]:
        if bias_pct < threshold:
            return points
    return 0


def score_support(close, low60, high60):
    """支撐/壓力 15 分：貼近支撐 10 + 上檔空間 5。"""
    points = 0
    distance = (close - low60) / low60 * 100 if low60 else 999
    for threshold, value in [(5, 10), (12, 8), (25, 5), (40, 2)]:
        if distance <= threshold:
            points += value
            break
    room = (high60 - close) / close * 100 if close else 0
    for threshold, value in [(15, 5), (8, 3), (3, 1)]:
        if room >= threshold:
            points += value
            break
    return points


def score_volume(close, prev_close, volume, avg_volume):
    """量能 15 分：價量配合最佳，價漲量縮（背離）與價跌量增（賣壓）扣分。"""
    if not avg_volume:
        return 8
    ratio = volume / avg_volume
    rising = close > prev_close
    falling = close < prev_close
    if rising and ratio > 1.2:
        return 15
    if rising and ratio >= 0.8:
        return 11
    if falling and ratio < 0.8:
        return 11
    if rising:
        return 6
    if falling and ratio > 1.2:
        return 2
    return 8


def score_macd(dif, dea):
    """MACD 15 分：零軸之上金叉最強，零軸之下死叉最弱。"""
    if dif is None or dea is None:
        return 0
    if dif > dea:
        return 15 if dif > 0 else 11
    return 6 if dif > 0 else 0


def score_rsi(value):
    """RSI 10 分：中性偏低最適合進場，超買歸零。"""
    if value is None:
        return 0
    for threshold, points in [(20, 5), (30, 7), (40, 9), (60, 10), (70, 6), (80, 3)]:
        if value < threshold:
            return points
    return 0
