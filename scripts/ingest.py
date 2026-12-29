import sys
from pathlib import Path

from ai_engineering_sprint_2026.config import get_settings
from ai_engineering_sprint_2026.rag_service import ingest_runbooks

RUNBOOKS_DIR = Path(__file__).resolve().parents[1] / "runbooks"


def main() -> int:
    settings = get_settings()
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is missing. Add it to .env")
        return 1

    count = ingest_runbooks(
        RUNBOOKS_DIR,
        api_key=settings.gemini_api_key,
        qdrant_url=settings.qdrant_url,
    )
    print(f"Ingested {count} runbooks into {settings.qdrant_url}")
    return 0 if count else 1


if __name__ == "__main__":
    sys.exit(main())