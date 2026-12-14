import numpy as np
import pytest
from pydantic import BaseModel, ValidationError

from bglm.application.diagnosis import KIND_LABELS, ScreenDiagnosis, classify_screen


class FakeVlm:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def ask(self, image: np.ndarray, prompt: str, schema: type[BaseModel], adapter=None):
        self.prompts.append(prompt)
        return schema.model_validate({"kind": "dialog"})


def test_returns_the_kind_and_explains_every_choice_in_the_prompt() -> None:
    vlm = FakeVlm()

    kind = classify_screen(vlm, np.zeros((4, 4, 3), dtype=np.uint8))

    assert kind == "dialog"
    assert all(f"{name}: {label}" in vlm.prompts[0] for name, label in KIND_LABELS.items())


def test_a_kind_outside_the_choices_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ScreenDiagnosis.model_validate({"kind": "tap_here"})
