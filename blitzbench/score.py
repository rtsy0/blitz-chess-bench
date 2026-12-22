"""Score a model's reply against the answer key."""
from __future__ import annotations

import json
import re

import chess


def _close(text: str):
    """Read JSON that is complete except for up to two closing brackets at the very end."""
    for end in ("}", "}}"):
        try:
            return json.loads(text.rstrip().removesuffix("```").rstrip() + end)
        except ValueError:
            continue
    return None


def parse_reply(text: str, boards: int = 1) -> dict | None:
    """The last JSON object in the reply that answers the question: a "moves" list, or one entry per board."""
    wanted = (lambda o: isinstance(o.get("moves"), list)) if boards == 1 else (lambda o: isinstance(o.get("A"), dict))
    dec, found = json.JSONDecoder(), None
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = dec.raw_decode(text[m.start():])
        except ValueError:
            obj = _close(text[m.start():])
        if isinstance(obj, dict) and wanted(obj):
            found = obj
    return found


def clean(move) -> str:
    """Normalise harmless notation differences: move numbers, check marks, 0-0, e8Q, stray symbols."""
    s = re.sub(r"^\s*\d+\s*\.+\s*", "", str(move)).strip()
    s = re.sub(r"\s*e\.?p\.?$", "", s)
    s = re.sub(r"[+#!?]+$", "", s).replace("0", "O") if re.match(r"^[0O]-[0O]", s) else re.sub(r"[+#!?]+$", "", s)
    s = re.sub(r"^((?:[a-h][27][x-]?|[a-h]x)?[a-h][18])=?\(?([QRBNqrbn])\)?$", lambda m: f"{m[1]}={m[2].upper()}", s)
    return s


def read_move(board: chess.Board, move) -> chess.Move | None:
    """Turn one written move into a legal move, or None. Coordinate notation such as e2e4 is accepted too."""
    s = clean(move)
    if re.match(r"^Ke[18]-?[cg][18]$", s) and board.piece_type_at(chess.parse_square(s[1:3])) == chess.KING:
        s = s[1:]      # castling written as a king move
    for parse in (board.parse_san, lambda x: board.parse_uci(x.replace("-", "").lower())):
        try:
            m = parse(s)
            return m if m else None
        except ValueError:
            continue
    return None


WRITTEN = re.compile(r"^([KQRBN])?([a-h])?([1-8])?[x-]?([a-h][1-8])(?:=([QRBN]))?$")


def _written(move) -> tuple | None:
    """Split a written move into (piece, start file, start rank, end square, promotion) without needing the board."""
    s = clean(move)
    if re.match(r"^O-O(-O)?$", s):
        return (s,)
    m = WRITTEN.match(s)
    if not m:
        return None
    # A full start square names the piece by itself, so "g1f3" is as good as "Ng1f3".
    piece = m[1] or (None if m[2] and m[3] else "P")
    return piece, m[2], m[3], m[4], m[5]


def _same(key: dict, got: tuple | None) -> bool:
    """Does a written move agree with a key move, on everything it states?"""
    if got is None:
        return False
    if len(got) == 1:
        return bool(key.get("rook")) and got[0] == ("O-O" if key["to"][0] == "g" else "O-O-O")
    piece, file, rank, to, promo = got
    return (piece in (None, key["piece"].upper()) and to == key["to"] and file in (None, key["frm"][0]) and rank in (None, key["frm"][1])
            and (promo or "").lower() == key.get("promotion", ""))


def _edit_distance(a: list, b: list, same) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (not same(x, y)))
    return row[-1]


def _placement(fen) -> dict | None:
    try:
        return chess.BaseBoard(str(fen).split()[0]).piece_map()
    except (ValueError, IndexError):
        return None


def score_board(game: dict, ans) -> dict:
    """Compare one written game with its key."""
    key = [e["uci"] for e in game["events"]]
    out = dict(parsed=False, correct_prefix=0, n_moves=len(key), prefix=0.0, exact=False, move_match=0.0, n_predicted=0,
               final_board=0.0, final_exact=False, first_error=None)
    if not isinstance(ans, dict) or not isinstance(ans.get("moves"), list):
        return out
    pred = ans["moves"]
    board, n = chess.Board(game["start_fen"]), 0
    for want, got in zip(key, pred):
        m = read_move(board, got)
        if m is None or m.uci() != want:
            out["first_error"] = dict(index=n, wanted=board.san(chess.Move.from_uci(want)), got=str(got)[:20])
            break
        board.push(m)
        n += 1
    written = [_written(m) for m in pred]
    out.update(parsed=True, correct_prefix=n, prefix=n / len(key), n_predicted=len(pred), exact=n == len(key) == len(pred),
               move_match=1 - _edit_distance(game["events"], written, _same) / max(len(key), len(pred)))
    want, got = _placement(game["final_fen"]), _placement(ans.get("final_position"))
    if got is not None:
        # Share of occupied squares right; empty squares do not count, or a blank board would score well.
        squares = want.keys() | got.keys()
        out["final_board"] = sum(want.get(s) == got.get(s) for s in squares) / len(squares) if squares else 0.0
        out["final_exact"] = want == got
    return out


def score(clip: dict, text: str) -> dict:
    """Score a reply. On a split screen each figure is the average over the four games, except that `exact` needs all four."""
    n = len(clip["boards"])
    ans = parse_reply(text, n)
    each = [score_board(b, ans if n == 1 else (ans or {}).get("ABCD"[i])) for i, b in enumerate(clip["boards"])]
    out = {k: sum(e[k] for e in each) / n for k in ("prefix", "move_match", "final_board")}
    out.update({k: all(e[k] for e in each) for k in ("exact", "final_exact")}, parsed=ans is not None,
               correct_prefix=sum(e["correct_prefix"] for e in each), n_moves=sum(e["n_moves"] for e in each),
               n_predicted=sum(e["n_predicted"] for e in each), boards=each)
    return out
