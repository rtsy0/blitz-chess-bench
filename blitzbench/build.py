"""Build a clip set: games, timed scripts, camera views, videos and answer keys.

    python -m blitzbench.build test        # the published set
    python -m blitzbench.build dev         # small separate set, used to tune difficulty

Every clip is made twice from the same games and timing, once per track, so 2D and 3D scores
compare like with like.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg

from . import games, timeline

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
SIZES = {"2d": (560, 560), "3d": (784, 560)}
MIN_VISIBLE, MIN_PIXELS = 0.20, 25   # how much of a moved piece must show for a frame to count as evidence
MIN_START_VISIBLE = 0.12             # share of every piece that must show in the opening shot of a mid-game clip

# One entry per clip: (level, [(first half-move shown, required feature), ...one per board])
PLANS = {
    "test": [(1, [(0, "castles")]), (1, [(0, None)]), (1, [(28, "en_passant")]), (1, [(41, None)]),
             (2, [(0, "castles")]), (2, [(0, None)]), (2, [(30, None)]), (2, [(52, "promotions")]),
             (3, [(0, "castles")]), (3, [(26, None)]), (3, [(0, None)]), (3, [(47, "promotions")]),
             (4, [(0, None), (0, "castles"), (20, None), (33, None)]), (4, [(0, None), (24, None), (0, None), (50, "promotions")]),
             (4, [(0, "castles"), (0, None), (36, None), (0, None)]), (4, [(27, None), (0, None), (22, "en_passant"), (0, "castles")])],
    "dev": [(1, [(0, None)]), (2, [(24, None)]), (3, [(0, None)]), (4, [(0, None), (30, None), (0, None), (0, None)])],
}
SEEDS = {"test": 400_000, "dev": 900_000}

PIECES = ["rhosgfx", "chessnut", "fantasy", "celtic", "totoy"]
THEMES = ["green", "brown", "blue", "purple", "slate"]
NAMES = ["quietmove", "rook_lift_88", "zugzwanger", "pawnstorm7", "longdiagonal", "tempo_thief", "backrank", "en_prise_e", "fianchetto4", "sac_the_xchg"]
SKIN = ["#c98f6b", "#8d5a3c", "#e3b591", "#5f3b28", "#d9a07a"]
SLEEVE = ["#33415c", "#7a2e2e", "#2f5d46", "#d8d3c8", "#1f1f24", "#8a6d3b"]
TABLE = ["#6b4a2f", "#8a6a48", "#3f3a36", "#5b2f22", "#a08a6c"]
ELEVATION = {1: [46, 42, 50, 44, 40], 2: [38, 34, 42, 36, 40], 3: [42, 46, 40, 44, 48], 4: [44, 50, 42, 46, 48]}
AZIMUTH = [0, 205, 335, 90, 180, 25, 270, 155]
# Levels 3 and 4 get harder from their first clip to their fourth: smaller boards, and dimmer, noisier pictures.
DISTANCE = {1: [1.15] * 4, 2: [1.75] * 4, 3: [2.1, 2.3, 2.5, 2.7], 4: [1.4, 1.55, 1.7, 1.85]}
SQUARE = {2: [34] * 4, 3: [22, 19, 17, 15], 4: [23, 20, 17, 15]}   # 2D square size in pixels inside a busier picture
EFFECTS = {3: [dict(dim=.6, noise=12), dict(dim=.55, noise=14), dict(dim=.5, noise=16), dict(dim=.45, noise=18)]}


def find_browser() -> str:
    if os.environ.get("BLITZ_CHROME"):
        return os.environ["BLITZ_CHROME"]
    hits = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))
    if not hits:
        raise SystemExit("No browser found. Run `npx playwright install chromium-headless-shell`, or set BLITZ_CHROME.")
    return hits[-1]


def views(level: int, step: int, slot: int, seed: int, duration: float) -> dict[str, dict]:
    """How each track shows one board. `step` is the clip's place within its level, `slot` varies the look."""
    r = random.Random(f"view-{seed}")
    names, marks, stream = r.sample(NAMES, 2), [], None
    skin, sleeve = r.sample(SKIN, 2), r.sample(SLEEVE, 2)
    if level in (2, 3):  # arrows and circles a streamer might draw: they say nothing about the moves
        t = 3.0
        while t < duration - 4:
            a, b = r.sample([f + n for f in "abcdefgh" for n in "12345678"], 2)
            marks.append(dict(t0=round(t, 1), t1=round(t + r.uniform(1.5, 3), 1), **({"from": a, "to": b} if r.random() < .7 else {"from": a})))
            t += r.uniform(5, 9)
    if level in (2, 3):
        q = SQUARE[level][step]
        w, left = 8 * q, r.random() < .5
        x, y = (22 if left else 560 - w - 22), r.choice([44, 560 - w - 44])
        side = [x + w + 16, 560 - 16 - (x + w + 16)] if left else [16, x - 32]
        cam_h = 160 if level == 2 else 300
        top = r.random() < .5
        stream = dict(square=q, x=x, y=y, seed=seed, hue=r.randrange(360), skin=skin[0], cam=[side[0], 16 if top else 544 - cam_h, side[1], cam_h],
                      chat=[side[0], 32 + cam_h if top else 16, side[1], 512 - cam_h])
    elif level == 4:
        q = SQUARE[4][step]
        stream = dict(square=q, x=r.randrange(28, 280 - 8 * q - 10), y=r.randrange(30, 280 - 8 * q - 24), seed=seed, hue=r.randrange(360))
    changes = []
    if level == 3:
        t = r.uniform(7, 11)
        while t < duration - 5:
            changes.append(round(t, 1))
            t += r.uniform(8, 13)
    flat = dict(theme=THEMES[(slot + level) % 5], pieces=PIECES[(slot * 2 + level) % 5], flipped=slot % 2 == 1, coords=False, highlight=False,
                clock={1: 180, 2: 60, 3: 45, 4: 90}[level], names=dict(w=names[0], b=names[1]), marks=marks, stream=stream, flips=changes)
    az, cuts = AZIMUTH[slot % 8], []
    now = az
    for t in changes:  # cut to a camera at least 60 degrees away, as a broadcast would
        now = r.choice([z for z in (0, 40, 90, 140, 180, 220, 270, 320) if 60 <= abs((z - now + 180) % 360 - 180)])
        cuts.append(dict(t=t, az=now, el=r.choice([42, 48, 54]), dist=round(DISTANCE[level][step] + r.choice([-.1, .1]), 2)))
    solid = dict(az=az, el=ELEVATION[level][slot % 5], dist=DISTANCE[level][step], fov=30, cuts=cuts, table=r.choice(TABLE), skin=dict(w=skin[0], b=skin[1]),
                 sleeve=dict(w=sleeve[0], b=sleeve[1]), leftHanded=[c for c in "wb" if r.random() < .25], shake={1: 0.3, 2: 0.4, 3: 1.0, 4: 0}[level],
                 light=[round(r.uniform(-.6, .6), 2), .9, round(r.uniform(-.5, .5), 2)], key=round(r.uniform(1.7, 2.4), 2))
    return {"2d": flat, "3d": solid}


def pick_games(split: str, only: str | None = None) -> list[dict]:
    """Choose the games for every clip. The same seeds always give the same games."""
    engine, clips = games.open_engine(), []
    try:
        for i, (level, wants) in enumerate(PLANS[split]):
            name, boards = f"{split}-{i + 1:02d}", []
            if only and name != only:
                continue
            for k, (first, need) in enumerate(wants):
                for attempt in range(900):
                    seed = SEEDS[split] + i * 10_000 + k * 1_000 + attempt
                    g = games.play(engine, seed, timeline.LEVELS[level]["plies"], first)
                    if g and (need is None or g.features[need]):
                        break
                else:
                    raise RuntimeError(f"no game with {need} found for clip {i + 1}")
                boards.append(dict(seed=seed, starts_mid_game=first > 0, features=g.features, start_fen=g.start_fen, moves=g.moves))
            clips.append(dict(game=name, level=level, step=2 if split == "dev" else sum(l == level for l, _ in PLANS[split][:i]), boards=boards))
    finally:
        engine.quit()
    return clips


def _node(jobs: list[dict], tag: str) -> None:
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"jobs-{tag}.json"
    f.write_text(json.dumps(dict(jobs=jobs, ffmpeg=imageio_ffmpeg.get_ffmpeg_exe(), chrome=find_browser())))
    r = subprocess.run(["node", str(ROOT / "render/render.mjs"), str(f)], capture_output=True, text=True)
    if r.returncode or "PAGE" in r.stderr:
        raise RuntimeError(r.stderr[-3000:])


def measure(clip: dict) -> dict[float, list]:
    """Ask the renderer how much of every piece shows in each still frame, for each board."""
    times = sorted({0.0} | {t for b in clip["boards"] for t, _ in timeline.still_samples(b["events"], clip["duration"])})
    out = CACHE / f"vis-{clip['id']}.json"
    _node([dict(clip=clip, visibility=dict(times=times, out=str(out)))], f"vis-{clip['id']}")
    return dict(zip(times, json.loads(out.read_text())))


def visible(frame: list, square: str) -> bool:
    sq = 0.0578880794
    x, z = (3.5 - "abcdefgh".index(square[0])) * sq, (int(square[1]) - 4.5) * sq
    p = min(frame, key=lambda p: (p["x"] - x) ** 2 + (p["z"] - z) ** 2)
    return p["seen"] >= max(MIN_PIXELS, MIN_VISIBLE * p["full"])


def make_pair(split: str, plan: dict) -> list[dict]:
    """Time one clip's games and place its cameras so that every move is provably recoverable in both tracks."""
    level, step, n = plan["level"], plan["step"], len(plan["boards"])
    slots = [step * n + k for k in range(n)]
    pauses, raised = [{} for _ in range(n)], [0] * n
    for _ in range(60):
        timed = [timeline.build(b["start_fen"], b["moves"], level, b["seed"], pauses[k]) for k, b in enumerate(plan["boards"])]
        duration = max(d for _, d in timed)
        if len(timeline.sample_times(duration)) > timeline.MAX_FRAMES:   # too many pauses: look from higher up instead
            raised = [up + 4 if pauses[k] else up for k, up in enumerate(raised)]
            pauses = [{} for _ in range(n)]
            continue
        looks = [views(level, step, slots[k], b["seed"], duration) for k, b in enumerate(plan["boards"])]
        pair = []
        for track, (w, h) in SIZES.items():
            boards = [dict(seed=b["seed"], starts_mid_game=b["starts_mid_game"], features=b["features"], **timed[k][0], view=looks[k][track]) for k, b in enumerate(plan["boards"])]
            c = dict(id=f"{plan['game']}-{track}", game=plan["game"], split=split, track=track, level=level, level_name=timeline.LEVELS[level]["name"],
                     width=w, height=h, fps=timeline.VIDEO_FPS, duration=duration, reach=timeline.LEVELS[level]["reach"], boards=boards)
            if level in EFFECTS:
                c.update(effects=EFFECTS[level][step], crf=33)
            pair.append(c)
        flat, solid = pair
        for k, b in enumerate(solid["boards"]):
            for shot in [b["view"], *b["view"]["cuts"]]:
                shot["el"] = min(88, shot["el"] + raised[k])
        stuck = False
        for k, b in enumerate(flat["boards"]):
            b["evidence_times"], where = timeline.evidence(b, level, duration)
            if where is not None:
                pauses[k][where], stuck = pauses[k].get(where, 0) + 0.3, True
        if stuck:
            continue
        vis = measure(solid)
        for k, b in enumerate(solid["boards"]):
            if b["starts_mid_game"] and min(p["seen"] / max(p["full"], 1) for p in vis[0.0][k]) < MIN_START_VISIBLE:
                raised[k], stuck = raised[k] + 4, True
                continue
            b["evidence_times"], where = timeline.evidence(b, level, duration, lambda t, squares: all(visible(vis[t][k], q) for q in squares))
            if where is not None:
                pauses[k][where], stuck = pauses[k].get(where, 0) + 0.3, True
        if not stuck:
            break
    else:
        raise RuntimeError(f"{plan['game']}: no timing makes every move recoverable")
    print(f"{plan['game']} level {level}: {sum(len(b['events']) for b in flat['boards'])} moves, {len(timeline.sample_times(duration))} frames, "
          f"{sum(map(len, pauses))} pauses added, cameras raised {raised}", flush=True)
    return pair


def extract_frames(video: Path, out: Path) -> int:
    """Pull the frames a model sees straight from the published video."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(video), "-vf", f"select=not(mod(n\\,{timeline.EVERY}))",
                    "-fps_mode", "passthrough", "-q:v", "2", str(out / "%04d.jpg")], check=True)
    return len(list(out.glob("*.jpg")))


def frames_dir(clip: dict) -> Path:
    d = CACHE / "frames" / clip["id"]
    want = len(timeline.sample_times(clip["duration"]))
    if len(list(d.glob("*.jpg"))) != want:
        got = extract_frames(ROOT / clip["video"], d)
        if got != want:
            raise RuntimeError(f"{clip['id']}: {got} frames, expected {want}")
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split", choices=PLANS)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = ROOT / "data" / a.split
    (out / "videos").mkdir(parents=True, exist_ok=True)
    plans = pick_games(a.split)
    print("games chosen", flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        clips = [c for pair in pool.map(lambda p: make_pair(a.split, p), plans) for c in pair]
        for c in clips:
            c["video"] = f"data/{a.split}/videos/{c['id']}.mp4"
        (out / "clips.jsonl").write_text("".join(json.dumps(c) + "\n" for c in clips))

        def render(c):
            _node([dict(clip=c, video=str(ROOT / c["video"]))], c["id"])
            frames_dir(c)
            print("rendered", c["id"], flush=True)
        list(pool.map(render, sorted(clips, key=lambda c: c["track"] == "3d")))
    print("done")


if __name__ == "__main__":
    main()
