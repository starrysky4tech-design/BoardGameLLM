import pytest
from pydantic import ValidationError

from bglm.core.config import VlmConfig


def test_defaults_are_disabled_and_local() -> None:
    config = VlmConfig()

    assert not config.enabled
    assert config.base_url.startswith("http://127.0.0.1")


@pytest.mark.parametrize(
    "url", ["http://localhost:11434/v1", "http://[::1]:11434/v1", "https://127.0.0.1/v1"]
)
def test_local_hosts_are_allowed(url: str) -> None:
    assert VlmConfig(base_url=url).base_url == url


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.0.10:11434/v1",
        "https://api.example.com/v1",
        "http://127.0.0.1@example.com/v1",
        "http://localhost.example.com/v1",
        "ftp://127.0.0.1/v1",
        "127.0.0.1:11434",
    ],
)
def test_other_hosts_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        VlmConfig(base_url=url)


@pytest.mark.parametrize("timeout", [10.0, 600.0])
def test_timeout_bounds_are_inclusive(timeout: float) -> None:
    assert VlmConfig(timeout_sec=timeout).timeout_sec == timeout


@pytest.mark.parametrize("timeout", [9.9, 600.1])
def test_timeout_out_of_range_is_rejected(timeout: float) -> None:
    with pytest.raises(ValidationError):
        VlmConfig(timeout_sec=timeout)


def test_empty_model_is_rejected() -> None:
    with pytest.raises(ValidationError):
        VlmConfig(model="")
