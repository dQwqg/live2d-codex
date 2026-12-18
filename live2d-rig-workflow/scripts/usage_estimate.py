# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""用手填汇总量估算一次制作的 token 与积分。不读取账户、日志、密钥或模型。"""
import argparse
from decimal import Decimal, InvalidOperation, localcontext
import json


def check(test, reason):
    if not test:
        raise ValueError(reason)


def number(value):
    try:
        v = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("请填写数字") from None
    check(v.is_finite() and 0 <= v <= 10**18 and v.as_tuple().exponent >= -12, "期望非负有限数，最多 12 位小数")
    return v


def estimate(total_input, cached, output, rates=None, speed=1, meter=None, same_window=False):
    check(all(type(x) is int and 0 <= x <= 10**18 for x in (total_input, cached, output)),
          "输入、缓存和输出都须为非负整数")
    check(cached <= total_input, "缓存输入已包含在输入总量内，不能大于总输入")
    uncached = total_input - cached
    q = dict(totalTokens=total_input + output, inputTokens=total_input, cachedInput=cached,
             uncachedInput=uncached, outputTokens=output,
             cachedInputPercent=round(100*cached/total_input, 4) if total_input else None,
             estimatedCredits=None, observedPercentagePoints=None)
    multiplier = number(speed)
    check(multiplier > 0, "倍率须大于零")
    check(rates is not None or multiplier == 1, "缺费率时不能单独设置速度倍率")
    if rates is not None:
        check(len(rates) == 3, "需要按非缓存输入、缓存输入、输出的顺序给出每百万费率")
        with localcontext() as ctx:
            ctx.prec = 120
            prices = list(map(number, rates))
            credits = sum(x*y for x, y in zip([uncached, cached, output], prices)) * multiplier / 10**6
            q.update(estimatedCredits=format(credits, "f"), ratesPerMillion=[format(v, "f") for v in prices],
                     multiplier=format(multiplier, "f"))
    if meter is not None:
        check(same_window and len(meter) == 2, "同一额度窗口才能相减，确认后加 --same-window")
        a, b = map(number, meter)
        check(a <= b <= 100, "需填写非递减的已用百分数，重置前后请分开记录")
        q["observedPercentagePoints"] = format(b-a, "f")
    else:
        check(not same_window, "缺少 --meter 起点 终点")
    q["notice"] = "估算仅覆盖已填三类量。其他模型、生图或服务另计。账户百分点可能包含并发任务。"
    return q


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=int, required=True, help="已包含缓存的总输入")
    p.add_argument("--cached", type=int, required=True)
    p.add_argument("--output", type=int, required=True, help="总输出，已含的推理量不再叠加")
    p.add_argument("--rates", nargs=3, metavar=("INPUT", "CACHE", "OUTPUT"), help="每百万 token 的积分费率")
    p.add_argument("--speed", default="1", help="实际计费倍率，默认 1")
    p.add_argument("--meter", nargs=2, metavar=("START", "END"), help="同一窗口的已用百分数")
    p.add_argument("--same-window", action="store_true", help="已核对两条记录的窗口、重置时间和账户一致")
    a = p.parse_args()
    try:
        data = estimate(a.input, a.cached, a.output, a.rates, a.speed, a.meter, a.same_window)
    except ValueError as e:
        p.error(str(e))
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
