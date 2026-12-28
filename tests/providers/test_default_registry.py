import pytest

from convolvger.providers.base import Provider
from convolvger.providers.chatgpt import ChatGPTProvider
from convolvger.providers.claude import ClaudeProvider
from convolvger.providers.deepseek import DeepSeekProvider
from convolvger.providers.default import build_registry
from convolvger.providers.gemini import GeminiProvider
from convolvger.providers.grok import GrokProvider
from convolvger.providers.kimi import KimiProvider
from convolvger.providers.perplexity import PerplexityProvider
from convolvger.providers.qwen import QwenProvider


def test_chatgpt_provider_satisfies_the_protocol() -> None:
    provider: Provider = ChatGPTProvider()

    assert provider.name == "chatgpt"


def test_registry_contains_chatgpt() -> None:
    assert build_registry().names() == [
        "chatgpt",
        "claude",
        "gemini",
        "grok",
        "deepseek",
        "kimi",
        "qwen",
        "perplexity",
        "aimode",
        "elicit",
    ]


def test_registry_detects_a_chatgpt_share_url() -> None:
    registry = build_registry()
    url = "https://chatgpt.com/share/6aa3f5a2-00a4-83eb-8d18-3b2266aac2e6"

    assert registry.detect(url).name == "chatgpt"


def test_build_registry_returns_independent_instances() -> None:
    """A shared mutable registry across callers would leak registrations."""
    assert build_registry() is not build_registry()


def test_claude_provider_satisfies_the_protocol() -> None:
    provider: Provider = ClaudeProvider()

    assert provider.name == "claude"


def test_registry_detects_a_claude_share_url() -> None:
    registry = build_registry()
    url = "https://claude.ai/share/f2f59cb2-8857-4808-a650-2712e80290fd"

    assert registry.detect(url).name == "claude"


def test_gemini_provider_satisfies_the_protocol() -> None:
    provider: Provider = GeminiProvider()

    assert provider.name == "gemini"


def test_registry_detects_a_gemini_share_url() -> None:
    registry = build_registry()
    url = "https://gemini.google.com/share/09bcf760b07b"

    assert registry.detect(url).name == "gemini"


def test_registry_detects_a_shortened_gemini_share_url() -> None:
    """The shortener is a distinct host and must be claimed too."""
    registry = build_registry()

    assert registry.detect("https://share.gemini.google/94ESiKYXbGiV").name == "gemini"


def test_grok_provider_satisfies_the_protocol() -> None:
    provider: Provider = GrokProvider()

    assert provider.name == "grok"


def test_registry_detects_a_grok_share_url() -> None:
    registry = build_registry()
    url = "https://grok.com/share/bGVnYWN5_00000000-0000-4000-8000-000000000001"

    assert registry.detect(url).name == "grok"


@pytest.mark.parametrize(
    ("provider", "name"),
    [
        (DeepSeekProvider(), "deepseek"),
        (KimiProvider(), "kimi"),
        (QwenProvider(), "qwen"),
    ],
)
def test_the_newer_providers_satisfy_the_protocol(
    provider: Provider, name: str
) -> None:
    assert provider.name == name


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://chat.deepseek.com/share/0example0share0id", "deepseek"),
        ("https://www.kimi.ai/share/00000000-0000-4000-8000-000000000002", "kimi"),
        ("https://www.kimi.com/share/00000000-0000-4000-8000-000000000002", "kimi"),
        (
            "https://chat.qwen.ai/s/00000000-0000-4000-8000-000000000001?fev=0.3.11",
            "qwen",
        ),
    ],
)
def test_registry_detects_each_newer_provider_s_share_url(url: str, name: str) -> None:
    assert build_registry().detect(url).name == name


def test_perplexity_provider_satisfies_the_protocol() -> None:
    provider: Provider = PerplexityProvider()

    assert provider.name == "perplexity"


def test_registry_detects_a_perplexity_share_url() -> None:
    registry = build_registry()
    url = "https://www.perplexity.ai/search/00000000-0000-4000-8000-000000000001"

    assert registry.detect(url).name == "perplexity"
