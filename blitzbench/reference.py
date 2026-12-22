"""A plain template-matching solver for the 2D track. No AI model is involved.

    python -m blitzbench.reference test

It knows the artwork and where the board is, then finds the legal game that best explains the
same frames the models see. It is not a competitor. It shows that the moves are really there in
the pixels, even in the dim and noisy clips.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import chess
import numpy as np
from PIL import Image

from .build import CACHE, ROOT, _node, frames_dir
from .run import load_clips
from .score import score
from .timeline import LEAD_IN, STEP, sample_times

PIECES = "KQRBNPkqrbnp"
BEAM = 24
PRICE = 11.0     # cost of adding a move, so a piece caught mid-slide is not read as two short moves


def geometry(clip: dict, i: int) -> tuple[float, float, float]:
    """Board position on screen: left, top, square size."""
    split = len(clip["boards"]) > 1
    w, h = (clip["width"] / 2, clip["height"] / 2) if split else (clip["width"], clip["height"])
    ox, oy = ((i % 2) * w, (i // 2) * h) if split else (0, 0)
    st = clip["boards"][i]["view"]["stream"]
    if st:
        return ox + st["x"], oy + st["y"], st["square"]
    s = (h - 72) / 8
    return ox + (w - 8 * s) / 2, oy + 36, s


def cut(img: np.ndarray, geo, square: int, flipped: bool) -> np.ndarray:
    x0, y0, s = geo
    f, r = chess.square_file(square), chess.square_rank(square)
    if flipped:
        f, r = 7 - f, 7 - r
    x, y, n = round(x0 + f * s), round(y0 + (7 - r) * s), int(s)
    return img[y:y + n, x:x + n]


def templates(clip: dict) -> list[dict]:
    """Draw every piece on a light and a dark square, in each board's own style and lighting."""
    fens = ["KkQqRrBb/NnPp4/8/8/8/8/8/8 w - - 0 1", "1KkQqRrB/1b1NnPp1/8/8/8/8/8/8 w - - 0 1"]
    shots = []
    for k, fen in enumerate(fens):
        boards = [{**b, "start_fen": fen, "events": [dict(b["events"][0], t0=1e6, t1=1e6 + 1)], "view": {**b["view"], "marks": [], "flips": []}} for b in clip["boards"]]
        out = CACHE / f"template-{clip['id']}-{k}.png"
        fx = {**clip.get("effects", {}), "noise": 0}
        _node([dict(clip={**clip, "boards": boards, "effects": fx}, stills=[[0, str(out)]])], f"template-{clip['id']}")
        shots.append((chess.BaseBoard(fen.split()[0]), np.asarray(Image.open(out).convert("RGB"), dtype=np.float32)))
    result = []
    for i, b in enumerate(clip["boards"]):
        t = {}
        for base, img in shots:
            for q in chess.SQUARES:
                p = base.piece_at(q)
                t.setdefault((p.symbol() if p else ".", (chess.square_file(q) + chess.square_rank(q)) % 2), cut(img, geometry(clip, i), q, b["view"]["flipped"]))
        result.append(t)
    return result


def solve_board(clip: dict, i: int, frames: list[np.ndarray], tmpl: dict) -> list[str]:
    game, geo = clip["boards"][i], geometry(clip, i)
    kinds = "." + PIECES
    costs, raw = [], []
    for t, img in zip(sample_times(clip["duration"]), frames):
        flipped = game["view"]["flipped"] != (sum(t >= x for x in game["view"]["flips"]) % 2 == 1)
        c = np.zeros((64, 13), np.float32)
        for q in chess.SQUARES:
            tile, shade = cut(img, geo, q, flipped), (chess.square_file(q) + chess.square_rank(q)) % 2
            c[q] = [np.abs(tile - tmpl[k, shade]).mean() for k in kinds]
        raw.append(c)
        costs.append(np.minimum(c - c.min(axis=1, keepdims=True), 25))   # cap, so an arrow over a square cannot dominate
    idx = {k: n for n, k in enumerate(kinds)}

    def total(b, c):
        return c[:, 0].sum() + sum(c[q, idx[p.symbol()]] - c[q, 0] for q, p in b.piece_map().items())

    def change(b, m, c):
        """How much a move changes the total, looking only at the squares it touches."""
        p, sym = b.piece_at(m.from_square), lambda q: idx[x.symbol()] if (x := b.piece_at(q)) else 0
        new = idx[chess.Piece(m.promotion or p.piece_type, p.color).symbol()]
        d = c[m.from_square, 0] - c[m.from_square, idx[p.symbol()]] + c[m.to_square, new] - c[m.to_square, sym(m.to_square)]
        if b.is_en_passant(m):
            q = chess.square(chess.square_file(m.to_square), chess.square_rank(m.from_square))
            d += c[q, 0] - c[q, sym(q)]
        elif b.is_castling(m):
            r, short = chess.square_rank(m.from_square), chess.square_file(m.to_square) == 6
            old, now = chess.square(7 if short else 0, r), chess.square(5 if short else 3, r)
            d += c[old, 0] - c[old, sym(old)] + c[now, sym(old)] - c[now, 0]
        return d

    # The frames before the first move give the starting layout. In a noisy picture one piece can look like
    # another, so keep the closest alternatives, and both sides to move, alive until the moves decide.
    first = sum(raw[:round(LEAD_IN / STEP)])
    best = first.argmin(axis=1)
    doubts = sorted((first[q, n] - first[q, best[q]], q, n) for q in chess.SQUARES for n in range(13) if n != best[q])[:5]
    beam = []
    for swap in [None, *doubts]:
        base = chess.Board(None)
        for q in chess.SQUARES:
            k = kinds[swap[2] if swap and swap[1] == q else int(best[q])]
            if k != ".":
                base.set_piece_at(q, chess.Piece.from_symbol(k))
        for turn in (chess.WHITE, chess.BLACK):
            b = base.copy()
            b.turn = turn
            b.castling_rights = sum(chess.BB_SQUARES[s] for s, k, p in [(0, 4, "RK"), (7, 4, "RK"), (56, 60, "rk"), (63, 60, "rk")]
                                    if (x := b.piece_at(s)) and (y := b.piece_at(k)) and x.symbol() + y.symbol() == p)
            beam.append((0.0, b, []))
    for c in costs:
        options = []
        for cost, b, line in beam:
            here = cost + total(b, c)
            options.append((here, b, line, ()))
            for m in b.legal_moves:
                v = here + change(b, m, c) + PRICE
                options.append((v, b, line, (m,)))
                x = b.copy(stack=False)
                x.push(m)
                options += [(v + change(x, n, c) + PRICE, b, line, (m, n)) for n in x.legal_moves]   # two moves in half a second
        options.sort(key=lambda z: z[0])
        seen, beam = set(), []
        for v, b, line, ms in options:
            x = b.copy(stack=False)
            for m in ms:
                x.push(m)
            k = (x.board_fen(), x.turn, len(line) + len(ms))
            if k not in seen:
                seen.add(k)
                beam.append((v, x, line + [m.uci() for m in ms]))
                if len(beam) == BEAM:
                    break
    return beam[0][2], beam[0][1].board_fen()


def solve(clip: dict) -> dict:
    frames = [np.asarray(Image.open(f).convert("RGB"), dtype=np.float32) for f in sorted(frames_dir(clip).glob("*.jpg"))]
    tm = templates(clip)
    answers = [dict(zip(("moves", "final_position"), solve_board(clip, i, frames, tm[i]))) for i in range(len(clip["boards"]))]
    reply = json.dumps(answers[0] if len(answers) == 1 else dict(zip("ABCD", answers)))
    return dict(clip=clip["id"], model="reference-2d", effort="none", condition="video", reply=reply)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split")
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    clips = [c for c in load_clips(a.split) if c["track"] == "2d"]
    rows = []
    with ProcessPoolExecutor(a.workers) as pool:
        for c, r in zip(clips, pool.map(solve, clips)):
            s = score(c, r["reply"])
            rows.append(r)
            print(c["id"], c["level_name"], f"{s['correct_prefix']}/{s['n_moves']}", "exact" if s["exact"] else [b["first_error"] for b in s["boards"]], flush=True)
    out = ROOT / "results" / a.split
    out.mkdir(parents=True, exist_ok=True)
    (out / "reference-2d.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


if __name__ == "__main__":
    main()
