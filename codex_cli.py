"""通过已登录的本机 Codex CLI 非交互调用；绝不使用 API。"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


class CodexError(RuntimeError):
    pass


class CodexCLI:
    def __init__(self, command: str = "codex", model: str | None = None, timeout: int = 600, cwd: Path | None = None):
        self.command = command
        self.model = model
        self.timeout = timeout
        self.cwd = cwd or Path.cwd()
        self._checked = False

    def _run_check(self, args: list[str], label: str) -> str:
        try:
            result = subprocess.run(
                [self.command, *args], capture_output=True, text=True, timeout=30, cwd=self.cwd
            )
        except FileNotFoundError as exc:
            raise CodexError("未找到 Codex CLI。请先安装 Codex，并确认 `codex --version` 可运行。") from exc
        except subprocess.TimeoutExpired as exc:
            raise CodexError(f"检查 Codex CLI {label} 时超时。") from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise CodexError(f"Codex CLI {label}失败：{detail}")
        return result.stdout + result.stderr

    def preflight(self) -> None:
        if self._checked:
            return
        if os.sep not in self.command and shutil.which(self.command) is None:
            raise CodexError("未找到 Codex CLI。请先安装 Codex，并确认 `codex --version` 可运行。")
        self._run_check(["--version"], "版本检查")
        help_text = self._run_check(["exec", "--help"], "非交互能力检查")
        if "--output-last-message" not in help_text or "--ephemeral" not in help_text:
            raise CodexError("当前 Codex CLI 不支持本程序需要的 `codex exec --ephemeral -o` 非交互方式，请升级 Codex CLI。")
        status = self._run_check(["login", "status"], "登录状态检查")
        if "logged in" not in status.lower():
            raise CodexError("Codex CLI 尚未登录。请先运行 `codex login`，本程序不会回退到 API。")
        self._checked = True

    def summarize(self, prompt: str) -> str:
        self.preflight()
        with tempfile.TemporaryDirectory(prefix="summarize-book-") as tmp:
            output = Path(tmp) / "last-message.txt"
            args = [
                self.command, "--ask-for-approval", "never", "exec", "--ephemeral",
                "--skip-git-repo-check", "--ignore-rules", "--sandbox", "read-only", "--color", "never",
                "-o", str(output),
            ]
            if self.model:
                args.extend(["--model", self.model])
            args.append("-")
            try:
                result = subprocess.run(
                    args, input=prompt, capture_output=True, text=True, timeout=self.timeout, cwd=self.cwd
                )
            except subprocess.TimeoutExpired as exc:
                raise CodexError(f"Codex 总结超时（{self.timeout} 秒）；进度已保存，可重新运行继续。") from exc
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise CodexError(f"Codex 非交互调用失败：{detail[-2000:]}")
            try:
                answer = output.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise CodexError("Codex 调用成功但没有产生最终文本。") from exc
            if not answer:
                raise CodexError("Codex 返回了空总结。")
            return _clean_answer(answer)


def _clean_answer(answer: str) -> str:
    answer = answer.strip()
    if answer.startswith("```") and answer.endswith("```"):
        lines = answer.splitlines()[1:-1]
        answer = "\n".join(lines).strip()
    # 防止偶发的 Markdown 外壳进入成品；只去格式符，不改写语义。
    paragraphs = []
    for block in answer.split("\n\n"):
        lines = []
        for line in block.splitlines():
            line = line.strip()
            line = line.lstrip("#").strip()
            line = re.sub(r"^(?:[-*+]\s+|\d+[.)、]\s*)", "", line)
            line = line.replace("**", "").replace("__", "").replace("`", "")
            if line:
                lines.append(line)
        if lines:
            paragraphs.append(" ".join(lines))
    return "\n\n".join(paragraphs).strip()
