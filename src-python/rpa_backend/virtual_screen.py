"""虚拟显示器：给自动化开一块独立的屏幕，不占用用户的真实桌面。

macOS 的 CGVirtualDisplay 可以创建一块系统级的虚拟屏（就像接了一台显示器）。
它有自己的坐标系，窗口可以挪过去，鼠标事件也能落在那块屏上 —— 用户真实屏的
光标位置不受影响。

本模块只负责「创建 / 保持 / 销毁」虚拟屏；把窗口挪过去和驱动输入由调用方处理。
"""
from __future__ import annotations

import time
from typing import Any

_NAME_PREFIX = "DictaScript Virtual"


class VirtualScreen:
    """一块虚拟显示器。用 with 语句管理生命周期。"""

    def __init__(self, width: int = 1920, height: int = 1080, *, hidpi: bool = False,
                 refresh_rate: float = 60.0, name: str | None = None) -> None:
        self.width = int(width)
        self.height = int(height)
        self.hidpi = bool(hidpi)
        self.refresh_rate = float(refresh_rate)
        self.name = name or f"{_NAME_PREFIX} {self.width}x{self.height}"
        self._display = None
        self._settings = None
        self._mode = None
        self._descriptor = None
        self.display_id: int | None = None

    def start(self) -> dict[str, Any]:
        """创建虚拟屏并等它上线（最多 5 秒）。"""
        import Quartz

        descriptor = Quartz.CGVirtualDisplayDescriptor.alloc().init()
        descriptor.setName_(self.name)
        descriptor.setMaxPixelsWide_(self.width)
        descriptor.setMaxPixelsHigh_(self.height)
        # 尺寸用毫米：按 ~96dpi 折算，让系统知道这块屏的物理大小
        descriptor.setSizeInMillimeters_((self.width * 25.4 / 96.0, self.height * 25.4 / 96.0))
        descriptor.setSerialNum_(0x1234)
        descriptor.setProductID_(0x5678)
        descriptor.setVendorID_(0x9ABC)
        descriptor.setRedPrimary_((0.68, 0.32))
        descriptor.setGreenPrimary_((0.265, 0.69))
        descriptor.setBluePrimary_((0.15, 0.06))
        descriptor.setWhitePoint_((0.3127, 0.3290))

        display = Quartz.CGVirtualDisplay.alloc().initWithDescriptor_(descriptor)
        if display is None:
            return {"success": False, "error": "CGVirtualDisplay 创建失败"}

        settings = Quartz.CGVirtualDisplaySettings.alloc().init()
        settings.setHiDPI_(self.hidpi)
        mode = Quartz.CGVirtualDisplayMode.alloc().initWithWidth_height_refreshRate_(
            self.width, self.height, self.refresh_rate)
        settings.setModes_([mode])
        try:
            settings.setIsReference_(False)
        except Exception:
            pass

        applied = bool(display.applySettings_(settings))
        if not applied:
            return {"success": False, "error": "applySettings 被拒绝"}

        self._descriptor, self._display = descriptor, display
        self._settings, self._mode = settings, mode

        # 等它在系统里上线（applySettings 返回 True 不代表立刻在线）
        deadline = time.time() + 5.0
        while time.time() < deadline:
            try:
                did = int(display.displayID())
                if did and Quartz.CGDisplayIsOnline(did):
                    self.display_id = did
                    return self.describe()
            except Exception:
                pass
            time.sleep(0.1)
        return {"success": False, "error": "虚拟屏创建后未上线"}

    def describe(self) -> dict[str, Any]:
        import Quartz

        out: dict[str, Any] = {
            "success": bool(self.display_id),
            "displayId": self.display_id,
            "name": self.name,
            "width": self.width,
            "height": self.height,
        }
        if self.display_id:
            try:
                b = Quartz.CGDisplayBounds(self.display_id)
                out["origin"] = {"x": float(b.origin.x), "y": float(b.origin.y)}
                out["bounds"] = {"width": float(b.size.width), "height": float(b.size.height)}
                out["online"] = bool(Quartz.CGDisplayIsOnline(self.display_id))
                out["active"] = bool(Quartz.CGDisplayIsActive(self.display_id))
            except Exception:
                pass
        return out

    def stop(self) -> dict[str, Any]:
        """销毁虚拟屏。"""
        did = self.display_id
        self._display = self._settings = self._mode = self._descriptor = None
        self.display_id = None
        return {"success": True, "released": did}

    def __enter__(self) -> "VirtualScreen":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()


def list_displays() -> list[dict[str, Any]]:
    """当前的在线显示器（含虚拟屏）。"""
    import Quartz

    out: list[dict[str, Any]] = []
    err, ids, n = Quartz.CGGetActiveDisplayList(8, None, None)
    for did in (ids or []):
        try:
            b = Quartz.CGDisplayBounds(did)
            out.append({
                "displayId": int(did),
                "width": float(b.size.width), "height": float(b.size.height),
                "originX": float(b.origin.x), "originY": float(b.origin.y),
                "main": bool(Quartz.CGDisplayIsMainDisplay(int(did))),
                "online": bool(Quartz.CGDisplayIsOnline(int(did))),
            })
        except Exception:
            continue
    return out
