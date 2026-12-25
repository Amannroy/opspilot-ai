from app.llm.base import LLMClient


def get_llm_client() -> LLMClient:
    """The real client. Raises LLMConfigError with a clear message if GROQ_API_KEY is missing."""
    from app.llm.groq_client import GroqLLMClient

    return GroqLLMClient()
