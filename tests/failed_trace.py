"""Intentionally trigger a failed LangSmith trace using an invalid Groq model name."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env")

from langchain_groq import ChatGroq
from langsmith import traceable


@traceable(name="failed_trace_invalid_model")
def run_with_invalid_model() -> str:
    """Call Groq with a non-existent model and let the error raise to LangSmith."""
    llm = ChatGroq(model="invalid-model-name-shramii-test", temperature=0, max_retries=0)
    return llm.invoke("Confirm tomorrow's appliance repair visit.").content


if __name__ == "__main__":
    print("Calling Groq with invalid model 'invalid-model-name-shramii-test' (expected to fail)...")
    run_with_invalid_model()

