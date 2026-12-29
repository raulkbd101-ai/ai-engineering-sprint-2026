import re
from dataclasses import dataclass

# Lightweight regex patterns for common PII
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(
    r"(?<![\w-])(?:"
    r"\+\d[\d\s-]{8,14}\d"
    r"|(?:\(\d{3}\)\s?|\d{3}[-.\s])\d{3}[-.\s]\d{4}"
    r")(?![\w-])"
)
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
API_KEY_RE = re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|(?:sk|pk)-[0-9A-Za-z_-]{20,})")

# Simple budget cap (~4 chars per token heuristic)
MAX_INPUT_TOKENS = 4000
MAX_DAILY_COST_USD = 5.00
COST_PER_1K_INPUT_TOKENS = 0.0005  # illustrative rate


@dataclass
class BudgetState:
    tokens_used: int = 0
    estimated_cost_usd: float = 0.0


class GuardrailViolation(ValueError):
    """Raised when an input/output violates safety or budget guardrails."""


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact emails, phone numbers, SSNs, and API keys from text."""
    redacted_types: list[str] = []
    for label, pattern in [
        ("EMAIL", EMAIL_RE),
        ("PHONE", PHONE_RE),
        ("SSN", SSN_RE),
        ("API_KEY", API_KEY_RE),
    ]:
        if pattern.search(text):
            redacted_types.append(label)
            text = pattern.sub(f"[REDACTED_{label}]", text)
    return text, redacted_types


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def check_and_scrub_input(text: str, budget: BudgetState) -> tuple[str, list[str]]:
    tokens = estimate_tokens(text)
    if tokens > MAX_INPUT_TOKENS:
        raise GuardrailViolation(
            f"Input exceeds max token limit ({tokens} > {MAX_INPUT_TOKENS})"
        )

    projected_cost = budget.estimated_cost_usd + (
        (tokens / 1000.0) * COST_PER_1K_INPUT_TOKENS
    )
    if projected_cost > MAX_DAILY_COST_USD:
        raise GuardrailViolation(
            f"Daily budget cap reached (${projected_cost:.4f} > ${MAX_DAILY_COST_USD:.2f})"
        )

    clean_text, redacted = redact_pii(text)
    budget.tokens_used += tokens
    budget.estimated_cost_usd = projected_cost
    return clean_text, redacted


def scrub_output(text: str) -> tuple[str, list[str]]:
    return redact_pii(text)