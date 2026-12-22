"""Generate fresh chess games that no model can have memorised.

Moves are sampled from an engine's top choices with noise, so games look like
sensible human blitz but do not follow the single most likely continuation.
That matters: a model that guesses "the obvious move" should not score well.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import chess
import chess.engine

ENGINE = "tools/stockfish"
MATE = 10_000


@dataclass
class Game:
    start_fen: str
    moves: list[str]  # UCI
    san: list[str]
    first_ply: int

    @property
    def features(self) -> dict:
        b = chess.Board(self.start_fen)
        f = dict(captures=0, castles=0, en_passant=0, promotions=0, checks=0)
        for u in self.moves:
            m = chess.Move.from_uci(u)
            f["captures"] += b.is_capture(m)
            f["castles"] += b.is_castling(m)
            f["en_passant"] += b.is_en_passant(m)
            f["promotions"] += m.promotion is not None
            b.push(m)
            f["checks"] += b.is_check()
        return {k: int(v) for k, v in f.items()}


def _choose(engine, board, rng, temp_cp, max_loss_cp, depth):
    infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=8)
    scored = [(i["pv"][0], i["score"].pov(board.turn).score(mate_score=MATE)) for i in infos if i.get("pv")]
    best = max(s for _, s in scored)
    pool = [(m, s) for m, s in scored if best - s <= max_loss_cp]
    weights = [math.exp((s - best) / temp_cp) for _, s in pool]
    return rng.choices([m for m, _ in pool], weights)[0]


def play(engine, seed: int, plies: int, first_ply: int = 0, depth: int = 8) -> Game | None:
    """Play a game and return `plies` half-moves starting at `first_ply`.

    Returns None when the game ends too early, so the caller tries another seed.
    """
    rng = random.Random(seed)
    board = chess.Board()
    engine.configure({"Clear Hash": None})
    start_fen, moves, san = None, [], []
    while len(moves) < plies:
        n = board.ply()
        if n == first_ply:
            start_fen = board.fen()
        if board.is_game_over(claim_draw=False) or board.is_repetition(3):
            return None
        opening = n < 10
        move = _choose(engine, board, rng, 90 if opening else 55, 130 if opening else 160, depth)
        if start_fen:
            moves.append(move.uci())
            san.append(board.san(move))
        board.push(move)
    return Game(start_fen, moves, san, first_ply)


def open_engine():
    e = chess.engine.SimpleEngine.popen_uci(ENGINE)
    e.configure({"Threads": 1, "Hash": 32})  # one thread keeps a fixed-depth search repeatable
    return e
