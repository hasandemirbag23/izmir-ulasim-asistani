import httpx2 as httpx
import pytest

from app.assistant.llm import LanguageModel, ToolCall


@pytest.mark.parametrize(
    ("name", "excluded", "expected"),
    [
        ("kapsam_disi", (), ToolCall("kapsam_disi", {})),
        ("hava_durumu", (), None),  # uydurulmuş fonksiyon
        ("sonraki_seferler", ("sonraki_seferler",), None),
    ],
)
def test_yalniz_tanitilan_fonksiyon_kabul_edilir(name, excluded, expected):
    reply = {"message": {"tool_calls": [{"function": {"name": name, "arguments": {}}}]}}
    model = LanguageModel()
    model._client = httpx.Client(
        base_url="http://model",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=reply)),
    )
    assert model.select_tool("soru", excluded=excluded) == expected
