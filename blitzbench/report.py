"""Score every saved reply and write the results tables and charts.

    python -m blitzbench.report test
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from .build import ROOT
from .models import MODELS
from .run import load_clips
from .score import score
from .timeline import LEVELS

METRICS = ("prefix", "move_match", "final_board", "exact")


def load(split: str, setting: str) -> list[dict]:
    clips, rows = {c["id"]: c for c in load_clips(split)}, []
    for f in sorted((ROOT / "results" / split / setting).glob("*.jsonl")):
        for r in map(json.loads, f.open()):
            c = clips[r["clip"]]
            rows.append({**r, **score(c, r["reply"]), "track": c["track"], "level": c["level"], "game": c["game"]})
    return rows


def complete(rows: list[dict], models) -> list[dict]:
    """Keep only games every model has finished in both tracks, so all are judged on the same clips."""
    have = defaultdict(set)
    for r in rows:
        have[r["game"]].add((r["model"], r["track"]))
    need = {(m, t) for m in models for t in ("2d", "3d")}
    return [r for r in rows if need <= have[r["game"]]]


def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def by_level_mean(rows: list[dict], key: str) -> float:
    """Average within each level first, so every level counts the same."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["level"]].append(r[key])
    return mean(mean(v) for v in groups.values())


def interval(rows: list[dict], key: str, n: int = 4000) -> tuple[float, float]:
    """95% bootstrap interval, resampling clips within each level."""
    rng, groups, out = random.Random(0), defaultdict(list), []
    for r in rows:
        groups[r["level"]].append(r[key])
    for _ in range(n):
        out.append(mean(mean(rng.choices(v, k=len(v))) for v in groups.values()))
    out.sort()
    return out[int(.025 * n)], out[int(.975 * n)]


def summary(rows: list[dict]) -> list[dict]:
    table = []
    for track in ("2d", "3d"):
        for m in MODELS:
            rs = [r for r in rows if r["model"] == m and r["track"] == track]
            if not rs:
                continue
            spent, right = sum(r["cost_usd"] for r in rs), sum(r["correct_prefix"] for r in rs)
            lo, hi = interval(rs, "prefix")
            table.append(dict(track=track, model=m, clips=len(rs), perfect=sum(r["exact"] for r in rs), **{k: round(by_level_mean(rs, k), 4) for k in METRICS}, prefix_low=round(lo, 4), prefix_high=round(hi, 4),
                              **{f"prefix_L{l}": round(mean(r["prefix"] for r in rs if r["level"] == l), 4) for l in LEVELS if any(r["level"] == l for r in rs)},
                              moves_right=right, moves_total=sum(r["n_moves"] for r in rs), cost_per_clip=round(spent / len(rs), 4),
                              cost_per_100_right=round(100 * spent / right, 4) if right else None, seconds_per_clip=round(mean(r["seconds"] for r in rs), 1),
                              output_tokens=round(mean(r["output_tokens"] for r in rs)), unreadable=sum(not r["parsed"] for r in rs)))
    return sorted(table, key=lambda t: (t["track"], -t["prefix"]))


def markdown(table: list[dict], track: str) -> str:
    head = "| Model | Score | 95% range | " + " | ".join(LEVELS[l]["name"].capitalize() for l in LEVELS) + " | Moves found | Perfect clips | Cost per clip | Cost per 100 right moves |\n|---|---:|---:|" + "---:|" * (len(LEVELS) + 4)
    rows = []
    for t in (t for t in table if t["track"] == track):
        pct = lambda x: f"{100 * x:.0f}%"
        per = "none right" if t["cost_per_100_right"] is None else f"${t['cost_per_100_right']:.2f}"
        rows.append(f"| {MODELS[t['model']]['name']} | **{100 * t['prefix']:.1f}%** | {pct(t['prefix_low'])}–{pct(t['prefix_high'])} | " + " | ".join(pct(t[f"prefix_L{l}"]) if f"prefix_L{l}" in t else "–" for l in LEVELS)
                    + f" | {pct(t['move_match'])} | {t['perfect']}/{t['clips']} | ${t['cost_per_clip']:.3f} | {per} |")
    return "\n".join([head, *rows])


BLUE, INK, MUTED = "#257de0", "#222", "#666"


def charts(table: list[dict], out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.spines.top": False, "axes.spines.right": False, "svg.fonttype": "none"})
    names = {"2d": "2D boards", "3d": "3D boards"}
    order = [m for m, _ in sorted(((m, mean(t["prefix"] for t in table if t["model"] == m)) for m in {t["model"] for t in table}), key=lambda x: x[1])]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, track in zip(axes, names):
        for y, m in enumerate(order):
            t = next(t for t in table if t["track"] == track and t["model"] == m)
            ax.barh(y, 100 * t["prefix"], color=BLUE, height=.62)
            ax.plot([100 * t["prefix_low"], 100 * t["prefix_high"]], [y, y], color="#333", lw=1.2)
            ax.text(max(100 * t["prefix_high"], 100 * t["prefix"]) + 1.5, y, f"{100 * t['prefix']:.0f}%", va="center", fontsize=10.5, color="#222")
        ax.set(xlim=(0, 112), title=names[track], xticks=[0, 25, 50, 75, 100])
        ax.set_yticks(range(len(order)), [MODELS[m]["name"].replace("Claude ", "") for m in order])
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
        ax.tick_params(length=0)
        ax.grid(axis="x", color="#e6e6e6", lw=.8)
        ax.set_axisbelow(True)
    fig.supxlabel("Moves right before the first mistake (line: 95% range)", fontsize=10.5, color="#444")
    fig.tight_layout()
    fig.savefig(out / "scores.png", dpi=170)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
    for ax, track in zip(axes, names):
        pts = [t for t in table if t["track"] == track]
        for t in pts:
            ax.scatter(t["cost_per_clip"], 100 * t["prefix"], s=80, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
        placed = []
        for t in sorted(pts, key=lambda t: -t["prefix"]):
            y = 100 * t["prefix"]
            while any(abs(y - q) < 6.5 and abs(x - t["cost_per_clip"]) < .45 * max(x, t["cost_per_clip"]) for x, q in placed):
                y -= 1
            placed.append((t["cost_per_clip"], y))
            ax.annotate(MODELS[t["model"]]["name"].replace("Claude ", ""), (t["cost_per_clip"], 100 * t["prefix"]), xytext=(t["cost_per_clip"] * 1.13, y), fontsize=10, va="center", color="#222")
        ax.set_xscale("log")
        ax.set(xlim=(.006, 5), ylim=(-4, 106), title=names[track])
        ax.set_xticks([.01, .1, 1], ["$0.01", "$0.10", "$1.00"])
        ax.minorticks_off()
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
        ax.tick_params(length=0)
        ax.grid(color="#e6e6e6", lw=.8)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Moves right before the first mistake", fontsize=10.5, color="#444")
    fig.supxlabel("Average cost per clip at public API prices (log scale)", fontsize=10.5, color="#444")
    fig.tight_layout()
    fig.savefig(out / "cost.png", dpi=170)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split")
    ap.add_argument("--effort", default="medium")
    a = ap.parse_args()
    base = ROOT / "results" / a.split
    rows = complete([r for r in load(a.split, f"video-{a.effort}") if r["model"] in MODELS], MODELS)
    if not rows:
        raise SystemExit("No game has been finished by every model yet.")
    table = summary(rows)
    games = sorted({r["game"] for r in rows})
    text = [f"Scored on {len(games)} games, each shown in 2D and 3D ({len(rows)} replies).\n"]
    for track, title in (("2d", "2D boards"), ("3d", "3D boards")):
        text += [f"### {title}\n", markdown(table, track), ""]
    controls = {}
    for cond in ("no_video", "last_frame", "shuffled"):
        rs = load(a.split, f"{cond}-{a.effort}")
        if rs:
            full = {(r["clip"], r["model"]): r for r in rows}
            both = [(r, full[r["clip"], r["model"]]) for r in rs if (r["clip"], r["model"]) in full]
            controls[cond] = {m: dict(clips=len(p), prefix=round(mean(r["prefix"] for r, _ in p), 4), with_video=round(mean(f["prefix"] for _, f in p), 4), move_match=round(mean(r["move_match"] for r, _ in p), 4))
                              for m in MODELS if (p := [x for x in both if x[0]["model"] == m])}
    if controls:
        text += ["### Checks\n", "Score with the video taken away, on the same clips. Brackets show the score with the full video on those clips.\n",
                 "| Model | No video | Last frame only | Frames shuffled |\n|---|---:|---:|---:|"]
        for m in MODELS:
            cell = lambda c: f"{100 * v['prefix']:.1f}% ({100 * v['with_video']:.0f}%)" if (v := controls.get(c, {}).get(m)) else "–"
            text.append(f"| {MODELS[m]['name']} | {cell('no_video')} | {cell('last_frame')} | {cell('shuffled')} |")
    (base / "summary.md").write_text("\n".join(text) + "\n")
    keep = ("clip", "model", "track", "level", "prefix", "correct_prefix", "n_moves", "n_predicted", "move_match", "final_board", "exact", "parsed", "input_tokens", "output_tokens", "cost_usd", "seconds")
    (base / "summary.json").write_text(json.dumps(dict(table=table, controls=controls, per_clip=[{k: r[k] for k in keep} for r in rows]), indent=1))
    charts(table, base)
    print("\n".join(text))


if __name__ == "__main__":
    main()
