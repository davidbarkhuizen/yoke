"""What the model receives for each tool, built by Ollama's own converter (W13, I1).

`ollama._utils` is private; the pin in requirements.txt holds it still, and a bump
that moves it fails here, loudly.
"""

import inspect
import json

import pytest
from ollama._utils import convert_function_to_tool

from harness.tool.tool_registry import load_tools
from harness.tool.tools.search.internet import tool as search_tool

TOOLS = load_tools()


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_schema_describes_the_tool_and_every_parameter(tool) -> None:
    schema = convert_function_to_tool(tool.function).function
    assert schema.name == tool.name
    assert schema.description and schema.description.strip()

    signature = inspect.signature(tool.function)
    properties = schema.parameters.properties or {}
    assert set(properties) == set(signature.parameters)
    for name, parameter in signature.parameters.items():
        assert parameter.annotation is not inspect.Parameter.empty, f"{tool.name}.{name} has no annotation"
        assert properties[name].description and properties[name].description.strip(), f"{tool.name}.{name}"


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_tool_is_a_coroutine_function(tool) -> None:
    assert inspect.iscoroutinefunction(tool.function)


@pytest.mark.parametrize("tool", TOOLS, ids=[t.name for t in TOOLS])
def test_docstring_does_not_claim_a_float_result(tool) -> None:
    returns = (inspect.getdoc(tool.function) or "").split("Returns:")[-1]
    assert "as a float" not in returns


async def test_search_internet_returns_json(monkeypatch, capsys) -> None:
    async def fake_get(url: str) -> dict:
        return {"Abstract": "x", "url": url}

    monkeypatch.setattr(search_tool, "http_get_json", fake_get)
    result = await search_tool.search_internet("cats")
    assert json.loads(result)["Abstract"] == "x"
    assert capsys.readouterr().out == ""
