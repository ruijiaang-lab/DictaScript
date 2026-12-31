"""agent-desktop 适配层：macOS 上的无头（headless）GUI 自动化。

agent-desktop（Apache-2.0, https://github.com/vercel-labs/agent-desktop）用系统
辅助功能树给每个控件一个 ref，然后按 ref 做**语义操作**：AXPress / 设值 / 选择。

和"截图找坐标 + 模拟鼠标点击"的关键差别：
- 不移动指针、不切前台窗口（默认 headless），用户能继续用电脑
- 跨 Space 也能读写（辅助功能接口本身能看到别的桌面的窗口）
- 不受遮挡影响，也不需要坐标换算（Retina 2x 那套坑直接消失）
- 动作后工具会回报交付状态（delivered_verified / delivered_unverified / not_observed）

座舱里只认 ref，不认"屏幕坐标"——传坐标的路径一律交回给 desktop_ops/视觉，
因为 agent-desktop 的 ref 才是可验证的身份。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

# agent-desktop CLI 的位置：全局 npm 包里的二进制
_CANDIDATE_NAMES = ("agent-desktop", "agent-desktop-darwin-arm64", "agent-desktop-darwin-x64")


class AgentDesktopError(Exception):
    def __init__(self, code: str, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _cli_path() -> str | None:
    """找到 agent-desktop 可执行文件（npm 全局包或 PATH）。"""
    env = os.environ.get("AGENT_DESKTOP_BIN")
    if env and os.path.isfile(env):
        return env
    found = shutil.which("agent-desktop")
    if found:
        return found
    try:
        root = subprocess.run(
            ["npm", "root", "-g"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
    except Exception:
        root = ""
    if root:
        base = Path(root) / "agent-desktop" / "bin"
        for name in _CANDIDATE_NAMES:
            p = base / name
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    return None


def available() -> dict[str, Any]:
    """探测 agent-desktop 是否可用（含权限状态）。"""
    exe = _cli_path()
    if not exe:
        return {"available": False, "reason": "未安装 agent-desktop（npm i -g agent-desktop）"}
    out = _run(["status"], timeout=30)
    if not out.get("ok"):
        return {"available": False, "exePath": exe, "reason": out.get("error", {}).get("message", "status 失败")}
    data = out.get("data") or {}
    perms = data.get("permissions") or {}
    return {
        "available": True,
        "exePath": exe,
        "version": data.get("version") or out.get("version"),
        "permissions": perms,
        "session": data.get("session"),
        "platform": data.get("platform"),
    }


def _run(args: list[str], timeout: float = 60.0) -> dict[str, Any]:
    """执行 agent-desktop 命令并解析 JSON 输出。"""
    exe = _cli_path()
    if not exe:
        raise AgentDesktopError("E_AD_UNAVAILABLE", "未安装 agent-desktop")
    try:
        proc = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise AgentDesktopError("E_AD_TIMEOUT", f"agent-desktop 超时（{timeout}s）：{' '.join(args[:2])}")
    except Exception as exc:  # noqa: BLE001
        raise AgentDesktopError("E_AD_EXEC", f"agent-desktop 执行失败：{exc}")

    raw = (proc.stdout or "").strip()
    if not raw:
        err = (proc.stderr or "").strip()
        raise AgentDesktopError("E_AD_EMPTY", f"agent-desktop 没有输出：{err[:300]}")
    # 有些命令（如 --help）不是 JSON
    try:
        data = json.loads(raw)
    except Exception:
        raise AgentDesktopError("E_AD_PARSE", f"agent-desktop 输出不是 JSON：{raw[:300]}")
    if not data.get("ok"):
        err = data.get("error") or {}
        raise AgentDesktopError(
            str(err.get("code") or "E_AD_FAILED"),
            str(err.get("message") or "agent-desktop 调用失败"),
            err.get("details"),
        )
    return data


# ---------------------------- 读 ----------------------------

def list_windows(app: str | None = None) -> dict[str, Any]:
    """列出窗口（含其他 Space 的窗口）。"""
    args = ["list-windows"]
    if app:
        args += ["--app", app]
    data = _run(args, timeout=30)
    return {"windows": data.get("data") or []}


def snapshot(app: str | None = None, *, window_id: str | None = None,
             surface: str | None = None, compact: bool = True,
             root: str | None = None) -> dict[str, Any]:
    """抓辅助功能树，返回带 ref 的控件树。"""
    args = ["snapshot"]
    if app:
        args += ["--app", app]
    if window_id:
        args += ["--window-id", window_id]
    if surface:
        args += ["--surface", surface]
    if root:
        args += ["--root", root]
    if compact:
        args.append("--compact")
    data = _run(args, timeout=60)
    d = data.get("data") or {}
    return {
        "app": d.get("app"),
        "snapshotId": d.get("snapshot_id"),
        "refCount": d.get("ref_count"),
        "complete": d.get("complete"),
        "window": d.get("window"),
        "tree": d.get("tree"),
    }


def find(app: str | None = None, *, role: str | None = None, name: str | None = None,
         first: bool = False, window_id: str | None = None,
         root: str | None = None, surface: str | None = None) -> dict[str, Any]:
    """按 role/name 查找控件，返回带 ref 的匹配。"""
    args = ["find"]
    if app:
        args += ["--app", app]
    if role:
        args += ["--role", role]
    if name:
        args += ["--name", name]
    if window_id:
        args += ["--window-id", window_id]
    if root:
        args += ["--root", root]
    if surface:
        args += ["--surface", surface]
    if first:
        args.append("--first")
    data = _run(args, timeout=60)
    d = data.get("data") or {}
    return {"match": d.get("match"), "matches": d.get("matches"), "snapshotId": d.get("snapshot_id")}


def get(ref: str, *, prop: str | None = None) -> dict[str, Any]:
    """读取控件属性（value/title/bounds/role/states）。"""
    args = ["get", ref]
    if prop:
        args += ["--property", prop]
    data = _run(args, timeout=30)
    return data.get("data") or {}


def is_state(ref: str, *, prop: str = "enabled") -> dict[str, Any]:
    """检查控件状态（visible/enabled/checked/focused/expanded/selected）。"""
    data = _run(["is", ref, "--property", prop], timeout=30)
    return data.get("data") or {}


# ---------------------------- 写 ----------------------------

def _write_result(raw: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """统一写操作的回执：effect / delivery / retry 都在 data 里。"""
    d = raw.get("data") or {}
    disp = d.get("disposition") or {}
    out = {
        "ok": True,
        "effect": d.get("effect"),
        "delivery": disp.get("delivery"),
        "retry": disp.get("retry"),
        "steps": d.get("steps"),
    }
    out.update(extra)
    return out


def click(ref: str) -> dict[str, Any]:
    """按 ref 点击（AXPress 语义操作，不移动鼠标）。"""
    return _write_result(_run(["click", ref], timeout=60))


def set_value(ref: str, text: str) -> dict[str, Any]:
    """给控件设值（AXValue 语义写入，不抢焦点）。"""
    return _write_result(_run(["set-value", ref, str(text)], timeout=60))


def type_text(ref: str, text: str) -> dict[str, Any]:
    """向控件输入文本（语义输入）。"""
    return _write_result(_run(["type", ref, str(text)], timeout=60))


def select(ref: str, option: str) -> dict[str, Any]:
    """在下拉列表里选一个选项。"""
    return _write_result(_run(["select", ref, str(option)], timeout=60))


def toggle(ref: str) -> dict[str, Any]:
    """切换复选框/开关。"""
    return _write_result(_run(["toggle", ref], timeout=60))


def press(app: str, key: str) -> dict[str, Any]:
    """在应用里按一个键（headless 走无障碍动作）。"""
    data = _run(["press", key, "--app", app], timeout=60)
    return {"ok": True, "effect": data.get("effect"),
            "delivery": (data.get("disposition") or {}).get("delivery")}


def focus(ref: str) -> dict[str, Any]:
    """给控件设键盘焦点。"""
    return _write_result(_run(["focus", ref], timeout=60))


def screenshot(app: str, path: str, *, window_id: str | None = None) -> dict[str, Any]:
    """截某个应用的窗口图到文件。"""
    args = ["screenshot", "--app", app, path]
    if window_id:
        args += ["--window-id", window_id]
    data = _run(args, timeout=60)
    return {"ok": True, "path": path, "data": data.get("data")}
