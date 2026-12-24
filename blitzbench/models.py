"""Models under test and their public API prices in USD per million tokens (checked 2026-12-21).

Source: https://platform.claude.com/docs/en/about-claude/models/overview
"""
MODELS = {
    "claude-fable-5-1": dict(name="Claude Fable 5.1", released="2026-09-01", input=10.0, output=50.0),
    "claude-opus-5-5": dict(name="Claude Opus 5.5", released="2026-09-22", input=4.0, output=20.0),
    "claude-sonnet-5-5": dict(name="Claude Sonnet 5.5", released="2026-09-28", input=2.0, output=10.0),
    "claude-haiku-5-5": dict(name="Claude Haiku 5.5", released="2026-10-07", input=0.10, output=0.50, long=(100_000, 0.50, 2.50)),
    "claude-fable-5-2": dict(name="Claude Fable 5.2", released="2026-11-09", input=8.0, output=40.0),
    "claude-opus-5-6": dict(name="Claude Opus 5.6", released="2026-12-21", input=4.0, output=20.0),
    "claude-sonnet-5-6": dict(name="Claude Sonnet 5.6", released="2026-12-21", input=2.0, output=10.0),
}


# Run through OpenRouter, which stopped both at 65,536 output tokens, whatever limit was asked for. Prices: https://ai.google.dev/gemini-api/docs/pricing (checked 2026-12-24).
GEMINI = {
    "gemini-helium": dict(name="Gemini Helium", input=1.50, output=7.50, max_output=65_536, efforts=("minimal", "low", "medium", "high", "xhigh")),
    "gemini-4-hydrogen": dict(name="Gemini Hydrogen", input=1.50, output=7.50, max_output=65_536, efforts=("low", "medium", "high", "xhigh")),
}


def cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Price of one plain API call: no caching, no batch discount. Thinking tokens are part of output."""
    m = {**MODELS, **GEMINI}[model]
    i, o = m["input"], m["output"]
    if "long" in m and input_tokens > m["long"][0]:
        i, o = m["long"][1:]
    return (input_tokens * i + output_tokens * o) / 1e6
