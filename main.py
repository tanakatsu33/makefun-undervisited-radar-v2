"""Deterministic, trend-based forecasts for Undervisited Radar."""

import json
import math
import sys
from pathlib import Path
from statistics import median


def clamp(value, low, high):
    return max(low, min(high, value))


def mean(values):
    return sum(values) / len(values)


def platform_drift(games):
    """Use robust weekly ratios, favoring the longer-lived platform cohort."""
    established = []
    others = []
    for game in games:
        daily = game.get("daily_visits", [])
        if len(daily) < 6:
            continue
        half = len(daily) // 2
        before = mean(daily[:half])
        after = mean(daily[-half:])
        if before < 20:
            continue
        change = math.log((after + 5) / (before + 5)) / half
        others.append(change)
        if game.get("visits", 0) >= 25000 and game.get("days_since_release", 14) >= 14:
            established.append(change)
    cohort = established if len(established) >= 12 else others
    return clamp(median(cohort) if cohort else 0.0, -0.06, 0.06)


def forecast(game, drift):
    visits = game["visits"]
    daily = [max(0, x) for x in game.get("daily_visits", [])]
    age = max(1, game.get("days_since_release", len(daily)))
    daily = daily[-min(age, 14):]
    if not daily or max(daily) == 0:
        return 0.0

    # A sudden multi-fold jump after a stable history is promotion noise,
    # not evidence that the underlying growth rate changed permanently.
    for i in range(3, len(daily)):
        previous = daily[max(0, i - 5):i]
        if daily[i] > 3.5 * max(median(previous), 10) and daily[i] > 2.5 * max(daily[i - 1], 10):
            daily = daily[:i]
            break

    # Winsorize isolated peaks before fitting, without clipping sustained rises.
    clean = list(daily)
    for i in range(1, len(daily) - 1):
        neighbors = max(daily[i - 1], daily[i + 1], 5)
        clean[i] = min(daily[i], 2.5 * neighbors)
    logs = [math.log(x + 10) for x in clean]
    weights = [math.exp((i - len(clean) + 1) / 5.0) for i in range(len(clean))]
    weight_sum = sum(weights)
    center = sum(i * w for i, w in enumerate(weights)) / weight_sum
    level = sum(y * w for y, w in zip(logs, weights)) / weight_sum
    variance = sum(w * (i - center) ** 2 for i, w in enumerate(weights))
    slope = sum(w * (i - center) * (y - level)
                for i, (y, w) in enumerate(zip(logs, weights))) / max(variance, 0.001)
    slope = clamp(slope, -0.25, 0.25)
    fitted = max(0, math.exp(level + slope * (len(clean) - 1 - center)) - 10)
    recent = mean(clean[-min(3, len(clean)):])
    baseline = 0.55 * fitted + 0.45 * recent

    favorite_rate = game.get("favorites", 0) / max(visits, 1)
    session = game.get("avg_session_min", 0)
    staying = clamp((max(favorite_rate, 0.002) / 0.045) ** 0.35
                    * (max(session, 1) / 9.0) ** 0.45, 0.4, 1.8)
    # Better engagement extends the growth horizon, rather than inventing visits.
    platform_horizon = 32 + (950 if drift < 0 else 100) * drift
    persistence = clamp(platform_horizon * staying, 4, 45)
    growth = slope - drift
    # Short launch histories cannot identify a trend reliably. Shrink toward
    # a modest launch-growth prior, instead of assuming one observed day is flat.
    reliability = min(1.0, max(0, len(clean) - 1) / 6.0)
    if age <= 7:
        prior = clamp(0.075 + 3 * drift, 0.01, 0.14)
        growth = reliability * growth + (1 - reliability) * prior
    else:
        growth *= reliability

    peak = max(daily)
    peak_index = daily.index(peak)
    faded_spike = peak_index < len(daily) - 2 and recent < 0.55 * peak
    penalty = 1.0
    if faded_spike:
        penalty *= clamp(recent / max(0.55 * peak, 1), 0.4, 1.0)
        growth = min(growth, 0.0)
    if age <= 21 and slope < -0.025:
        penalty *= 0.75
        persistence *= 0.7

    future = 0.0
    for day in range(1, 31):
        # Integrate a decaying excess-growth rate over the forecast horizon.
        horizon = persistence * (1 - math.exp(-day / persistence))
        exponent = drift * day + growth * horizon
        future += baseline * math.exp(clamp(exponent, -12, 8))
    # A few launch days provide much weaker evidence than two weeks of growth.
    # Use a conservative projection for selection, especially on weak platforms.
    if age < 7:
        penalty *= 0.35 + 0.65 * age / 7
    return visits + future * penalty


def rank_snapshot(snapshot):
    games = snapshot.get("games", [])
    drift = platform_drift(games)
    # Weak platform weeks demand substantially stronger evidence.
    threshold = 100000 * clamp(1.08 - 3 * drift, 1.02, 1.25)
    candidates = []
    for game in games:
        if game["visits"] >= 25000:
            continue
        total = forecast(game, drift)
        if total >= threshold:
            candidates.append((total, game["id"]))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [game_id for _, game_id in candidates[:10]]


def main():
    input_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/input")
    output_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(input_dir.glob("*.in")):
        snapshot = json.loads(source.read_text(encoding="utf-8-sig"))
        answer = {"ranked": rank_snapshot(snapshot)}
        destination = output_dir / (source.stem + ".out")
        destination.write_text(json.dumps(answer, separators=(",", ":")) + "\n",
                               encoding="utf-8")


if __name__ == "__main__":
    main()
