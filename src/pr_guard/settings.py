"""
Loads config.toml and .env into the values entrypoints pass inward

Relative paths in config.toml resolve against the repository root, never the working directory
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ModelSettings:
    """The endpoint and sampling every reviewer call uses"""

    base_url: str
    model_id: str
    api_key: str
    temperature: float
    max_tokens: int
    concurrency: int
    context_tokens: int


def load_config(root: Path = ROOT) -> dict:
    """
    Reads config.toml and puts .env entries into the environment without overriding it

    Args:
        root: Repository root holding config.toml and .env.

    Returns:
        The parsed config.
    """
    env_file = root / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())
    return tomllib.loads((root / "config.toml").read_text())


def path(cfg: dict, section: str, key: str, root: Path = ROOT) -> Path:
    """
    Resolves one configured path against the repository root

    Args:
        cfg: Parsed config.
        section: Config section name.
        key: Key inside the section.
        root: Repository root.

    Returns:
        The absolute path.
    """
    return root / cfg[section][key]


def model_settings(cfg: dict) -> ModelSettings:
    """
    Reads the endpoint from [Model], taking any value named by a *_env key from the environment

    Args:
        cfg: Parsed config.

    Returns:
        The endpoint settings.

    Raises:
        ValueError: If no base URL or model id is set.
    """
    block = cfg["Model"]

    def value(key: str) -> str:
        env = block.get(f"{key}_env", "")
        return os.environ.get(env, "") if env else str(block.get(key, ""))

    base_url, model_id = value("base_url").rstrip("/"), value("model_id")
    if base_url and not base_url.endswith("/v1"):
        base_url += "/v1"
    if not base_url or not model_id:
        raise ValueError("MODEL_BASE_URL or MODEL_ID is unset in .env")
    return ModelSettings(
        base_url=base_url,
        model_id=model_id,
        api_key=value("api_key") or "none",
        temperature=cfg["Review"]["temperature"],
        max_tokens=cfg["Review"]["max_tokens"],
        concurrency=int(block.get("concurrency", 1)),
        context_tokens=int(block.get("context_tokens", 32768)),
    )
