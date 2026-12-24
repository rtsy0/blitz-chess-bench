# Blitz Chess Bench

Can an AI model watch a fast chess game and write down every move?

**[See the results page](https://rtsy0.github.io/blitz-chess-bench/)** for interactive charts, including other effort levels.

Each clip is a silent video of a chess game. The model sees two frames per second and must list every move in order. Every game is shown twice: on a flat 2D board like the ones on chess websites, and on a 3D board with hands moving the pieces. The two are scored separately.

![Sample frames from the four levels, in 2D and 3D](docs/samples.jpg)

<!-- RESULTS -->
## Results at medium effort

![Scores for each model on 2D and 3D boards](results/test/scores.png)

The score is the share of moves right before the first mistake. These tables cover 15 of the 16 games (see [Skipped and repeated clips](#skipped-and-repeated-clips)).

### 2D boards

| Model | Score | 95% range | Blitz | Bullet | Scramble | Split screen | Moves found | Perfect clips | Cost per clip | Cost per 100 right moves |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude Opus 5.6 | **98.9%** | 97%–100% | 100% | 100% | 100% | 96% | 100% | 14/15 | $0.223 | $0.25 |
| Claude Sonnet 5.6 | **85.0%** | 74%–96% | 100% | 100% | 56% | 84% | 92% | 10/15 | $0.212 | $0.28 |
| Claude Fable 5.2 | **73.7%** | 71%–77% | 100% | 97% | 9% | 89% | 82% | 6/15 | $0.820 | $1.17 |
| Claude Opus 5.5 | **38.6%** | 23%–53% | 68% | 60% | 4% | 23% | 56% | 3/15 | $0.356 | $1.33 |
| Claude Sonnet 5.5 | **32.5%** | 15%–47% | 67% | 57% | 1% | 6% | 37% | 3/15 | $0.203 | $1.20 |
| Claude Fable 5.1 | **26.4%** | 15%–38% | 52% | 50% | 1% | 2% | 49% | 1/15 | $0.871 | $6.70 |
| Claude Haiku 5.5 | **9.8%** | 7%–12% | 28% | 9% | 1% | 1% | 10% | 0/15 | $0.008 | $0.20 |

### 3D boards

| Model | Score | 95% range | Blitz | Bullet | Scramble | Split screen | Moves found | Perfect clips | Cost per clip | Cost per 100 right moves |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude Opus 5.6 | **91.6%** | 80%–99% | 100% | 100% | 76% | 90% | 99% | 11/15 | $0.476 | $0.57 |
| Claude Sonnet 5.6 | **57.0%** | 53%–60% | 100% | 100% | 9% | 19% | 68% | 7/15 | $0.252 | $0.73 |
| Claude Fable 5.2 | **53.6%** | 51%–56% | 100% | 99% | 7% | 8% | 58% | 6/15 | $0.839 | $2.95 |
| Claude Sonnet 5.5 | **32.6%** | 25%–40% | 99% | 30% | 0% | 1% | 35% | 2/15 | $0.225 | $1.72 |
| Claude Opus 5.5 | **27.7%** | 27%–29% | 100% | 9% | 0% | 1% | 40% | 3/15 | $0.419 | $4.21 |
| Claude Fable 5.1 | **6.7%** | 1%–10% | 25% | 1% | 0% | 1% | 18% | 0/15 | $1.304 | $52.87 |
| Claude Haiku 5.5 | **1.6%** | 0%–3% | 5% | 1% | 0% | 0% | 4% | 0/15 | $0.007 | $1.05 |

![Score against cost per clip](results/test/cost.png)

- **Claude Opus 5.6 leads both tracks** and is close to the ceiling in 2D. The benchmark separates the other models well, but leaves little room to measure anything better.
- **3D boards are harder** for six of the seven models. Claude Sonnet 5.5 scores about the same on both.
- **The dim, fast Scramble clips separate the models most.** Apart from Claude Opus 5.6, only Claude Sonnet 5.6 in 2D gets past 10% on them.
- **Do not rank neighbours whose ranges overlap,** such as Claude Opus 5.5 and Claude Sonnet 5.5 in 2D.

### Do the scores come from watching?

Yes. Each model also tried four games (one per level, in 2D and 3D) with parts of the video taken away. In the first two checks it was told how many moves to write. Brackets show its score on the same clips with the full video.

| Model | No video | Last frame only | Frames shuffled |
|---|---:|---:|---:|
| Claude Fable 5.1 | 0.1% (13%) | 0.4% (13%) | 14.1% (13%) |
| Claude Opus 5.5 | 0.1% (43%) | 0.1% (43%) | 18.6% (43%) |
| Claude Sonnet 5.5 | 0.1% (46%) | 0.2% (46%) | 15.7% (46%) |
| Claude Haiku 5.5 | 0.0% (9%) | 0.0% (9%) | 1.2% (9%) |
| Claude Fable 5.2 | 0.1% (66%) | 0.1% (66%) | 40.5% (66%) |
| Claude Opus 5.6 | 0.1% (98%) | 0.4% (98%) | 98.8% (98%) |
| Claude Sonnet 5.6 | 0.1% (80%) | 0.3% (80%) | 41.1% (80%) |

Without the video, or with only the last frame, every model scores close to zero. Shuffling the frames and removing their times hurts most models, but not Claude Opus 5.6, which can work out the order from the positions (and, in 2D, from the players' clocks, which stay visible). So the benchmark measures reading boards and putting them in order, not seeing motion.

### Skipped and repeated clips

- **Game `test-03` is left out of the tables for every model.** Claude Fable 5.1 never answered the 3D clip within the limits. Of three tries, one ran past 30 minutes and two ran past the 64,000-token output limit. Counting that clip as zero and scoring all 16 games gives the same order of models in both tracks. Claude Fable 5.1 would then score 5.1% in 3D, and the largest change for any model is Claude Sonnet 5.6 in 2D, from 85.0% to 80.1%.
- **Two answers in the tables are second tries.** Claude Opus 5.6 went past the output limit on `test-16-3d`, and Claude Fable 5.1 ran out of time (30 minutes) on `test-04-3d`. Their second tries scored 78% and 0%. If the first had counted as zero, Claude Opus 5.6 would score about 5 points lower in 3D and still lead.
<!-- /RESULTS -->

## Effort levels

Five of the models were also run at other effort levels, which set how much a model thinks before it answers. Max effort was not run.

### 2D boards

| Model | Low | Medium | High | Xhigh |
|---|---:|---:|---:|---:|
| Claude Opus 5.6 | 97% | 99% | 99% | 100% |
| Claude Sonnet 5.6 | 87% | 85% | 85% | 88% |
| Claude Opus 5.5 | 33% | 39% | 52% | 49% |
| Claude Sonnet 5.5 | 29% | 32% | 44% | 33% |
| Claude Haiku 5.5 | 4% | 10% | 6% | 23% |

### 3D boards

| Model | Low | Medium | High | Xhigh |
|---|---:|---:|---:|---:|
| Claude Opus 5.6 | 91% | 92% | 93% | 93% |
| Claude Sonnet 5.6 | 53% | 57% | 68% | 63% |
| Claude Opus 5.5 | 3% | 28% | 43% | 49% |
| Claude Sonnet 5.5 | 17% | 33% | 43% | 43% |
| Claude Haiku 5.5 | 0% | 2% | 4% | 5% |

### Cost per clip, average of 2D and 3D

| Model | Low | Medium | High | Xhigh |
|---|---:|---:|---:|---:|
| Claude Opus 5.6 | $0.347 | $0.350 | $0.389 | $0.444 |
| Claude Sonnet 5.6 | $0.191 | $0.232 | $0.380 | $0.550 |
| Claude Opus 5.5 | $0.207 | $0.387 | $0.625 | $1.463 |
| Claude Sonnet 5.5 | $0.157 | $0.214 | $0.405 | $0.780 |
| Claude Haiku 5.5 | $0.006 | $0.008 | $0.012 | $0.024 |

- **Claude Opus 5.6 needs little effort.** It is within about three points of its best score at low effort.
- **Claude Opus 5.5 gains most from thinking,** but mostly between low and high. Xhigh costs over twice as much as high and scores about the same.
- **Some xhigh answers never came.** Claude Opus 5.5 and Claude Sonnet 5.5 each used all 128,000 output tokens before answering on 5 of 30 clips, and Claude Sonnet 5.6 on 2. Those clips score zero, which pulls their xhigh scores down. No model was cut off in the runs at other levels, apart from the medium clips described above.
- **Small steps between levels may be chance,** because each clip was answered once per level.

## Gemini Helium

At medium effort, Gemini Helium scores **36.5%** in 2D and **35.1%** in 3D, about level with Claude Opus 5.5 and Claude Sonnet 5.5 at medium effort. It costs $0.31 per clip at the standard price. No other effort level was run.

## The clips

There are 16 games, each in 2D and 3D, so 32 clips and 1,440 moves per track. "Move" here means one move by one side.

| Level | Clips per track | Moves per clip | Time between moves | What makes it hard |
|---|---:|---:|---:|---|
| Blitz | 4 | 40 | 1.1–1.3 s | Clean, large board |
| Bullet | 4 | 56 | 0.6–0.9 s | Small board, fake arrows and circles, about one move every frame and a half |
| Scramble | 4 | 72 | 0.5–0.9 s | Dim, noisy picture, and the board flips or the camera cuts mid-game |
| Split screen | 4 | 4 × 48 | 0.7–0.9 s | Four separate games at once |

In 2D, Bullet and Scramble look like a streamer's screen, with a face camera and a chat box. In 3D, the camera sits lower or further away and hands cover parts of the board. Some clips start in the middle of a game.

**The games are new.** Stockfish played them against itself with random choices among its good moves, so no model can have seen them, and guessing the most obvious move does not work for long.

**The answer key is exact.** The videos are drawn from the move list, so nobody had to label anything.

**Hard does not mean impossible.** Each clip comes with a proof that its moves can be recovered from the frames the model sees. The builder finds frames in which nothing is moving, then checks that only one legal sequence of that many moves connects each one to the next. In 3D, a frame only counts if at least 20% of every piece that moved is visible. A simple program with no AI ([`reference.py`](blitzbench/reference.py)) also reads all 16 of the 2D test clips perfectly. It has help the models do not get: it is told where the board is, which pieces are used and when the board flips, and one of its settings was tuned on these clips. So it shows that the information is in the frames, not how hard the task is. There is no such program for the 3D clips.

## Scoring

- **Score** is the share of moves right before the first mistake. After one wrong move the rest of the game no longer fits the board, so this is the strict measure. On a split screen it is the average of the four games. The four levels count equally.
- **Moves found** is more forgiving: it compares the two move lists and allows for missing, extra or wrong moves.
- **Perfect clips** counts clips with every move right.
- **95% range** comes from resampling clips within each level. With only three or four clips per level it understates the real uncertainty, so do not read much into small gaps between models.

Harmless differences in notation, such as `Nf3` for `Ng1f3`, a missing check mark, or a missing closing bracket at the end of the reply, are not counted as mistakes. A reply with no move list scores zero.

## How the models were run

- All seven Claude models released in the four months before 22 December 2026 were run at medium effort. The Opus, Sonnet and Haiku models were also run at low, high and xhigh. Each gave one answer per clip, except for the second tries listed above.
- **Output limit:** 64,000 tokens at medium effort, which was run first, and 128,000 at the other levels. At low, high and xhigh, a model that reaches the limit before answering scores zero and gets no second try.
- **The prompt contains a mistake.** It says two moves can happen between one frame and the next, but in these clips at most one move finishes in that time. Every model got the same wording. It may have led some to add moves that were not played.
- All models got identical frames, prompts and frame times, with no tools.
- Claude calls went through the Claude Code command line, which adds a small amount of its own text to each request. Results through the API could differ slightly.
- Claude Code silently drops images from long requests, so every clip has at most 96 frames, and the runner checks the token count of every reply to confirm that all frames arrived.
- Gemini Helium was called through OpenRouter, with a limit of 65,536 output tokens, on Google's cheaper flex tier. One 3D clip, `test-12-3d`, was too large for that service and went through Google's Vertex service instead.
- Costs are worked out from token counts at public API prices, without caching or batch discounts.

## Limits

- This benchmark was built by Claude Opus 5.6 running in Claude Code, and that model also scores highest on it. The difficulty was set by trying the same seven models on the separate `data/dev` clips. The clips, answer keys, raw replies and scorer are all here to check.
- The clips are drawn by a computer. Real footage has blur, glare and mess that these do not.
- There are 16 games, all played by one engine.
- This tests reading a video as still frames at two per second, not smooth motion. The strongest model does as well with the frames shuffled.
- The clips and answer keys are public, so future models may have trained on them. New sets can be made by changing the seeds in [`build.py`](blitzbench/build.py).

## Run it yourself

You need Python 3.12 or later, and Claude Code signed in to your account.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

python -m blitzbench.run test --models claude-haiku-5-5   # ask a model; safe to stop and restart
python -m blitzbench.report test                          # score every saved reply
python -m pytest                                          # check the answer keys and the scorer
```

The runner uses your plan's allowance. It stops at 77% of the weekly allowance (`--weekly-ceiling`), or when the plan refuses a call. Run the same command again to pick up where it left off.

The report covers only games that every model has finished, so delete `results/test` first if you want a table of your own runs alone, and list your models in [`models.py`](blitzbench/models.py).

To test a model from another company, send it the output of `content()` in [`prompt.py`](blitzbench/prompt.py) and pass its reply to `score()` in [`score.py`](blitzbench/score.py).

To rebuild the clips you also need Node.js, a Stockfish program at `tools/stockfish`, `npm install` inside `render/`, and `npx playwright install chromium-headless-shell`. Then run `python -m blitzbench.build test`. The no-AI solver, `python -m blitzbench.reference test`, needs Node.js and the browser too.

## What is in here

| Folder | Contents |
|---|---|
| `data/test` | The 32 test clips, with answer keys and proofs in `clips.jsonl` |
| `data/dev` | 8 separate clips used to set the difficulty, not part of the results |
| `results/test` | Every raw reply, plus the score tables |
| `blitzbench` | Game generator, clip builder, runner and scorer |
| `render` | The 2D and 3D drawing code |

## Licence

Code and clips are under the [MIT licence](LICENSE). The chess pieces, 3D board and hands are by other artists and keep their own licences, listed in [THIRD_PARTY.md](THIRD_PARTY.md).
