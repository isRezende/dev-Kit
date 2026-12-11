"""Cliente mínimo sobre o GitHub CLI (`gh`), substituível em testes.

Usa `gh api` para tudo: autenticação, host (GHES) e proxy ficam com o `gh` do usuário.
Nunca lê nem imprime tokens.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Protocol


class GhError(RuntimeError):
    """Falha ao chamar o GitHub (mensagem já sanitizada para o usuário)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GitHub(Protocol):
    def api(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any: ...

    def repo(self) -> RepoInfo: ...


@dataclass(frozen=True, slots=True)
class RepoInfo:
    owner: str
    name: str
    default_branch: str
    private: bool

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


class GhCli:
    """Implementação real via subprocess. `cwd` deve estar dentro do repositório."""

    def __init__(self, cwd: str, timeout: int = 60) -> None:
        binary = shutil.which("gh")
        if binary is None:
            raise GhError("GitHub CLI (gh) não encontrado. Instale e rode `gh auth login`.")
        self._gh = binary
        self._cwd = cwd
        self._timeout = timeout

    def _run(self, args: list[str], stdin: str | None = None) -> str:
        try:
            result = subprocess.run(
                [self._gh, *args],
                cwd=self._cwd,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GhError(f"gh {args[0]} excedeu {self._timeout}s") from exc
        if result.returncode != 0:
            status = None
            for token in ("HTTP 404", "HTTP 403", "HTTP 422", "HTTP 409"):
                if token in result.stderr:
                    status = int(token.split()[1])
            raise GhError((result.stderr or result.stdout).strip()[:500], status)
        return result.stdout

    def api(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        args = ["api", "-X", method, path, "-H", "Accept: application/vnd.github+json"]
        if payload is not None:
            args += ["--input", "-"]
        out = self._run(args, json.dumps(payload) if payload is not None else None)
        return json.loads(out) if out.strip() else None

    def repo(self) -> RepoInfo:
        data = json.loads(self._run(["repo", "view", "--json", "owner,name,defaultBranchRef,isPrivate"]))
        return RepoInfo(
            owner=data["owner"]["login"],
            name=data["name"],
            default_branch=(data.get("defaultBranchRef") or {}).get("name") or "main",
            private=bool(data.get("isPrivate")),
        )
