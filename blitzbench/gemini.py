"""Run Gemini models on a clip set through the Gemini API. Needs GEMINI_API_KEY in the environment.

    python -m blitzbench.gemini test --effort low
    python -m blitzbench.gemini test --effort high --models gemini-helium --budget 20

The models get the same frames, words and output limit as the Claude models, and no tools.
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
from .run import MAX_OUTPUT, balanced, load_clips

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:streamGenerateContent?alt=sse"


class Refused(Exception):
    """The API will not accept calls: bad key, no billing, or a used-up quota."""


def request_body(blocks: list[dict], effort: str) -> dict:
    parts = [dict(text=b["text"]) if b["type"] == "text" else dict(inlineData=dict(mimeType=b["source"]["media_type"], data=b["source"]["data"])) for b in blocks]
    return dict(systemInstruction=dict(parts=[dict(text=SYSTEM)]), contents=[dict(role="user", parts=parts)],
                generationConfig=dict(maxOutputTokens=MAX_OUTPUT, thinkingConfig=dict(thinkingLevel=effort)))


def read_stream(lines) -> dict:
    """Join a streamed reply into its text, finish reason and final token counts."""
    out = dict(reply="", stop=None, usage={}, served=set())
    for line in lines:
        if not line.startswith("data:"):
            continue
        d = json.loads(line[5:])
        if "error" in d:
            raise ConnectionError(str(d["error"].get("message"))[:200])
        out["usage"] = d.get("usageMetadata") or out["usage"]
        if d.get("modelVersion"):
            out["served"].add(d["modelVersion"])
        for c in d.get("candidates", []):
            out["stop"] = c.get("finishReason") or out["stop"]
            out["reply"] += "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
    return out


def as_row(r: dict, n_images: int) -> dict:
    """Check that every frame was counted, and turn a reply into the fields every result has."""
    u = r["usage"]
    images = sum(d.get("tokenCount", 0) for d in u.get("promptTokensDetails", []) if d.get("modality") == "IMAGE")
    if n_images and (images < 60 * n_images or images % n_images):
        raise RuntimeError(f"{images} image tokens for {n_images} frames. Frames were dropped.")
    if r["stop"] not in ("STOP", "MAX_TOKENS"):
        raise RuntimeError(f"stopped with {r['stop']}")
    cut = r["stop"] == "MAX_TOKENS"
    return dict(reply=r["reply"], stop_reason="max_tokens" if cut else "end_turn", images=n_images, input_tokens=u["promptTokenCount"], image_tokens=images,
                output_tokens=u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0), output_limit=MAX_OUTPUT)


def call(model: str, effort: str, blocks: list[dict], timeout: int = 900) -> dict:
    req = urllib.request.Request(URL.format(model), json.dumps(request_body(blocks, effort)).encode(),
                                 {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as f:   # the timeout is for silence, not for the whole reply
            return read_stream(l.decode() for l in f)
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read())["error"]["message"][:300]
        except (ValueError, KeyError):
            why = ""
        if e.code in (400, 401, 403, 404) or (e.code == 429 and "per day" in why.lower()):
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
            row = as_row(call(model, effort, blocks), n)
        except (ConnectionError, TimeoutError, urllib.error.URLError) as e:
            print(f"  {clip['id']} {model}: {e}", flush=True)
            stop.wait(min(300, 15 * 2 ** tries))
            continue
        return dict(clip=clip["id"], model=model, effort=effort, condition="video", **row, cost_usd=round(cost(model, row["input_tokens"], row["output_tokens"]), 6),
                    seconds=round(time.time() - start, 1), at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split")
    ap.add_argument("--models", nargs="+", default=list(GEMINI), choices=list(GEMINI))
    ap.add_argument("--effort", default="medium", choices=["minimal", "low", "medium", "high", "xhigh"])
    ap.add_argument("--games", nargs="+")
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--budget", type=float, default=150, help="stop once all saved Gemini answers together cost this many dollars")
    a = ap.parse_args()
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("Set GEMINI_API_KEY first.")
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
