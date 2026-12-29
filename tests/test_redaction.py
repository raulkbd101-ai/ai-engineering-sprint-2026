import pytest

from ai_engineering_sprint_2026.guardrails import redact_pii


@pytest.mark.parametrize(
    "text, label",
    [
        ("call 404-555-0199 now", "PHONE"),
        ("call (404) 555-0199 now", "PHONE"),
        ("call +1 404 555 0199 now", "PHONE"),
        ("call +91 98765 43210 now", "PHONE"),
        ("key sk-lf-12345678-abcd-1234-abcd-123456789012", "API_KEY"),
        ("key pk-lf-12345678-abcd-1234-abcd-123456789012", "API_KEY"),
    ],
)
def test_sensitive_text_is_redacted(text, label):
    cleaned, kinds = redact_pii(text)
    assert kinds == [label]
    assert f"[REDACTED_{label}]" in cleaned


@pytest.mark.parametrize(
    "text",
    [
        "job 1234567890 failed",
        "extract took 1800000000 ms",
        "error at 2026-12-29 13:50:00 on node-03",
        "task-scheduler-backgrounder-process-node restarted",
    ],
)
def test_operational_data_is_kept(text):
    assert redact_pii(text) == (text, [])