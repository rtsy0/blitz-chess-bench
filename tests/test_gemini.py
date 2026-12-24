import json

import pytest

from blitzbench import gemini
from blitzbench.models import cost


def line(**d):
    return "data: " + json.dumps(d)


def usage(images, n_in=1000, thoughts=50, words=20):
    return dict(promptTokenCount=n_in, thoughtsTokenCount=thoughts, candidatesTokenCount=words, promptTokensDetails=[dict(modality="TEXT", tokenCount=9), dict(modality="IMAGE", tokenCount=images)])


def part(text, **k):
    return dict(content=dict(parts=[dict(text=text, **k)]))


def test_stream_is_joined_without_thoughts():
    r = gemini.read_stream([line(candidates=[part("hmm", thought=True)]), "", line(candidates=[part('{"moves": ')]),
                            line(candidates=[{**part("[]}"), "finishReason": "STOP"}], usageMetadata=usage(2200), modelVersion="gemini-helium")])
    row = gemini.as_row(r, 2)
    assert row["reply"] == '{"moves": []}' and row["output_tokens"] == 70 and row["stop_reason"] == "end_turn"


def test_dropped_frames_are_refused():
    ok = dict(reply="", stop="STOP", usage=usage(1100 * 90))
    assert gemini.as_row(ok, 90)
    for n in (91, 95):
        with pytest.raises(RuntimeError):
            gemini.as_row(ok, n)


def test_running_out_of_output_is_a_result_but_a_block_is_not():
    assert gemini.as_row(dict(reply="", stop="MAX_TOKENS", usage=usage(200)), 1)["stop_reason"] == "max_tokens"
    with pytest.raises(RuntimeError):
        gemini.as_row(dict(reply="", stop="SAFETY", usage=usage(200)), 1)


def test_request_has_every_frame_and_no_tools():
    blocks = [dict(type="text", text="0.0s"), dict(type="image", source=dict(media_type="image/jpeg", data="QUJD")), dict(type="text", text="task")]
    b = gemini.request_body(blocks, "low")
    assert [list(p) for p in b["contents"][0]["parts"]] == [["text"], ["inlineData"], ["text"]]
    assert "tools" not in b and b["generationConfig"]["maxOutputTokens"] == gemini.MAX_OUTPUT


def test_price():
    assert cost("gemini-helium", 1_000_000, 1_000_000) == 9.0
