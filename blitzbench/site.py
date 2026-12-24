"""Collect every scored run into docs/data.json, which the web page reads.

    python -m blitzbench.site

Only settings with a finished answer (or a recorded failure) for every scored clip are included.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict

from .build import ROOT
from .models import GEMINI, MODELS
from .report import by_level_mean, load, mean
from .timeline import LEVELS

EFFORTS = ("low", "medium", "high", "xhigh", "max")
SKIPPED = {"test-03"}      # see "Skipped and repeated clips" in the README


def both_tracks(rows: list[dict]) -> list[dict]:
    """Average each game's 2D and 3D clips into one row."""
    games = defaultdict(list)
    for r in rows:
        games[r["game"]].append(r)
    return [dict(game=g, level=p[0]["level"], **{k: mean(r[k] for r in p) for k in ("prefix", "move_match")}) for g, p in sorted(games.items())]


def interval(rows: list[dict], n: int = 4000) -> list[float]:
    """95% bootstrap interval, resampling within each level."""
    rng, groups = random.Random(0), defaultdict(list)
    for r in rows:
        groups[r["level"]].append(r["prefix"])
    out = sorted(mean(mean(rng.choices(v, k=len(v))) for v in groups.values()) for _ in range(n))
    return [round(out[int(.025 * n)], 4), round(out[int(.975 * n)], 4)]


def entry(rows: list[dict], scored: list[dict]) -> dict:
    return dict(score=round(by_level_mean(scored, "prefix"), 4), range=interval(scored), found=round(by_level_mean(scored, "move_match"), 4),
                levels=[round(mean(r["prefix"] for r in scored if r["level"] == l), 4) for l in LEVELS],
                perfect=sum(r["exact"] for r in rows), clips=len(rows), unanswered=sum(r["stop_reason"] == "max_tokens" for r in rows),
                cost=round(mean(r["cost_usd"] for r in rows), 5), tokens=round(mean(r["output_tokens"] for r in rows)), seconds=round(mean(r["seconds"] for r in rows), 1))


def main() -> None:
    want = {json.loads(l)["id"] for l in (ROOT / "data/test/clips.jsonl").open()}
    want = {c for c in want if c[:7] not in SKIPPED}
    runs = []
    for e in EFFORTS:
        by_model = defaultdict(list)
        for r in load("test", f"video-{e}"):
            if r["game"] not in SKIPPED:
                by_model[r["model"]].append(r)
        for m in [*MODELS, *GEMINI]:
            rows = by_model[m]
            if not rows:
                continue
            if {r["clip"] for r in rows} != want or len(rows) != len(want):
                print(f"left out: {m} at {e} has {len(rows)} of {len(want)} clips")
                continue
            t = {k: [r for r in rows if r["track"] == k] for k in ("2d", "3d")}
            runs.append(dict(model=m, effort=e, **{k: entry(v, v) for k, v in t.items()}, both=entry(rows, both_tracks(rows))))
    have = {(r["model"], r["effort"]) for r in runs}
    pending = [e for e in EFFORTS if any((m, e) not in have for m in MODELS if "fable" not in m)]
    shown = {r["model"] for r in runs}
    data = dict(pending=pending, levels=[v["name"].capitalize() for v in LEVELS.values()], efforts=EFFORTS, games=len(want) // 2,
                models=[dict(id=m, name=v["name"].replace("Claude ", "")) for m, v in {**MODELS, **GEMINI}.items() if m in shown], runs=runs)
    (ROOT / "docs" / "data.json").write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {len(runs)} settings")


if __name__ == "__main__":
    main()
