from __future__ import annotations

from pathlib import Path

from dispatch_supervisor.config import DEFAULT_IMPLEMENTATION_MODEL, load_config


def test_low_and_medium_builder_default_to_qwen(tmp_path: Path) -> None:
    config_path = tmp_path / "supervisor.toml"
    config_path.write_text(
        """[models]
supervisor = "gpt"
planner = "opus"
builder_high = "sonnet"
builder_critical = "sonnet"
builder_architecture = "opus"
reviewer_default = "sonnet"
reviewer_critical = "opus"
""",
        encoding="utf-8",
    )

    config = load_config(config_path, tmp_path)

    assert config.models.builder_low == DEFAULT_IMPLEMENTATION_MODEL
    assert config.models.builder_medium == DEFAULT_IMPLEMENTATION_MODEL
