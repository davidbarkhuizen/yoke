import pytest

from markdown.parse import extract_embedded_text_files_from_markdown as extract
from markdown.render import markdown_file_block_for_text_file as render
from model.model import TextFile


def roundtrip(files: list[TextFile]) -> list[tuple[str, str]]:
    document = "intro text\n" + "\n".join(render(f) for f in files) + "\nclosing text\n"
    return [(f.path, f.text) for f in extract(document)]


@pytest.mark.parametrize(
    "text",
    [
        "plain",
        "",
        "trailing newline\n",
        "intro\n```python\nx=1\n```\nafter",  # the review's counterexample
        "four\n````\n```python\nx\n```\n````\nend",
        "tilde\n~~~\ncode\n~~~\nend",
        "crlf\r\nline two\r\n```python\r\nx=1\r\n```\r\n",
        "inline `code` and ``more``",
        "**`not/a/marker.py`**\n```\nfake\n```",
    ],
)
def test_render_then_parse_gives_back_the_same_file(text: str) -> None:
    assert roundtrip([TextFile(path="dir/README.md", text=text)]) == [("dir/README.md", text)]


def test_several_files_roundtrip_in_order() -> None:
    files = [TextFile("a.md", "```python\nx\n```"), TextFile("b.py", "print(1)\n"), TextFile("c", "~~~\n~~~")]
    assert roundtrip(files) == [(f.path, f.text) for f in files]


MODEL_STYLE = """Here are the files.

**`README.md`**
```markdown
# demo

```python
print("hi")
```

more prose
```

Some text in between.

**`src/app.py`**
```python
print("app")
```
"""


def test_model_style_nested_fences_keep_both_files_whole() -> None:
    files = extract(MODEL_STYLE)
    assert [(f.path, f.terminated) for f in files] == [("README.md", True), ("src/app.py", True)]
    assert files[0].text == '# demo\n\n```python\nprint("hi")\n```\n\nmore prose'
    assert files[1].text == 'print("app")'


def test_unclosed_block_keeps_its_content_and_is_unterminated() -> None:
    (file,) = extract("**`a.py`**\n```python\nx = 1\ny = 2")
    assert file.path == "a.py" and file.text == "x = 1\ny = 2" and not file.terminated


def test_marker_inside_unmarked_block_is_not_extracted() -> None:
    document = "```text\n**`evil.py`**\n```python\nx\n```\n\n**`good.py`**\n```python\ny\n```\n"
    assert [(f.path, f.text) for f in extract(document)] == [("good.py", "y")]


def test_crlf_document_fences_and_markers_are_recognised() -> None:
    (file,) = extract("**`a.py`**\r\n```python\r\nx = 1\r\n```\r\n")
    assert file.path == "a.py" and file.text == "x = 1\r" and file.terminated


def test_renderer_fence_is_longer_than_any_backtick_run() -> None:
    block = render(TextFile("a.md", "x ````` y"))
    assert "\n``````text\n" in block
