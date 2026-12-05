from types import SimpleNamespace

from app.graph.utils import text_of


def test_text_of_string():
    assert text_of(SimpleNamespace(content="hello")) == "hello"


def test_text_of_blocks():
    msg = SimpleNamespace(content=[{"type": "text", "text": "hi", "extras": {"signature": "x"}}])
    assert text_of(msg) == "hi"