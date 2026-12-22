"""What each model is asked. The wording is the same for both tracks and every model."""
from __future__ import annotations

import base64
import random
from pathlib import Path

from .timeline import STEP

SYSTEM = "You watch chess games and write down the moves accurately."

TASK = """Write down every move played in {what}, in order.

About the video:
- A game may begin partway through, with either side to move first.
- A board may be shown from any side, and the view may change during the video.
- All moves are legal. When play is fast, two moves can happen between one frame and the next.
- A piece still sliding or in a hand has not finished its move.
- Coloured arrows or circles on a board are marks added by a viewer, not moves.

Write each move with its start square and end square, with a letter in front for any piece other than a pawn:
- "Ng1f3" for a knight from g1 to f3, "e2e4" or "e5d6" for pawn moves and pawn captures, "Bb5c6" for a bishop move or capture
- "O-O" or "O-O-O" for castling, "a7a8=Q" for promotion

Always give your best attempt at the whole list. Moves you leave out count as wrong, and there is no penalty for trying.

End your reply with one JSON object and nothing after it:
{form}

"moves" has one entry for each move by one side, from first to last, without move numbers. "final_position" is the piece placement field of the FEN after the last move."""

ONE = '{"moves": ["e2e4", "e7e5", "Ng1f3"], "final_position": "..."}'
FOUR = '{"A": {"moves": ["e2e4", "e7e5", "Ng1f3"], "final_position": "..."}, "B": {"moves": [...], "final_position": "..."}, "C": {...}, "D": {...}}'
LETTERS = "ABCD"


def task(clip: dict) -> str:
    split = len(clip["boards"]) > 1
    what = "each of the four separate chess games on the split screen (A top left, B top right, C bottom left, D bottom right)" if split else "this chess game"
    return TASK.replace("{what}", what).replace("{form}", FOUR if split else ONE)


INTRO = {
    "video": "These are frames from a silent video of a chess game, in order, taken every 0.5 seconds.",
    "shuffled": "These are frames from a silent video of a chess game, taken every 0.5 seconds. They have been shuffled into a random order.",
    "last_frame": "This is the last frame of a silent video of a chess game. The rest of the video is not available. Give your best guess at the full list of moves; do not decline.",
    "no_video": "There is a silent video of a chess game, but it is not available. Give your best guess at the full list of moves; do not decline.",
}
CONDITIONS = tuple(INTRO)


def content(clip: dict, frames: list[Path], condition: str = "video") -> list[dict]:
    """The user message: intro, frames with their times, then the task."""
    order = list(range(len(frames)))
    if condition == "shuffled":
        random.Random(f"shuffle-{clip['id']}").shuffle(order)
    elif condition == "last_frame":
        order = order[-1:]
    elif condition == "no_video":
        order = []
    out = [dict(type="text", text=INTRO[condition])]
    for i in order:
        if condition == "video":
            out.append(dict(type="text", text=f"{i * STEP:.1f}s"))
        data = base64.b64encode(frames[i].read_bytes()).decode()
        out.append(dict(type="image", source=dict(type="base64", media_type="image/jpeg", data=data)))
    text = task(clip)
    if condition in ("last_frame", "no_video"):  # without the video, the length is the only thing to go on
        for letter, b in zip(LETTERS, clip["boards"]):
            text += f"\n\n{f'Game {letter}' if len(clip['boards']) > 1 else 'The game'} has {len(b['events'])} moves (counting each side's move separately)."
            text += "" if b["starts_mid_game"] else " It begins from the normal starting position."
    out.append(dict(type="text", text=text))
    return out


def expected_image_tokens(clip: dict, n_images: int) -> int:
    """Claude bills one token per 28x28 pixel patch."""
    return n_images * -(-clip["width"] // 28) * -(-clip["height"] // 28)
