from fakes import done
from harness.tether import prompt_stats_from_chat_response
from model.model import PromptStats


def stats(**overrides) -> PromptStats:
    return prompt_stats_from_chat_response("m", done("m", **overrides))


def test_zero_prompt_eval_duration_gives_zero_tokens_per_second() -> None:
    assert stats(prompt_eval_duration=0).tokens_in_per_second == 0
    assert stats(eval_duration=0).tokens_out_per_second == 0


def test_durations_are_in_seconds() -> None:
    s = stats(load_duration=250_000_000, total_duration=3_000_000_000)
    assert s.load_duration_s == 0.25
    assert s.total_duration_s == 3.0
    assert not hasattr(s, "load_duration_ms")


def test_missing_fields_count_as_zero() -> None:
    s = stats(
        done_reason=None,
        total_duration=None,
        load_duration=None,
        prompt_eval_count=None,
        prompt_eval_duration=None,
        eval_count=None,
        eval_duration=None,
    )
    assert s.done_reason is None
    assert (s.total_duration_s, s.load_duration_s, s.prompt_eval_count, s.eval_count) == (0, 0, 0, 0)
    assert s.tokens_in_per_second == 0 and s.tokens_out_per_second == 0
