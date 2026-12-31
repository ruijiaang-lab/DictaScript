"""DictaScript —— Python 后端入口（由 Tauri 的 tauri-plugin-py-runtime 启动）。

能力分组：
- window.*   窗口枚举与窗口级操作（激活/最小化/最大化/关闭/移动缩放）
- uia.*      Windows UI Automation 元素级桌面自动化（树/查找/取点/点击/输入/读取/等待/模式）
- recorder.* 全局桌面操作录制（鼠标/滚轮/键盘 + 窗口上下文）
- ai.*       OpenAI 兼容接口：对话、连接测试、自然语言生成流程
- app.*      运行时信息
"""
import os
import platform
import sys
import time

# DPI 感知必须在导入 uiautomation 之前完成
from rpa_backend import common  # noqa: F401  （import 时已设置 DPI 感知）

common.ensure_dpi_aware()

from tauri_runtime import App, TauriError  # noqa: E402

from rpa_backend import agent_desktop as ad_mod  # noqa: E402
from rpa_backend import ai as ai_mod  # noqa: E402
from rpa_backend import browser as browser_mod  # noqa: E402
from rpa_backend import dbops  # noqa: E402
from rpa_backend import desktop_ops  # noqa: E402
from rpa_backend import dialogs  # noqa: E402
from rpa_backend import fsops  # noqa: E402
from rpa_backend import imageocr as imageocr_mod  # noqa: E402
from rpa_backend import mailops  # noqa: E402
from rpa_backend import officeops  # noqa: E402
from rpa_backend import procops  # noqa: E402
from rpa_backend import pyops  # noqa: E402
from rpa_backend import recorder as rec_mod  # noqa: E402
from rpa_backend import scheduler as scheduler_mod  # noqa: E402
from rpa_backend import sysops  # noqa: E402
from rpa_backend import uia as uia_mod  # noqa: E402
from rpa_backend import windows as win_mod  # noqa: E402
from rpa_backend.ai import AiError  # noqa: E402
from rpa_backend.browser import BrowserError  # noqa: E402
from rpa_backend.dbops import DbError  # noqa: E402
from rpa_backend.mailops import MailError  # noqa: E402
from rpa_backend.officeops import OfficeError  # noqa: E402
from rpa_backend.scheduler import SchedulerError  # noqa: E402
from rpa_backend.uia import UiaError  # noqa: E402
from rpa_backend.windows import WindowError  # noqa: E402

STARTED_AT = time.time()
APP_VERSION = os.environ.get("RPA_BACKEND_VERSION", "0.9.0")
# Nuitka standalone 不会设置 sys.frozen（那是 PyInstaller 的约定），而是给编译模块注入 __compiled__。
# 两种都认，界面/日志才能如实显示「Nuitka 加固运行时」还是「venv 脚本」。
IS_COMPILED = bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()

app = App()

CAPABILITIES = [
    "window",
    "uia",
    "fs",
    "dialog",
    "system",
    "desktop",
    "browser",
    "process",
    "python",
    "mail",
    "db",
    "office",
    "scheduler",
    "recorder",
    "ai",
]

COMMANDS = [
    "app.info",
    "app.ping",
    "window.list",
    "window.active",
    "window.info",
    "window.find",
    "window.activate",
    "window.minimize",
    "window.maximize",
    "window.restore",
    "window.close",
    "window.moveResize",
    "uia.tree",
    "uia.find",
    "uia.atPoint",
    "uia.focused",
    "uia.click",
    "uia.setValue",
    "uia.getText",
    "uia.getAttribute",
    "uia.focus",
    "uia.wait",
    "uia.exists",
    "uia.pattern",
    "uia.screenshot",
    "uia.pickAtCursor",
    "uia.accessibilityStatus",
    "uia.openAccessibilitySettings",
    "ad.status",
    "ad.windows",
    "ad.snapshot",
    "ad.find",
    "ad.get",
    "ad.is",
    "ad.click",
    "ad.setValue",
    "ad.type",
    "ad.select",
    "ad.toggle",
    "ad.press",
    "ad.focus",
    "ad.screenshot",
    "fs.exists",
    "fs.readFile",
    "fs.writeFile",
    "fs.copy",
    "fs.move",
    "fs.delete",
    "fs.mkdir",
    "fs.list",
    "fs.path",
    "dialog.openFile",
    "dialog.saveFile",
    "dialog.message",
    "dialog.confirm",
    "dialog.selectPath",
    "system.info",
    "system.runCommand",
    "system.clipboardRead",
    "system.clipboardWrite",
    "desktop.click",
    "desktop.drag",
    "desktop.keys",
    "desktop.hotkey",
    "desktop.scroll",
    "desktop.screenshot",
    "desktop.window",
    "browser.open",
    "browser.navigate",
    "browser.click",
    "browser.type",
    "browser.extract",
    "browser.executeJs",
    "browser.selectOption",
    "browser.screenshot",
    "browser.waitForElement",
    "browser.elementState",
    "browser.startPick",
    "browser.hover",
    "browser.drag",
    "browser.upload",
    "browser.download",
    "browser.handleDialog",
    "browser.waitForLoad",
    "browser.scroll",
    "browser.getHtml",
    "browser.getLinks",
    "browser.getFormFields",
    "browser.close",
    "browser.closeAll",
    "browser.getPages",
    "browser.setActive",
    "browser.getActivePage",
    "browser.pollEvents",
    "browser.status",
    "browser.externalPick",
    "browser.externalStatus",
    "process.start",
    "process.kill",
    "process.list",
    "python.detect",
    "python.run",
    "python.pipInstall",
    "python.pipList",
    "python.pipUninstall",
    "python.modulesDir",
    "python.openModulesDir",
    "system.notify",
    "flow.errorScreenshot",
    "flow.openErrorScreenshots",
    "mail.send",
    "mail.receive",
    "mail.attachments",
    "db.connect",
    "db.query",
    "db.close",
    "pdf.extractText",
    "pdf.merge",
    "pdf.split",
    "word.extractText",
    "word.create",
    "word.toPdf",
    "scheduler.list",
    "scheduler.create",
    "scheduler.update",
    "scheduler.remove",
    "scheduler.toggle",
    "scheduler.runNow",
    "scheduler.logs",
    "scheduler.readLog",
    "scheduler.clearLogs",
    "scheduler.revealLogs",
    "scheduler.pollEvents",
    "scheduler.runSource",
    "scheduler.runLog",
    "scheduler.runFinished",
    "scheduler.status",
    "recorder.start",
    "recorder.stop",
    "recorder.status",
    "recorder.clear",
    "ai.getConfig",
    "ai.setConfig",
    "ai.listModels",
    "ai.chat",
    "ai.testConnection",
    "ai.generateWorkflow",
]


def _err(exc: Exception) -> TauriError:
    if isinstance(exc, (UiaError, WindowError, AiError, BrowserError, MailError, DbError, OfficeError, SchedulerError)):
        return TauriError(exc.code, exc.message, getattr(exc, "data", None))
    # agent-desktop 有自己的错误码（STALE_REF / POLICY_DENIED / PERM_DENIED ...）
    ad_err = getattr(ad_mod, "AgentDesktopError", None)
    if ad_err is not None and isinstance(exc, ad_err):
        return TauriError(exc.code, exc.message, getattr(exc, "data", None))
    return TauriError("internal", f"{type(exc).__name__}: {exc}")


# ==================== app ====================
@app.command("app.info")
def app_info() -> dict:
    return {
        "name": "DictaScript",
        "version": APP_VERSION,
        "runtime": "tauri2 + tauri-plugin-py-runtime",
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "pid": os.getpid(),
        "startedAt": int(STARTED_AT * 1000),
        "uptimeMs": int((time.time() - STARTED_AT) * 1000),
        "capabilities": CAPABILITIES,
        "commands": COMMANDS,
        "frozen": IS_COMPILED,
        "compiledBy": "nuitka" if IS_COMPILED and not getattr(sys, "frozen", False) else ("pyinstaller" if getattr(sys, "frozen", False) else ""),
        "aiConfigPath": ai_mod.config_path(),
    }


@app.command("app.ping")
def app_ping() -> dict:
    return {"ok": True, "pong": int(time.time() * 1000)}


# ==================== window ====================
@app.command("window.list")
def window_list(visible_only: bool = True, title_only: bool = False, min_width: int = 0, min_height: int = 0) -> dict:
    try:
        return {
            "windows": win_mod.list_windows(
                visible_only=visible_only,
                title_only=title_only,
                min_width=max(0, int(min_width)),
                min_height=max(0, int(min_height)),
            ),
            "active": win_mod.active_window(),
        }
    except Exception as exc:
        raise _err(exc)


@app.command("window.active")
def window_active() -> dict:
    try:
        return {"window": win_mod.active_window()}
    except Exception as exc:
        raise _err(exc)


@app.command("window.info")
def window_info(hwnd: int) -> dict:
    try:
        return {"window": win_mod.get_window_info(int(hwnd))}
    except Exception as exc:
        raise _err(exc)


@app.command("window.find")
def window_find(process_name: str = "", title_contains: str = "", title_exact: str = "", class_name: str = "") -> dict:
    try:
        return {"windows": win_mod.find_windows(process_name, title_contains, title_exact, class_name)}
    except Exception as exc:
        raise _err(exc)


@app.command("window.activate")
def window_activate(hwnd: int, timeout_ms: int = 800) -> dict:
    try:
        return {"window": win_mod.activate(int(hwnd), timeout_ms=max(100, int(timeout_ms)))}
    except Exception as exc:
        raise _err(exc)


@app.command("window.minimize")
def window_minimize(hwnd: int) -> dict:
    try:
        return {"window": win_mod.minimize(int(hwnd))}
    except Exception as exc:
        raise _err(exc)


@app.command("window.maximize")
def window_maximize(hwnd: int) -> dict:
    try:
        return {"window": win_mod.maximize(int(hwnd))}
    except Exception as exc:
        raise _err(exc)


@app.command("window.restore")
def window_restore(hwnd: int) -> dict:
    try:
        return {"window": win_mod.restore(int(hwnd))}
    except Exception as exc:
        raise _err(exc)


@app.command("window.close")
def window_close(hwnd: int, wait_ms: int = 500) -> dict:
    try:
        return win_mod.close_window(int(hwnd), wait_ms=wait_ms)
    except Exception as exc:
        raise _err(exc)


@app.command("window.moveResize")
def window_move_resize(hwnd: int, x: int, y: int, width: int, height: int) -> dict:
    try:
        return {"window": win_mod.move_resize(int(hwnd), int(x), int(y), int(width), int(height))}
    except Exception as exc:
        raise _err(exc)


# ==================== uia ====================
@app.command("uia.tree")
def uia_tree(hwnd: int, max_depth: int = 4, max_children: int = 40, max_nodes: int = 600, with_patterns: bool = False) -> dict:
    try:
        return uia_mod.tree(int(hwnd), max_depth=max_depth, max_children=max_children, max_nodes=max_nodes, with_patterns=with_patterns)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.find")
def uia_find(hwnd: int, locator: dict, max_depth: int = 8, limit: int = 10, max_nodes: int = 3000) -> dict:
    try:
        return uia_mod.find(int(hwnd), locator, max_depth=max_depth, limit=limit, max_nodes=max_nodes)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.atPoint")
def uia_at_point(x: int, y: int) -> dict:
    try:
        return uia_mod.at_point(int(x), int(y))
    except Exception as exc:
        raise _err(exc)


@app.command("uia.focused")
def uia_focused() -> dict:
    """当前焦点元素的只读描述符（录制“输入/按键”时用来锚定目标控件）。"""
    try:
        return uia_mod.focused()
    except Exception as exc:
        raise _err(exc)


@app.command("uia.click")
def uia_click(
    element: dict | None = None,
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
    click_count: int = 1,
    mode: str = "auto",
    activate: bool = True,
) -> dict:
    try:
        return uia_mod.click(element, x, y, button=button, click_count=click_count, mode=mode, activate=activate)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.setValue")
def uia_set_value(element: dict, text: str, mode: str = "auto", clear: bool = True, activate: bool = True) -> dict:
    try:
        return uia_mod.set_value(element, text, mode=mode, clear=clear, activate=activate)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.getText")
def uia_get_text(element: dict, mode: str = "auto", max_length: int = 20000) -> dict:
    try:
        return uia_mod.get_text(element, mode=mode, max_length=max_length)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.getAttribute")
def uia_get_attribute(element: dict) -> dict:
    try:
        return uia_mod.get_attribute(element)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.focus")
def uia_focus(element: dict, activate: bool = True) -> dict:
    try:
        return uia_mod.focus(element, activate=activate)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.wait")
def uia_wait(element: dict, timeout_sec: float = 5.0, interval_ms: int = 250, state: str = "exists") -> dict:
    try:
        return uia_mod.wait_element(element, timeout_sec=timeout_sec, interval_ms=interval_ms, state=state)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.exists")
def uia_exists(element: dict, state: str = "exists") -> dict:
    try:
        return uia_mod.inspect_existing(element, state=state)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.pattern")
def uia_pattern(element: dict, action: str, activate: bool = True) -> dict:
    try:
        return uia_mod.pattern_action(element, action, activate=activate)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.screenshot")
def uia_screenshot(element: dict | None = None, hwnd: int | None = None, save_path: str = "") -> dict:
    try:
        return uia_mod.screenshot(element, hwnd=int(hwnd) if hwnd else None, save_path=save_path or "")
    except Exception as exc:
        raise _err(exc)


@app.command("uia.pickAtCursor")
def uia_pick_at_cursor(delay_ms: int = 3000) -> dict:
    try:
        return uia_mod.pick_at_cursor(delay_ms=delay_ms)
    except Exception as exc:
        raise _err(exc)


@app.command("uia.accessibilityStatus")
def uia_accessibility_status() -> dict:
    try:
        return uia_mod.accessibility_status()
    except Exception as exc:
        raise _err(exc)


@app.command("uia.openAccessibilitySettings")
def uia_open_accessibility_settings() -> dict:
    try:
        return uia_mod.open_accessibility_settings()
    except Exception as exc:
        raise _err(exc)


# ==================== agent-desktop（语义化 GUI 自动化，macOS 无头） ====================
@app.command("ad.status")
def ad_status() -> dict:
    try:
        return ad_mod.available()
    except Exception as exc:
        raise _err(exc)


@app.command("ad.windows")
def ad_windows(app: str = "") -> dict:
    try:
        return ad_mod.list_windows(app or None)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.snapshot")
def ad_snapshot(app: str = "", window_id: str = "", surface: str = "",
                root: str = "", compact: bool = True) -> dict:
    try:
        return ad_mod.snapshot(app or None, window_id=window_id or None,
                               surface=surface or None, root=root or None, compact=compact)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.find")
def ad_find(app: str = "", role: str = "", name: str = "", window_id: str = "",
            root: str = "", surface: str = "", first: bool = False) -> dict:
    try:
        return ad_mod.find(app or None, role=role or None, name=name or None,
                           first=first, window_id=window_id or None,
                           root=root or None, surface=surface or None)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.get")
def ad_get(ref: str, prop: str = "") -> dict:
    try:
        return ad_mod.get(ref, prop=prop or None)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.is")
def ad_is(ref: str, prop: str = "enabled") -> dict:
    try:
        return ad_mod.is_state(ref, prop=prop)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.click")
def ad_click(ref: str) -> dict:
    try:
        return ad_mod.click(ref)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.setValue")
def ad_set_value(ref: str, text: str) -> dict:
    try:
        return ad_mod.set_value(ref, text)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.type")
def ad_type(ref: str, text: str) -> dict:
    try:
        return ad_mod.type_text(ref, text)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.select")
def ad_select(ref: str, option: str) -> dict:
    try:
        return ad_mod.select(ref, option)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.toggle")
def ad_toggle(ref: str) -> dict:
    try:
        return ad_mod.toggle(ref)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.press")
def ad_press(app: str, key: str) -> dict:
    try:
        return ad_mod.press(app, key)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.focus")
def ad_focus(ref: str) -> dict:
    try:
        return ad_mod.focus(ref)
    except Exception as exc:
        raise _err(exc)


@app.command("ad.screenshot")
def ad_screenshot(app: str, path: str, window_id: str = "") -> dict:
    try:
        return ad_mod.screenshot(app, path, window_id=window_id or None)
    except Exception as exc:
        raise _err(exc)


# ==================== fs ====================
@app.command("fs.exists")
def fs_exists(path: str) -> dict:
    try:
        return fsops.exists(path)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.readFile")
def fs_read_file(path: str, encoding: str = "utf-8") -> str:
    try:
        return fsops.read_file(path, encoding)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.writeFile")
def fs_write_file(path: str, content: str, encoding: str = "utf-8", mode: str = "overwrite") -> dict:
    try:
        return fsops.write_file(path, content, encoding=encoding, mode=mode)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.copy")
def fs_copy(source: str, target: str, overwrite: bool = True) -> dict:
    try:
        return fsops.copy(source, target, overwrite=overwrite)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.move")
def fs_move(source: str, target: str, overwrite: bool = True) -> dict:
    try:
        return fsops.move(source, target, overwrite=overwrite)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.delete")
def fs_delete(path: str, use_trash: bool = False) -> dict:
    try:
        return fsops.delete(path, use_trash=use_trash)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.mkdir")
def fs_mkdir(path: str, recursive: bool = True) -> dict:
    try:
        return fsops.mkdir(path, recursive=recursive)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.list")
def fs_list(path: str, filter: str = "", recursive: bool = False) -> dict:
    try:
        return fsops.list_dir(path, filter_pattern=filter, recursive=recursive)
    except Exception as exc:
        raise _err(exc)


@app.command("fs.path")
def fs_path(operation: str, path1: str = "", path2: str = "") -> dict:
    try:
        return fsops.path_op(operation, path1, path2)
    except Exception as exc:
        raise _err(exc)


# ==================== dialog ====================
@app.command("dialog.openFile")
def dialog_open_file(default_name: str = "") -> dict:
    try:
        return dialogs.open_file(default_name=default_name or "")
    except Exception as exc:
        raise _err(exc)


@app.command("dialog.saveFile")
def dialog_save_file(default_name: str = "workflow.json") -> dict:
    try:
        return dialogs.save_file(default_name=default_name or "workflow.json")
    except Exception as exc:
        raise _err(exc)


@app.command("dialog.message")
def dialog_message(type: str = "info", title: str = "提示", message: str = "") -> dict:
    try:
        return dialogs.message_box(type, title, message)
    except Exception as exc:
        raise _err(exc)


@app.command("dialog.confirm")
def dialog_confirm(title: str = "请确认", message: str = "") -> bool:
    try:
        return dialogs.confirm(title, message)
    except Exception as exc:
        raise _err(exc)


@app.command("dialog.selectPath")
def dialog_select_path(mode: str = "openFile", title: str = "请选择", filters: list[dict] = [], default_path: str = "") -> dict:
    try:
        return dialogs.select_path(mode=mode, title=title, filters=filters or [], default_path=default_path or "")
    except Exception as exc:
        raise _err(exc)


# ==================== system ====================
@app.command("system.info")
def system_info() -> dict:
    try:
        return sysops.system_info()
    except Exception as exc:
        raise _err(exc)


@app.command("system.runCommand")
def system_run_command(command: str, work_dir: str = "", timeout_sec: int = 30) -> dict:
    try:
        return sysops.run_command(command, work_dir=work_dir, timeout_sec=timeout_sec)
    except Exception as exc:
        raise _err(exc)


@app.command("system.clipboardRead")
def system_clipboard_read() -> str:
    try:
        return sysops.clipboard_read()
    except Exception as exc:
        raise _err(exc)


@app.command("system.clipboardWrite")
def system_clipboard_write(text: str) -> dict:
    try:
        return sysops.clipboard_write(text)
    except Exception as exc:
        raise _err(exc)


@app.command("system.notify")
def system_notify(title: str = "DictaScript", message: str = "") -> bool:
    try:
        return sysops.notify(title, message)
    except Exception as exc:
        raise _err(exc)


# ==================== flow（失败截图留证） ====================
@app.command("flow.errorScreenshot")
def flow_error_screenshot(node_label: str = "") -> str | None:
    try:
        return sysops.capture_error_screenshot(node_label or "")
    except Exception as exc:
        raise _err(exc)


@app.command("flow.openErrorScreenshots")
def flow_open_error_screenshots() -> dict:
    try:
        return sysops.open_error_screenshots()
    except Exception as exc:
        raise _err(exc)


# ==================== mail（SMTP 发送 / IMAP 收取 / 附件下载） ====================
@app.command("mail.send")
def mail_send(opts: dict = {}) -> dict:
    try:
        return mailops.send_mail(opts or {})
    except Exception as exc:
        raise _err(exc)


@app.command("mail.receive")
def mail_receive(opts: dict = {}) -> dict:
    try:
        return mailops.receive_mail(opts or {})
    except Exception as exc:
        raise _err(exc)


@app.command("mail.attachments")
def mail_attachments(opts: dict = {}) -> dict:
    try:
        return mailops.download_attachments(opts or {})
    except Exception as exc:
        raise _err(exc)


# ==================== db（连接 / 执行 SQL / 断开） ====================
@app.command("db.connect")
def db_connect(config: dict = {}) -> dict:
    try:
        return dbops.connect(config or {})
    except Exception as exc:
        raise _err(exc)


@app.command("db.query")
def db_query(handle: str, sql_text: str, params: list = []) -> dict:
    try:
        return dbops.query(handle, sql_text, params or [])
    except Exception as exc:
        raise _err(exc)


@app.command("db.close")
def db_close(handle: str) -> dict:
    try:
        return dbops.close(handle)
    except Exception as exc:
        raise _err(exc)


# ==================== office（PDF / Word） ====================
@app.command("pdf.extractText")
def pdf_extract_text(file_path: str) -> dict:
    try:
        return officeops.pdf_extract_text(file_path)
    except Exception as exc:
        raise _err(exc)


@app.command("pdf.merge")
def pdf_merge(paths: str = "", out_path: str = "") -> dict:
    try:
        return officeops.pdf_merge(paths, out_path)
    except Exception as exc:
        raise _err(exc)


@app.command("pdf.split")
def pdf_split(file_path: str = "", out_dir: str = "", mode: str = "each", range: str = "") -> dict:
    try:
        return officeops.pdf_split(file_path, out_dir, mode, range)
    except Exception as exc:
        raise _err(exc)


@app.command("word.extractText")
def word_extract_text(file_path: str = "", format: str = "text") -> dict:
    try:
        return officeops.word_extract_text(file_path, format)
    except Exception as exc:
        raise _err(exc)


@app.command("word.create")
def word_create(file_path: str = "", content: str = "", title: str = "") -> dict:
    try:
        return officeops.word_create(file_path, content, title)
    except Exception as exc:
        raise _err(exc)


@app.command("word.toPdf")
def word_to_pdf(file_path: str = "", out_path: str = "") -> dict:
    try:
        return officeops.word_to_pdf(file_path, out_path)
    except Exception as exc:
        raise _err(exc)


# ==================== process（启动程序 / 结束进程 / 进程列表） ====================
@app.command("process.start")
def process_start(file_path: str, args: str = "", work_dir: str = "", wait_for_exit: bool = False, window_style: str = "normal") -> dict:
    try:
        return procops.start(file_path, args=args, work_dir=work_dir, wait_for_exit=wait_for_exit, window_style=window_style)
    except Exception as exc:
        raise _err(exc)


@app.command("process.kill")
def process_kill(target: str) -> dict:
    try:
        return procops.kill(target)
    except Exception as exc:
        raise _err(exc)


@app.command("process.list")
def process_list(name_filter: str = "") -> dict:
    try:
        return procops.list_processes(name_filter=name_filter)
    except Exception as exc:
        raise _err(exc)


# ==================== python（探测解释器 / 运行脚本 / pip / 模块目录） ====================
@app.command("python.detect")
def python_detect(interpreter: str = "auto", interpreter_path: str = "", refresh: bool = False) -> dict:
    try:
        return pyops.detect(interpreter, interpreter_path, refresh)
    except Exception as exc:
        raise _err(exc)


@app.command("python.run")
def python_run(
    interpreter: str = "auto",
    interpreter_path: str = "",
    refresh_interpreter: bool = False,
    source: str = "script",
    script_path: str = "",
    code: str = "",
    args: str = "",
    work_dir: str = "",
    module_dirs: str = "",
    stdin: str | None = None,
    timeout_sec: float = 300,
) -> dict:
    try:
        req = {
            "interpreter": interpreter,
            "interpreterPath": interpreter_path,
            "refreshInterpreter": refresh_interpreter,
            "source": source,
            "scriptPath": script_path,
            "code": code,
            "args": args,
            "workDir": work_dir,
            "moduleDirs": module_dirs,
            "stdin": stdin,
            "timeoutSec": timeout_sec,
        }
        return pyops.run(req)
    except Exception as exc:
        raise _err(exc)


@app.command("python.pipInstall")
def python_pip_install(
    interpreter: str = "auto",
    interpreter_path: str = "",
    packages: list[str] = [],
    requirements: str = "",
    upgrade: bool = False,
    user_site: bool = False,
    mirror_url: str = "",
    timeout_sec: float = 600,
) -> dict:
    try:
        return pyops.pip_install({
            "interpreter": interpreter,
            "interpreterPath": interpreter_path,
            "packages": packages,
            "requirements": requirements,
            "upgrade": upgrade,
            "userSite": user_site,
            "mirrorUrl": mirror_url,
            "timeoutSec": timeout_sec,
        })
    except Exception as exc:
        raise _err(exc)


@app.command("python.pipList")
def python_pip_list(interpreter: str = "auto", interpreter_path: str = "") -> dict:
    try:
        return pyops.pip_list({"interpreter": interpreter, "interpreterPath": interpreter_path})
    except Exception as exc:
        raise _err(exc)


@app.command("python.pipUninstall")
def python_pip_uninstall(
    interpreter: str = "auto",
    interpreter_path: str = "",
    packages: list[str] = [],
    requirements: str = "",
    timeout_sec: float = 300,
) -> dict:
    try:
        return pyops.pip_uninstall({
            "interpreter": interpreter,
            "interpreterPath": interpreter_path,
            "packages": packages,
            "requirements": requirements,
            "timeoutSec": timeout_sec,
        })
    except Exception as exc:
        raise _err(exc)


@app.command("python.modulesDir")
def python_modules_dir() -> dict:
    try:
        return {"dir": pyops.ensure_modules_dir()}
    except Exception as exc:
        raise _err(exc)


@app.command("python.openModulesDir")
def python_open_modules_dir() -> dict:
    try:
        return pyops.open_modules_dir()
    except Exception as exc:
        raise _err(exc)


# ==================== desktop（兼容旧「鼠标键盘 / 窗口 / 截图」组件） ====================
@app.command("desktop.click")
def desktop_click(
    x: float = 0,
    y: float = 0,
    button: str = "left",
    click_type: str = "click",
    click_count: int = 1,
    duration: int = 0,
) -> dict:
    try:
        return desktop_ops.click(x, y, button=button, click_type=click_type, click_count=click_count, duration=duration)
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.drag")
def desktop_drag(
    x1: float,
    y1: float,
    x2: float = 0,
    y2: float = 0,
    button: str = "left",
    duration_ms: int = 500,
    hold_ms: int = 80,
    points: list | None = None,
) -> dict:
    try:
        result = desktop_ops.drag(x1, y1, x2, y2, button=button, duration_ms=duration_ms,
                                  hold_ms=hold_ms, points=points)
        if result.get("released") is not True:
            return {**result, "success": False, "released": False,
                    "error": result.get("error") or "拖拽抬键未确认，请先检查鼠标按键状态"}
        return result
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.keys")
def desktop_keys(text: str) -> dict:
    try:
        return desktop_ops.keys(text)
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.hotkey")
def desktop_hotkey(keys: str) -> dict:
    try:
        return desktop_ops.hotkey(keys)
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.scroll")
def desktop_scroll(x: float = 0, y: float = 0, direction: str = "down", amount: int = 3) -> dict:
    try:
        return desktop_ops.scroll(x, y, direction=direction, amount=amount)
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.screenshot")
def desktop_screenshot() -> dict:
    try:
        return desktop_ops.screenshot()
    except Exception as exc:
        raise _err(exc)


@app.command("desktop.window")
def desktop_window(action: str = "maximize", title: str = "") -> dict:
    try:
        return desktop_ops.window_action(action, title=title)
    except Exception as exc:
        raise _err(exc)


# ==================== browser（Playwright；对应桌面桥接的 browser:* 命令） ====================
@app.command("browser.open")
def browser_open(url: str, kind: str = "internal", headless: bool = False, timeout: int = 30, new_tab: bool = True) -> dict:
    try:
        return browser_mod.open_page(url, kind=kind, headless=headless, timeout=timeout, new_tab=new_tab)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.navigate")
def browser_navigate(page_id: str, url: str, wait_until: str = "load") -> dict:
    try:
        return browser_mod.navigate(page_id, url, wait_until=wait_until)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.click")
def browser_click(page_id: str, selector: str, click_type: str = "click", selector_type: str = "css", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.click(page_id, selector, click_type=click_type, selector_type=selector_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.type")
def browser_type(page_id: str, selector: str, text: str, delay: int = 0, selector_type: str = "css", clear_first: bool = True, index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.type_text(page_id, selector, text, delay=delay, selector_type=selector_type, clear_first=clear_first, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.extract")
def browser_extract(page_id: str, selector: str, attribute: str = "text", selector_type: str = "css", extract_all: bool = False, index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.extract(page_id, selector, attribute=attribute, selector_type=selector_type, extract_all=extract_all, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.executeJs")
def browser_execute_js(page_id: str, code: str) -> dict:
    try:
        return browser_mod.execute_js(page_id, code)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.selectOption")
def browser_select_option(page_id: str, selector: str, select_by: str = "value", value: str = "", selector_type: str = "css", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.select_option(page_id, selector, select_by=select_by, value=value, selector_type=selector_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.screenshot")
def browser_screenshot(page_id: str, full_page: bool = False, selector: str = "", index: float = 1, frame_selector: str = "") -> dict:
    try:
        return browser_mod.screenshot(page_id, full_page=full_page, selector=selector, index=index, frame_selector=frame_selector)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.waitForElement")
def browser_wait_for_element(page_id: str, selector: str, timeout: int = 10000, selector_type: str = "css", wait_type: str = "visible", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.wait_for_element(page_id, selector, timeout=timeout, selector_type=selector_type, wait_type=wait_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.elementState")
def browser_element_state(page_id: str, selector: str, selector_type: str = "css", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.element_state(page_id, selector, selector_type=selector_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.startPick")
def browser_start_pick(page_id: str) -> dict:
    try:
        return browser_mod.start_pick(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.hover")
def browser_hover(page_id: str, selector: str, selector_type: str = "css", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.hover(page_id, selector, selector_type=selector_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.drag")
def browser_drag(page_id: str, source: str, target: str, selector_type: str = "css", source_index: float = 1, target_index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.drag(page_id, source, target, selector_type=selector_type, source_index=source_index, target_index=target_index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.upload")
def browser_upload(page_id: str, selector: str, file_paths: str, selector_type: str = "css", index: float = 1, frame_sel: str = "") -> dict:
    try:
        return browser_mod.upload(page_id, selector, file_paths, selector_type=selector_type, index=index, frame_sel=frame_sel)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.download")
def browser_download(page_id: str, trigger_selector: str = "", trigger_selector_type: str = "css", trigger_index: float = 1, frame_sel: str = "", save_path: str = "", timeout_sec: int = 120) -> dict:
    try:
        return browser_mod.download(
            page_id,
            trigger_selector=trigger_selector,
            trigger_selector_type=trigger_selector_type,
            trigger_index=trigger_index,
            frame_sel=frame_sel,
            save_path=save_path,
            timeout_sec=timeout_sec,
        )
    except Exception as exc:
        raise _err(exc)


@app.command("browser.handleDialog")
def browser_handle_dialog(page_id: str, action: str = "accept", prompt_text: str = "", timeout: int = 5000) -> dict:
    try:
        return browser_mod.handle_dialog(page_id, action=action, prompt_text=prompt_text, timeout=timeout)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.waitForLoad")
def browser_wait_for_load(page_id: str, state: str = "load", timeout: int = 30000) -> dict:
    try:
        return browser_mod.wait_for_load(page_id, state=state, timeout=timeout)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.scroll")
def browser_scroll(page_id: str, direction: str = "down", amount: int = 3) -> dict:
    try:
        return browser_mod.scroll(page_id, direction=direction, amount=amount)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.getHtml")
def browser_get_html(page_id: str) -> str:
    try:
        return browser_mod.get_html(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.getLinks")
def browser_get_links(page_id: str) -> list:
    try:
        return browser_mod.get_links(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.getFormFields")
def browser_get_form_fields(page_id: str) -> list:
    try:
        return browser_mod.get_form_fields(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.close")
def browser_close(page_id: str) -> dict:
    try:
        return browser_mod.close_page(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.closeAll")
def browser_close_all() -> dict:
    try:
        return browser_mod.close_all()
    except Exception as exc:
        raise _err(exc)


@app.command("browser.getPages")
def browser_get_pages() -> list:
    try:
        return browser_mod.get_pages()
    except Exception as exc:
        raise _err(exc)


@app.command("browser.setActive")
def browser_set_active(page_id: str) -> dict:
    try:
        return browser_mod.set_active(page_id)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.getActivePage")
def browser_get_active_page() -> dict | None:
    try:
        return browser_mod.get_active_page()
    except Exception as exc:
        raise _err(exc)


@app.command("browser.pollEvents")
def browser_poll_events(since: int = 0) -> dict:
    try:
        return browser_mod.poll_events(since=since)
    except Exception as exc:
        raise _err(exc)


@app.command("browser.status")
def browser_status() -> dict:
    try:
        return browser_mod.status()
    except Exception as exc:
        raise _err(exc)


@app.command("browser.externalStatus")
def browser_external_status() -> dict:
    try:
        return browser_mod.external_status()
    except Exception as exc:
        raise _err(exc)


@app.command("browser.externalPick")
def browser_external_pick(url: str = "", kind: str = "", timeout_sec: int = 180, headless: bool = False) -> dict:
    try:
        return browser_mod.external_pick(url=url, kind=kind, timeout_sec=timeout_sec, headless=headless)
    except Exception as exc:
        raise _err(exc)


# ==================== scheduler（定时任务：调度 / 日志 / 重试 / 事件） ====================
def _sched():
    s = scheduler_mod.scheduler
    # 兜底：正常由 ready 钩子启动；若命令先到（如测试里手动调用），保证调度线程已启动
    try:
        s.start()
    except Exception:
        pass
    return s


@app.command("scheduler.list")
def scheduler_list() -> list:
    try:
        return _sched().list_tasks()
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.create")
def scheduler_create(task: dict = {}) -> dict:
    try:
        return _sched().create(task)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.update")
def scheduler_update(id: str, patch: dict = {}) -> dict | None:
    try:
        return _sched().update(id, patch)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.remove")
def scheduler_remove(id: str) -> dict:
    try:
        return _sched().remove(id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.toggle")
def scheduler_toggle(id: str, enabled: bool) -> dict | None:
    try:
        return _sched().toggle(id, enabled)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.runNow")
def scheduler_run_now(id: str) -> dict:
    try:
        return _sched().run_now(id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.logs")
def scheduler_logs(id: str) -> dict:
    try:
        return _sched().list_run_logs(id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.readLog")
def scheduler_read_log(file: str) -> dict:
    try:
        return _sched().read_run_log(file)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.clearLogs")
def scheduler_clear_logs(id: str) -> dict:
    try:
        return _sched().clear_run_logs(id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.revealLogs")
def scheduler_reveal_logs(id: str) -> bool:
    try:
        return _sched().reveal_run_logs(id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.pollEvents")
def scheduler_poll_events(since: int = 0) -> dict:
    try:
        return _sched().poll_events(since)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.runSource")
def scheduler_run_source(run_id: str) -> dict | None:
    try:
        return _sched().run_source(run_id)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.runLog")
def scheduler_run_log(run_id: str, line: str) -> bool:
    try:
        return _sched().append_log(run_id, line)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.runFinished")
def scheduler_run_finished(run_id: str, success: bool, message: str = "") -> dict:
    try:
        return _sched().finish_run(run_id, success, message)
    except Exception as exc:
        raise _err(exc)


@app.command("scheduler.status")
def scheduler_status() -> dict:
    try:
        return _sched().status()
    except Exception as exc:
        raise _err(exc)


# ==================== recorder ====================
@app.command("recorder.start")
def recorder_start(include_mouse: bool = True, include_keyboard: bool = True, include_scroll: bool = True) -> dict:
    try:
        return rec_mod.recorder.start(include_mouse=include_mouse, include_keyboard=include_keyboard, include_scroll=include_scroll)
    except Exception as exc:
        raise _err(exc)


@app.command("recorder.stop")
def recorder_stop() -> dict:
    try:
        return rec_mod.recorder.stop()
    except Exception as exc:
        raise _err(exc)


@app.command("recorder.status")
def recorder_status() -> dict:
    try:
        return rec_mod.recorder.status()
    except Exception as exc:
        raise _err(exc)


@app.command("recorder.clear")
def recorder_clear() -> dict:
    try:
        return rec_mod.recorder.clear()
    except Exception as exc:
        raise _err(exc)


# ==================== ai ====================
@app.command("ai.getConfig")
def ai_get_config() -> dict:
    try:
        return ai_mod.public_config()
    except Exception as exc:
        raise _err(exc)


@app.command("ai.setConfig")
def ai_set_config(config: dict) -> dict:
    try:
        return ai_mod.set_config(config or {})
    except Exception as exc:
        raise _err(exc)


@app.command("ai.listModels")
def ai_list_models(base_url: str = "", api_key: str = "") -> dict:
    """读 OpenAI 兼容 GET /models，返回可选的模型 ID（不返回 Key）。"""
    try:
        return ai_mod.list_models(base_url=base_url, api_key=api_key)
    except Exception as exc:
        raise _err(exc)


@app.command("ai.chat")
def ai_chat(
    prompt: str,
    system: str = "",
    history: list[dict] = [],
    temperature: float | None = None,
    timeout_sec: int | None = None,
    max_tokens: int | None = None,
) -> dict:
    try:
        return ai_mod.chat(prompt, system=system, history=history or [], temperature=temperature, timeout_sec=timeout_sec, max_tokens=max_tokens)
    except Exception as exc:
        raise _err(exc)


@app.command("ai.testConnection")
def ai_test_connection() -> dict:
    try:
        return ai_mod.test_connection()
    except Exception as exc:
        raise _err(exc)


@app.command("ai.generateWorkflow")
def ai_generate_workflow(instruction: str, activities: list[dict] = [], current_workflow: dict | None = None, inspect_page: bool = True) -> dict:
    try:
        return ai_mod.generate_workflow(instruction, activities=activities or [], current_workflow=current_workflow, inspect_page=inspect_page)
    except Exception as exc:
        raise _err(exc)


@app.command("image.ocr")
def image_ocr(image_base64: str = "", language: str = "chi_sim+eng") -> dict:
    """Local ddddocr classification (generic OCR only; no captcha automation)."""
    return imageocr_mod.ocr_image(image_base64, language=language)


@app.on("ready")
async def _on_ready():
    print(f"[rpa_backend] ready pid={os.getpid()} python={platform.python_version()} compiled={IS_COMPILED}", flush=True)
    try:
        scheduler_mod.scheduler.start()
    except Exception as exc:  # noqa: BLE001
        print(f"[rpa_backend] scheduler start failed: {exc}", flush=True)


if __name__ == "__main__":
    app.run()
