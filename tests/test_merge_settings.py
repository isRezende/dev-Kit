from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "dev-squad" / "scripts"))

from merge_settings import main, merge


def test_user_scalars_win_and_lists_union() -> None:
    base = {"model": "x", "permissions": {"allow": ["Bash(a)"], "defaultMode": "acceptEdits"}}
    overlay = {
        "model": "y",
        "cleanupPeriodDays": 30,
        "permissions": {"allow": ["Bash(a)", "Bash(b)"], "defaultMode": "default"},
    }
    out = merge(base, overlay)
    assert out["model"] == "x"
    assert out["permissions"]["defaultMode"] == "acceptEdits"
    assert out["permissions"]["allow"] == ["Bash(a)", "Bash(b)"]
    assert out["cleanupPeriodDays"] == 30


def test_hooks_are_appended_once() -> None:
    group = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 guard.py"}]}
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "my.sh"}]}
    base = {"hooks": {"PreToolUse": [mine]}}
    once = merge(base, {"hooks": {"PreToolUse": [group]}})
    twice = merge(once, {"hooks": {"PreToolUse": [group]}})
    assert twice["hooks"]["PreToolUse"] == [mine, group]


def test_cli_is_idempotent(tmp_path: Path) -> None:
    kit = Path(__file__).resolve().parents[1] / "global" / "settings.json"
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"theme": "dark"}))
    assert main([str(target), str(kit)]) == 0
    first = target.read_text()
    assert main([str(target), str(kit)]) == 0
    assert target.read_text() == first
    data = json.loads(first)
    assert data["theme"] == "dark"
    assert "Read(~/.ssh/**)" in data["permissions"]["deny"]
