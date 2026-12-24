"""Run Gemini models on a clip set through OpenRouter. Needs OPENROUTER_API_KEY in the environment.

    python -m blitzbench.openrouter test --effort low
    python -m blitzbench.openrouter test --effort high --models gemini-helium --budget 20

The models get the same frames and words as the Claude models, and no tools. Every call goes to the same
Google endpoint. Costs are worked out at the standard price; `billed_usd` is what was really paid.
Safe to stop and restart: finished answers are kept and skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .build import ROOT, frames_dir
from .models import GEMINI, cost
from .prompt import SYSTEM, content
from .run import balanced, load_clips

URL = "https://openrouter.ai/api/v1/chat/completions"
PROVIDER = "google-ai-studio/flex"      # Google's half-price tier: same models, but calls may wait longer
LARGE = "google-vertex/global"            # takes requests over the 20 MB limit of the endpoint above, at the standard price
LARGE_BYTES = 19_900_000
TOKENS_PER_FRAME = 1000      # Gemini counts a little over this for each frame, so fewer means frames went missing


class Refused(Exception):
    """The API will not accept calls: bad key, or no credits left."""


def pick_provider(blocks: list[dict]) -> str:
    return LARGE if sum(len(b["source"]["data"]) for b in blocks if b["type"] == "image") > LARGE_BYTES else PROVIDER


def request_body(model: str, blocks: list[dict], effort: str) -> dict:
    parts = [dict(type="text", text=b["text"]) if b["type"] == "text" else
             dict(type="image_url", image_url=dict(url=f"data:{b['source']['media_type']};base64,{b['source']['data']}")) for b in blocks]
    return dict(model=f"google/{model}", messages=[dict(role="system", content=SYSTEM), dict(role="user", content=parts)], max_tokens=GEMINI[model]["max_output"],
                reasoning=dict(effort=effort), provider=dict(only=[pick_provider(blocks)], allow_fallbacks=False), stream=True, usage=dict(include=True))


def read_stream(lines) -> dict:
    """Join a streamed reply into its text, finish reason and final token counts."""
    out = dict(reply="", stop=None, usage={}, served="")
    for line in lines:
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        d = json.loads(line[5:])
        if d.get("error"):
            raise ConnectionError(str(d["error"].get("message"))[:200])
        out["usage"] = d.get("usage") or out["usage"]
        out["served"] = d.get("model") or out["served"]
        for c in d.get("choices", []):
            out["stop"] = c.get("finish_reason") or out["stop"]
            out["reply"] += (c.get("delta") or {}).get("content") or ""
    if not out["stop"] or not out["usage"]:
        raise ConnectionError("the reply was cut short")
    return out


def as_row(r: dict, model: str, n_images: int) -> dict:
    """Check that every frame was counted, and turn a reply into the fields every result has."""
    u = r["usage"]
    if u["prompt_tokens"] < TOKENS_PER_FRAME * n_images:
        raise RuntimeError(f"{u['prompt_tokens']} input tokens for {n_images} frames. Frames were dropped.")
    if not r["served"].startswith(f"google/{model}"):
        raise RuntimeError(f"answered by {r['served']}")
    if r["stop"] not in ("stop", "length"):
        raise RuntimeError(f"stopped with {r['stop']}")
    return dict(reply=r["reply"], stop_reason="max_tokens" if r["stop"] == "length" else "end_turn", images=n_images, input_tokens=u["prompt_tokens"],
                output_tokens=u["completion_tokens"], output_limit=GEMINI[model]["max_output"], billed_usd=u.get("cost"))


def call(model: str, effort: str, blocks: list[dict], timeout: int = 900) -> dict:
    req = urllib.request.Request(URL, json.dumps(request_body(model, blocks, effort)).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as f:   # the timeout is for silence, not for the whole reply
            return read_stream(l.decode() for l in f)
    except urllib.error.HTTPError as e:
        try:
            why = str(json.loads(e.read())["error"]["message"])[:300]
        except (ValueError, KeyError, TypeError):
            why = ""
        if e.code in (400, 401, 402, 403, 404, 413):
            raise Refused(f"{e.code} {why}") from None
        raise ConnectionError(f"{e.code} {why}") from None


def attempt(clip: dict, model: str, effort: str, stop: threading.Event) -> dict | None:
    blocks = content(clip, sorted(frames_dir(clip).glob("*.jpg")))
    n = sum(b["type"] == "image" for b in blocks)
    for tries in range(8):
        if stop.is_set():
            return None
        start = time.time()
        try:
            row = as_row(call(model, effort, blocks), model, n)
        except (ConnectionError, TimeoutError, urllib.error.URLError) as e:
            print(f"  {clip['id']} {model}: {e}", flush=True)
            stop.wait(min(300, 15 * 2 ** tries))
            continue
        return dict(clip=clip["id"], model=model, effort=effort, condition="video", provider=pick_provider(blocks), **row, cost_usd=round(cost(model, row["input_tokens"], row["output_tokens"]), 6),
                    seconds=round(time.time() - start, 1), at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split")
    ap.add_argument("--models", nargs="+", default=list(GEMINI), choices=list(GEMINI))
    ap.add_argument("--effort", default="medium", choices=["minimal", "low", "medium", "high", "xhigh"])
    ap.add_argument("--games", nargs="+")
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--budget", type=float, default=150, help="stop once all saved Gemini answers together cost this many dollars at the standard price")
    a = ap.parse_args()
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("Set OPENROUTER_API_KEY first.")
    base = ROOT / "results" / a.split
    out = base / f"video-{a.effort}"
    out.mkdir(parents=True, exist_ok=True)
    spent = sum(json.loads(l)["cost_usd"] for f in base.glob("video-*/gemini-*.jsonl") for l in f.open())
    done = {(r["clip"], r["model"]) for f in out.glob("gemini-*.jsonl") for r in map(json.loads, f.open())}
    models = [m for m in a.models if a.effort in GEMINI[m]["efforts"]]
    todo = [(c, m) for c in balanced(load_clips(a.split)) if not a.games or c["game"] in a.games for m in models if (c["id"], m) not in done]
    print(f"{len(todo)} calls to make, {len(done)} already done, ${spent:.2f} spent", flush=True)
    lock, stop, bad = threading.Lock(), threading.Event(), []

    def one(job):
        nonlocal spent
        c, m = job
        try:
            r = attempt(c, m, a.effort, stop)
        except Refused as e:
            stop.set()
            return bad.append(str(e))
        except Exception as e:
            return bad.append(f"{c['id']} {m}: {type(e).__name__} {e}")
        if r is None:
            return bad.append(f"{c['id']} {m}: not finished")
        with lock, (out / f"{m}.jsonl").open("a") as f:
            f.write(json.dumps(r) + "\n")
            spent += r["cost_usd"]
            if spent >= a.budget:
                stop.set()
        print(f"{r['clip']} {m} in={r['input_tokens']} out={r['output_tokens']} ${r['cost_usd']:.3f} {r['seconds']}s | ${spent:.2f} spent", flush=True)

    with ThreadPoolExecutor(a.parallel) as pool:
        list(pool.map(one, todo))
    print(f"finished with {len(bad)} problems", *bad, sep="\n  ")


if __name__ == "__main__":
    main()
