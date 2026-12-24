"""Run models on a clip set through the Claude Code command line.

    python -m blitzbench.run test                              # every model, every clip
    python -m blitzbench.run test --condition no_video
    python -m blitzbench.run dev --models claude-haiku-5-5

Safe to stop and restart: finished answers are kept and skipped. The run never pauses. It stops
at --weekly-ceiling, or when the plan refuses a call because an allowance is used up.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .build import ROOT, frames_dir
from .models import MODELS, cost
from .prompt import CONDITIONS, SYSTEM, content, expected_image_tokens
from .timeline import MAX_FRAMES

MAX_IMAGES = MAX_FRAMES
MAX_OUTPUT = 128_000     # the models' own limit on thinking plus answer; Claude Code would otherwise stop them at 64,000
CUT_OFF = "Output token limit hit"
OVERHEAD = 6_000        # most tokens the prompt, labels and Claude Code's own text can add on top of the frames


class Stop(Exception):
    pass


class Allowance:
    """Tracks plan usage as reported with every call."""

    def __init__(self, weekly: float):
        self.weekly, self.lock = weekly, threading.Lock()
        self.seen: dict = {}
        self.stopped = ""

    def update(self, info: dict) -> None:
        with self.lock:
            for k, v in (info.get("unifiedWindows") or {}).items():
                old = self.seen.get(k) or {}
                # Calls finish out of order, so an older, lower reading must not replace a newer one.
                if (v.get("resetsAt", 0), v.get("utilization") or 0) >= (old.get("resetsAt", 0), old.get("utilization") or 0):
                    self.seen[k] = v
            if self.used("seven_day") >= self.weekly:
                self.stopped = f"weekly allowance reached {self.used('seven_day'):.0%}"
            elif info.get("status") == "rejected":
                self.stopped = f"the plan refused a call ({info.get('rateLimitType')} allowance used up)"

    def used(self, window: str) -> float:
        w = self.seen.get(window) or {}
        return 0.0 if w.get("resetsAt", 0) < time.time() else w.get("utilization") or 0.0

    def check(self) -> None:
        if self.stopped:
            raise Stop


def call(model: str, effort: str, blocks: list[dict], timeout: int = 3600, max_output: int = MAX_OUTPUT) -> dict:
    """One request with no tools, no project files and no saved session."""
    env = {k: v for k, v in os.environ.items() if k == "CLAUDE_CONFIG_DIR" or not k.startswith(("CLAUDE", "ANTHROPIC", "AI_AGENT"))}
    env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(max_output)
    cmd = ["claude", "-p", "--model", model, "--effort", effort, "--tools", "", "--system-prompt", SYSTEM, "--input-format", "stream-json",
           "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
    msg = json.dumps(dict(type="user", message=dict(role="user", content=blocks))) + "\n"
    out = dict(limits=None, result=None, served=set(), cut_off=False, first_input=0, stderr="")
    with tempfile.TemporaryDirectory(prefix="blitz-") as cwd, tempfile.TemporaryFile("w+") as err:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, cwd=cwd, env=env)
        late = threading.Event()
        timer = threading.Timer(timeout, lambda: (late.set(), p.kill()))
        timer.start()
        try:
            try:
                p.stdin.write(msg)
                p.stdin.close()
            except BrokenPipeError:
                pass
            for line in p.stdout:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") == "rate_limit_event":
                    out["limits"] = d["rate_limit_info"]
                elif d.get("type") == "assistant":
                    out["served"].add(d["message"].get("model"))
                    out["first_input"] = out["first_input"] or tokens_in(d["message"].get("usage") or {})
                elif d.get("type") == "user" and CUT_OFF in json.dumps(d):
                    # Claude Code would now ask the model to carry on, which would give it a longer limit than the others.
                    out["cut_off"] = True
                    break
                elif d.get("type") == "result":
                    out["result"] = d
        finally:
            timer.cancel()
            p.kill()
            p.wait()
        if late.is_set():
            raise subprocess.TimeoutExpired("claude", timeout)
        err.seek(0)
        out["stderr"] = err.read()[-500:]
    return out


def tokens_in(u: dict) -> int:
    return u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)


def attempt(clip: dict, model: str, effort: str, condition: str, allowance: Allowance) -> dict | None:
    frames = sorted(frames_dir(clip).glob("*.jpg"))
    blocks = content(clip, frames, condition)
    n_images = sum(b["type"] == "image" for b in blocks)
    assert n_images <= MAX_IMAGES
    label = f"{clip['id']} {model} {condition}"
    for tries in range(6):
        allowance.check()
        start = time.time()
        try:
            r = call(model, effort, blocks)
        except subprocess.TimeoutExpired:
            print(f"  {label}: timed out", flush=True)
            continue
        if r["limits"]:
            allowance.update(r["limits"])
        res = r["result"]
        if not r["cut_off"] and (not res or res.get("is_error")):
            why = (res or {}).get("result") or r["stderr"]
            print(f"  {label}: failed ({str(why)[:160]!r})", flush=True)
            allowance.check()
            time.sleep(30 * (tries + 1))
            continue
        if r["cut_off"]:       # ran out of output before answering: a result, scored as zero, not a reason to try again
            used, sent, reply, stop = MAX_OUTPUT, r["first_input"], "", "max_tokens"
        else:
            if res.get("num_turns", 1) > 1:
                raise RuntimeError(f"{label}: Claude Code sent more than one request")
            used, sent, reply, stop = res["usage"]["output_tokens"], tokens_in(res["usage"]), res.get("result") or "", res.get("stop_reason")
        images = expected_image_tokens(clip, n_images)
        if not images <= sent <= images + OVERHEAD:
            raise RuntimeError(f"{label}: {sent} input tokens, expected about {images}. Frames were dropped or resized.")
        served = {m for m in r["served"] if m != "<synthetic>"}
        if served != {model}:
            raise RuntimeError(f"{label}: answered by {served}")
        return dict(clip=clip["id"], model=model, effort=effort, condition=condition, reply=reply, stop_reason=stop, images=n_images, input_tokens=sent, output_tokens=used,
                    output_limit=MAX_OUTPUT, cost_usd=round(cost(model, sent, used), 6), seconds=round(time.time() - start, 1), at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    print(f"  {label}: gave up", flush=True)
    return None


def load_clips(split: str) -> list[dict]:
    return [json.loads(l) for l in (ROOT / "data" / split / "clips.jsonl").open()]


def balanced(clips: list[dict]) -> list[dict]:
    """Order games so that stopping early still leaves a mix of all levels."""
    seen, rank = {}, {}
    for c in clips:
        if c["game"] not in rank:
            rank[c["game"]] = (seen.setdefault(c["level"], 0), c["level"])
            seen[c["level"]] += 1
    return sorted(clips, key=lambda c: (rank[c["game"]], c["track"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split")
    ap.add_argument("--models", nargs="+", default=list(MODELS), choices=list(MODELS))
    ap.add_argument("--condition", default="video", choices=CONDITIONS)
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--games", nargs="+", help="only these games, such as test-01")
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--weekly-ceiling", type=float, default=0.77)
    a = ap.parse_args()
    clips = [c for c in balanced(load_clips(a.split)) if not a.games or c["game"] in a.games]
    out = ROOT / "results" / a.split / f"{a.condition}-{a.effort}"
    out.mkdir(parents=True, exist_ok=True)
    done = {(r["clip"], r["model"]) for f in out.glob("*.jsonl") for r in map(json.loads, f.open())}
    todo = [(c, m) for c in clips for m in a.models if (c["id"], m) not in done]
    print(f"{len(todo)} calls to make, {len(done)} already done", flush=True)
    allowance, lock, bad = Allowance(a.weekly_ceiling), threading.Lock(), []

    def one(job):
        c, m = job
        try:
            r = attempt(c, m, a.effort, a.condition, allowance)
        except Stop:
            return
        except Exception as e:
            bad.append(str(e))
            print("  ERROR", e, flush=True)
            return
        if r is None:
            return bad.append(f"{c['id']} {m}")
        with lock, (out / f"{m}.jsonl").open("a") as f:
            f.write(json.dumps(r) + "\n")
        s = allowance.used
        print(f"{r['clip']} {m} in={r['input_tokens']} out={r['output_tokens']} ${r['cost_usd']:.3f} {r['seconds']}s | week {s('seven_day'):.0%} 5h {s('five_hour'):.0%}", flush=True)

    with ThreadPoolExecutor(a.parallel) as pool:
        list(pool.map(one, todo))
    if allowance.stopped:
        print(f"STOPPED: {allowance.stopped}. Run the same command again to continue.")
    print(f"finished with {len(bad)} problems", *bad, sep="\n  ")


if __name__ == "__main__":
    main()
