"""Where are our viewers from? Checks the Tier-1 share (US, UK, Canada, Australia) that BOXABL needs (40%+).

Sends a short report to Telegram. Runs at the end of every Find clips run; also: python -m jobs.audience
"""
from datetime import date, timedelta

from ce import telegram as tg
from ce.composio_client import run

T1 = {"US", "GB", "CA", "AU"}
NEED = 40


def youtube_countries(days: int = 7) -> dict:
    end = date.today()
    data = run("YOUTUBE_QUERY_ANALYTICS", {
        "ids": "channel==MINE", "startDate": (end - timedelta(days=days)).isoformat(), "endDate": end.isoformat(),
        "dimensions": "country", "metrics": "views", "sort": "-views", "maxResults": 50})
    rows = (data.get("data") or data).get("rows") or []
    return {r[0]: int(r[1]) for r in rows}


def instagram_countries() -> dict:
    data = run("INSTAGRAM_GET_USER_INSIGHTS", {
        "metric": ["reached_audience_demographics"], "period": "lifetime", "timeframe": "this_week",
        "metric_type": "total_value", "breakdown": "country"})
    out = {}

    def walk(o):
        if isinstance(o, dict):
            if "dimension_values" in o and "value" in o and o["dimension_values"]:
                out[o["dimension_values"][0]] = out.get(o["dimension_values"][0], 0) + int(o["value"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    return out


def line(name: str, counts: dict) -> str:
    total = sum(counts.values())
    if not total:
        return f"• {name}: no viewer data yet (YouTube needs a day or two after posting; Instagram needs enough reach)"
    t1 = sum(v for k, v in counts.items() if k in T1)
    pct = round(100 * t1 / total)
    top = ", ".join(f"{k} {round(100 * v / total)}%" for k, v in sorted(counts.items(), key=lambda x: -x[1])[:5])
    verdict = "✅ OK for BOXABL" if pct >= NEED else f"⚠️ below the {NEED}% BOXABL needs"
    return f"• {name}: <b>{pct}%</b> from US/UK/CA/AU — {verdict}\n   Top: {top}"


def main() -> None:
    parts = []
    for name, fn in (("YouTube (last 7 days)", youtube_countries), ("Instagram (this week)", instagram_countries)):
        try:
            parts.append(line(name, fn()))
        except Exception as e:
            parts.append(f"• {name}: couldn't read stats ({tg.esc(str(e))[:150]})")
    msg = "🌎 <b>Where viewers are from</b>\n" + "\n".join(parts)
    print(msg)
    tg.send(msg)


if __name__ == "__main__":
    main()
