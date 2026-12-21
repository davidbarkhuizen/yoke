import re

from markdown.render import dict_list_to_markdown_table


def unescaped_pipes(line: str) -> int:
    return len(re.findall(r"(?<!\\)\|", line))


def test_pipe_in_a_value_stays_in_one_cell() -> None:
    header, separator, row = dict_list_to_markdown_table([{"a": "x|y"}]).splitlines()
    assert unescaped_pipes(row) == unescaped_pipes(header) == 2
    assert row == "| x\\|y |"


def test_pipe_in_a_header_is_escaped() -> None:
    header = dict_list_to_markdown_table([{"a|b": "v"}]).splitlines()[0]
    assert unescaped_pipes(header) == 2


def test_newlines_become_spaces() -> None:
    row = dict_list_to_markdown_table([{"a": "one\ntwo\r\nthree"}]).splitlines()[2]
    assert row == "| one two three |"


def test_none_is_an_empty_cell() -> None:
    assert dict_list_to_markdown_table([{"a": None}]).splitlines()[2] == "|  |"
