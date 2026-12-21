import re
from dataclasses import dataclass

from model.model import ExtractedTextFile

# A file marker: **`path`** on the line before the file's opening fence.
MARKER_PATTERN = re.compile(r"^\*\*`(.+)`\*\*$")
# A fence: up to three spaces, then three or more backticks or tildes, then an info string.
FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


@dataclass(frozen=True)
class Fence:
    char: str
    length: int
    info: str

    def closes(self, opening: "Fence") -> bool:
        """A bare fence of the same character, at least as long as the opening one."""
        return self.char == opening.char and self.length >= opening.length and self.info == ""

    def opens_nested(self, opening: "Fence") -> bool:
        """Inside a file block: a fence like the outer one but carrying a language name (W6, part 3)."""
        return self.char == opening.char and self.length >= opening.length and self.info != ""


def parse_fence(line: str) -> Fence | None:
    match = FENCE_PATTERN.match(line.rstrip("\r"))
    if match is None:
        return None
    run, info = match.group(1), match.group(2).strip()
    if run[0] == "`" and "`" in info:
        return None  # CommonMark: a backtick fence's info string has no backticks
    return Fence(char=run[0], length=len(run), info=info)


def extract_embedded_text_files_from_markdown(markdown_str: str) -> list[ExtractedTextFile]:
    """
    Extracts the files embedded in a markdown document.

    A file is a fenced block whose previous line is a marker, **`path`**. Fences follow
    CommonMark: a block closes on a bare fence of the same character that is at least
    as long as the opening one, so shorter fences are content. Inside a file block,
    a fence as long as the outer one that carries a language name opens a nested level,
    and a bare one closes the innermost level, which rescues output whose outer fence
    is no longer than its inner ones. Fenced blocks without a marker are skipped whole.

    Lines are split on "\\n" only, so "\\r" stays in the content and a file's text comes
    back exactly as it was rendered.

    Args:
        markdown_str: multiline markdown document string

    Returns:
        The embedded files, as `ExtractedTextFile` objects (path and text) in document
        order. A file whose block never closes keeps everything up to the end of the
        document and has `terminated=False`.
    """
    files: list[ExtractedTextFile] = []

    opening: Fence | None = None  # the open block's fence, marked or not
    path: str | None = None  # the open block's file path, if it is marked
    depth: int = 0  # nested levels inside a marked block, the outer one included
    content: list[str] = []
    prev_line: str | None = None  # the previous line outside any block

    for line in markdown_str.split("\n"):
        fence = parse_fence(line)

        if opening is None:
            if fence is not None:
                opening = fence
                marker = MARKER_PATTERN.match(prev_line.strip()) if prev_line is not None else None
                if marker is not None:
                    path, depth, content = marker.group(1), 1, []
            prev_line = line
            continue

        if path is None:  # an unmarked block: skip to its closing fence
            if fence is not None and fence.closes(opening):
                opening = None
                prev_line = line
            continue

        if fence is not None and fence.opens_nested(opening):
            depth += 1
        elif fence is not None and fence.closes(opening):
            depth -= 1
            if depth == 0:
                files.append(ExtractedTextFile(path=path, text="\n".join(content)))
                opening, path, content = None, None, []
                prev_line = line
                continue
        content.append(line)

    if path is not None:
        files.append(ExtractedTextFile(path=path, text="\n".join(content), terminated=False))

    return files
