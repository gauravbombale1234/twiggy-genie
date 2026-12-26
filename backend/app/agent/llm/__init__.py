from app.agent.llm.base import LLMProvider, ToolSpec  # noqa: F401
from app.core.config import get_settings


def get_provider() -> LLMProvider:
    s = get_settings()
    if s.llm_provider == "azure_openai":
        from app.agent.llm.azure_openai import AzureOpenAIProvider

        return AzureOpenAIProvider(s.azure_openai_endpoint, s.azure_openai_api_key, s.azure_openai_api_version,
                                   s.azure_openai_deployment, temperature=s.azure_openai_temperature,
                                   max_retries=s.azure_openai_max_retries)
    from app.agent.llm.gemini import GeminiProvider

    return GeminiProvider(s.gemini_api_key, s.gemini_model, s.llm_max_rpm, s.llm_max_retries,
                          s.gemini_fallback_model)
