"""Prompts imutáveis, identificados por hash e registrados em ``prompts.lock.json``."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from exceptions import PromptLockError


@dataclass(frozen=True)
class PromptVersion:
    """Versão de um prompt."""

    prompt_id: str
    template: str
    sha256: str


def compute_prompt_hash(spec: dict[str, Any]) -> str:
    """Hash de tudo que altera a saída: template, modelo e parâmetros."""
    canonical = json.dumps({k: spec[k] for k in ("template", "model", "params")}, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _read_spec(prompts_dir: Path, prompt_id: str) -> dict[str, Any]:
    return yaml.safe_load((prompts_dir / f"{prompt_id}.yaml").read_text(encoding="utf-8"))


def _read_lock(prompts_dir: Path) -> dict[str, str]:
    path = prompts_dir / "prompts.lock.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_prompt(prompts_dir: Path, prompt_id: str) -> PromptVersion:
    """Carrega um prompt e confere o hash registrado.

    Raises
    ------
    PromptLockError
        Se o prompt não estiver registrado ou tiver sido alterado.
    """
    spec = _read_spec(prompts_dir, prompt_id)
    digest = compute_prompt_hash(spec)
    if _read_lock(prompts_dir).get(prompt_id) != digest:
        raise PromptLockError(
            f"Prompt {prompt_id} não confere com o lock. Versão nova: rode "
            f"'uv run python src/main.py release-prompt {prompt_id}'. Versão já lançada: não "
            "edite, crie a próxima."
        )
    return PromptVersion(prompt_id, spec["template"], digest)


def release_prompt(prompts_dir: Path, prompt_id: str) -> str:
    """Registra o hash de uma versão nova; recusa sobrescrever uma já lançada."""
    lock = _read_lock(prompts_dir)
    digest = compute_prompt_hash(_read_spec(prompts_dir, prompt_id))
    if lock.get(prompt_id, digest) != digest:
        raise PromptLockError(f"{prompt_id} já existe com outro conteúdo; crie a próxima versão.")
    lock[prompt_id] = digest
    (prompts_dir / "prompts.lock.json").write_text(
        json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return digest
