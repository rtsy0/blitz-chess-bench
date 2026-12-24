import json

import pytest

from blitzbench import openrouter as o
from blitzbench.models import cost

M = "gemini-helium"


def line(**d):
    return "data: " + json.dumps(d)


def reply(n_in, stop="stop"):
    return dict(reply="", stop=stop, served=f"google/{M}-20261218", usage=dict(prompt_tokens=n_in, completion_tokens=70))


def test_stream_is_joined_without_thoughts():
    r = o.read_stream([": waiting", line(model=f"google/{M}", choices=[dict(delta=dict(reasoning="hmm"))]), line(choices=[dict(delta=dict(content='{"moves": '))]),
                       line(choices=[dict(delta=dict(content="[]}"), finish_reason="stop")]), line(choices=[], usage=dict(prompt_tokens=2300, completion_tokens=70)), "data: [DONE]"])
    row = o.as_row({**r, "served": f"google/{M}"}, M, 2)
    assert row["reply"] == '{"moves": []}' and row["output_tokens"] == 70 and row["stop_reason"] == "end_turn"


def test_a_broken_stream_is_not_a_result():
    with pytest.raises(ConnectionError):
        o.read_stream([line(choices=[dict(delta=dict(content='{"moves"'))])])


def test_dropped_frames_are_refused():
    assert o.as_row(reply(1172 * 90), M, 90)
    with pytest.raises(RuntimeError):
        o.as_row(reply(1172 * 70), M, 90)


def test_another_model_is_refused():
    with pytest.raises(RuntimeError):
        o.as_row({**reply(5000), "served": "google/gemini-3.6-flash"}, M, 1)


def test_running_out_of_output_is_a_result_but_a_block_is_not():
    assert o.as_row(reply(5000, "length"), M, 1)["stop_reason"] == "max_tokens"
    with pytest.raises(RuntimeError):
        o.as_row(reply(5000, "content_filter"), M, 1)


def test_request_has_every_frame_and_no_tools():
    blocks = [dict(type="text", text="0.0s"), dict(type="image", source=dict(media_type="image/jpeg", data="QUJD")), dict(type="text", text="task")]
    b = o.request_body(M, blocks, "low")
    assert [p["type"] for p in b["messages"][1]["content"]] == ["text", "image_url", "text"]
    assert not {"tools", "plugins"} & b.keys() and b["reasoning"] == {"effort": "low"} and b["provider"]["allow_fallbacks"] is False


def test_price():
    assert cost(M, 1_000_000, 1_000_000) == 9.0
