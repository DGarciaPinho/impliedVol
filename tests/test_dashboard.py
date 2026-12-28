from datetime import date

import polars as pl
from streamlit.testing.v1 import AppTest
from test_smile import CURVE, make_chain

from volb3 import dashboard


def render(processed):
    app = AppTest.from_string(
        f"from pathlib import Path\nfrom volb3.dashboard import main\nmain(Path({str(processed)!r}))",
        default_timeout=30,
    )
    return app.run()


def test_shows_smile_of_latest_session(tmp_path, monkeypatch):
    chain = make_chain().with_columns(
        pl.lit("BOVAX").alias("ticker"), pl.lit(164.69).alias("spot"), pl.lit(50).alias("trades")
    )
    monkeypatch.setattr(dashboard, "load_chain", lambda *_: chain)
    monkeypatch.setattr(dashboard, "load_curve", lambda *_: CURVE)
    app = render(tmp_path)
    assert not app.exception
    assert app.selectbox[0].value == date(2026, 12, 23)
    assert [m.value for m in app.metric] == ["R$ 164,69", "18,0%"]
    app.radio[0].set_value("Distância do termo").run()
    assert not app.exception


def test_explains_missing_data(tmp_path):
    app = render(tmp_path / "vazio")
    assert not app.exception
    assert "volb3 import" in app.error[0].value
