# -*- coding: utf-8 -*-
"""
微钉助手 · PySide6（主窗口 500x1200 + 回复/备注/设置三个功能窗口）
数据：微钉助手.db（分类表 / 分类数据表 / 备注表 / 附件表）
运行：python app_pyside.py
"""
import ctypes
import os
import re
import struct
import sys
import time
from datetime import datetime

import store
from PySide6.QtCore import (
    QEvent, QFileInfo, QPoint, QPointF, QRect, QRectF, QSize, QTimer, Qt,
)
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QComboBox, QDialog, QFileDialog, QFrame,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLayout, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget,
)

# ---------- 软件信息：关于页、窗口标题、exe 属性三处共用一套 ----------
APP_NAME = "微钉助手"
APP_VERSION = "1.6.0.0"            # 完整四段版本号，与 exe 属性版本、打包的 version_info.txt 保持一致
APP_BUILD = "2026-12-05"
APP_AUTHOR = "恋天"
APP_AUTHOR2 = "shenyun919"          # 1.1.0 起在原版基础上继续研发：话术/分类排序、时间正反序、钉钉分条发送等
APP_COPYRIGHT = "© 2026 恋天、shenyun919 保留所有权利"
APP_INTRO = (
    "微钉助手是一个贴在微信、钉钉或飞书窗口旁边的桌面小工具。它把常用回复、客户备注和分类话术收在一处："
    "切到哪个好友，最上面就显示这个人的备注；双击任意一条话术，内容直接发进对接软件的当前聊天；"
    "窗口底边还挂着一条和目标窗口等宽的快捷条，敲两个字就把合适的话术搜出来点一下就发。"
    "消息发出去用的是聊天软件自己的输入框和发送按钮，不碰聊天记录；所有数据都只存在本机软件目录的"
    "微钉助手.db 里，不联网、不上传、不需要账号。")
APP_TERMS = (
    "本软件由作者恋天创作（v1.0.0），shenyun919 在 v1.0.0 基础上持续研发至今（v1.3.x），"
    "界面、图标、文案的版权归两位作者共同所有。"
    "你可以自由安装、在自己或别人的电脑上使用，也欢迎免费转发给需要的人，请连同 使用说明.txt 一起给。"
    "未经两位作者许可，不得反编译、去壳、修改后重新发布，不得改名冒充、出租、售卖或打包进付费产品。"
    "软件按「现状」提供：作者会尽力保证稳定，但因微信、钉钉、飞书客户端版本更新、系统环境差异或操作不当"
    "造成的问题，作者不承担由此产生的间接损失。")

_GEN_MODULES = (
    "UIAutomationClient.py",
    "stdole.py",
    "_944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0.py",
    "_00020430_0000_0000_C000_000000000046_0_2_0.py",
)


def _frozen_sub(name):
    """frozen 时随包附带的子目录：单文件包在 _MEIPASS 里，目录版在 exe 旁边"""
    base = getattr(sys, "_MEIPASS", "") or ""
    for c in (os.path.join(base, name) if base else "",
              os.path.join(os.path.dirname(sys.executable), name)):
        if c and os.path.isdir(c):
            return c
    return ""


def _ascii_cache_dir():
    """挑一个能写的纯英文目录给 comtypes 放生成的接口模块"""
    la = os.environ.get("LOCALAPPDATA") or ""
    tp = os.environ.get("TEMP") or os.environ.get("TMP") or ""
    cands = []
    if la:
        cands.append(os.path.join(la, "WxHelper", "comtypes"))
    if tp:
        cands.append(os.path.join(tp, "WxHelper", "comtypes"))
    cands.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "Temp", "WxHelper",
                              "comtypes"))
    cands.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "WxHelperComtypes"))
    cands.append(os.path.join(os.path.dirname(sys.executable), "comtypes_cache"))
    fails = []
    for c in cands:
        if not c.isascii():
            fails.append("非英文跳过我@%s" % c)
            continue
        try:
            os.makedirs(c, exist_ok=True)
            probe = os.path.join(c, "_w.tmp")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("x")
            os.remove(probe)
            globals()["_ASCII_CACHE_FAILS"] = fails
            return c
        except Exception as ex:
            fails.append("%s：%r" % (c, ex))
            continue
    globals()["_ASCII_CACHE_FAILS"] = fails
    globals()["_ASCII_CACHE_ENV"] = [la, tp]
    return None


# ---------- 运行日志（1.3.9.6 起可在设置里开关） ----------
LOG_MAX_BYTES = 2 * 1024 * 1024      # 单文件上限，超了自动轮转，防止日志无限增长
_LOG_ON = None                       # None = 还没读过配置；True/False = 当前开关状态


def _exe_base():
    """实例私有目录：打包后是 exe 所在目录，开发模式继续用数据目录。
    锁、唤醒、日志、微信扫描缓存跟着 exe 走。
    （历史上双开时代 1/2 号靠 exe 文件名区分，现为单实例跟随模式）"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return getattr(store, "BASE", "") or os.getcwd()


def _inst_suffix():
    """实例后缀（历史双开机制遗留）：跟随模式下单实例恒为空串。
    保留是为了老用户目录里残留的 WeDingChatHelper2.exe 启动时仍能正常跑、
    日志和锁不与 1 号互抢。"""
    return store._instance_suffix()


def log_file_path():
    return os.path.join(_exe_base(), "助手日志%s.txt" % _inst_suffix())


def log_enabled():
    """日志开关（设置 → 常规参数 → 记录助手日志）。
    库还没初始化时读不到配置，先照常记；等 init 完第一次调用就会按开关来。"""
    global _LOG_ON
    if _LOG_ON is None:
        try:
            _LOG_ON = (store.config("log_on", "1") or "1") == "1"
        except Exception:
            return True
    return _LOG_ON


def set_log_enabled(on):
    """设置页拨开关：立即更新内存状态并写进配置表"""
    global _LOG_ON
    _LOG_ON = bool(on)
    try:
        store.set_config("log_on", "1" if on else "0")
    except Exception:
        pass


def write_log(text):
    """写一行到 助手日志.txt（带时间戳；超过 2MB 自动轮转为 助手日志.old.txt）。
    设置里关掉「记录助手日志」后这里直接返回，不会再产生新的日志文件。"""
    if not log_enabled():
        return
    try:
        p = log_file_path()
        try:
            if os.path.getsize(p) > LOG_MAX_BYTES:
                os.replace(p, os.path.join(os.path.dirname(p), "助手日志%s.old.txt" % _inst_suffix()))
        except OSError:
            pass
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except OSError:
        pass


def _bundled_file(name):
    """随包资源文件（打赏二维码）：frozen 在 _MEIPASS，开发时在脚本目录，
    exe 旁边放一份也能被认到。找不到返回空串（关于页就不显示二维码）。"""
    base = getattr(sys, "_MEIPASS", "") or ""
    here = os.path.dirname(os.path.abspath(__file__ if not getattr(sys, "frozen", False)
                                             else sys.executable))
    for c in (os.path.join(base, name) if base else "",
              os.path.join(here, name),
              os.path.join(_exe_base(), name)):
        if c and os.path.exists(c):
            return c
    return ""


def _pin_comtypes_cache():
    """comtypes 生成的 UIA 接口模块要放在纯英文路径里。
    exe 版默认写到 %TEMP%\\comtypes_cache，TEMP 或 exe 路径带中文时
    生成的模块加载失败，UIA 只能看到本进程窗口（读不到微信好友/发送按钮）。
    这里把它固定到一个纯英文且可写的目录。"""
    if not getattr(sys, "frozen", False):
        return None
    step, target = "pick-dir", ""

    def note(text):
        """只在出问题时写一行到助手日志，平时不打扰"""
        try:
            write_log(text)
        except Exception:
            pass

    try:
        # 先找一个纯英文且可写目录（和原来一样，最稳）；
        # 找不到时再退回随包带着的已生成模块（不用写任何文件）。
        bundled = _frozen_sub("uia_gen")
        has_bundled = bool(bundled) and all(
            os.path.isfile(os.path.join(bundled, n)) for n in _GEN_MODULES)

        target = _ascii_cache_dir() or ""
        if not target:
            if has_bundled:
                import comtypes.gen as _cg0
                p0 = list(getattr(_cg0, "__path__", []))
                if bundled not in p0:
                    _cg0.__path__ = [bundled] + p0
                try:
                    from comtypes.client import _code_cache as _cch0
                    _cch0._find_gen_dir = lambda: bundled
                except Exception:
                    pass
                note("warn 系统目录不可写，改用随包模块")
                return bundled
            note("fail 没有可用英文目录 %s env=%s" % (
                " | ".join(globals().get("_ASCII_CACHE_FAILS") or []),
                globals().get("_ASCII_CACHE_ENV")))
            return None
        step = "import-client"
        import comtypes.client as _cc      # 导入时它会先算一次 gen_dir，下面覆盖掉
        step = "set-gen-dir"
        _cc.gen_dir = target
        step = "import-gen"
        import comtypes.gen as _cg
        p = list(getattr(_cg, "__path__", []))
        if target not in p:
            _cg.__path__ = p + [target]
        step = "patch-finder"
        from comtypes.client import _code_cache as _cch
        _cch._find_gen_dir = lambda: target
        return target
    except Exception as ex:
        note("fail step=%s %r target=%s" % (step, ex, target))
        return None


_pin_comtypes_cache()

try:
    import uiautomation as uia
except Exception:      # 没装 uiautomation 时只影响"读当前好友"
    uia = None

try:
    import win32gui
    import win32con
    import win32process
    import win32clipboard
except Exception:      # 没装 pywin32 时同样只影响微信对接
    win32gui = None
    win32con = None
    win32process = None
    win32clipboard = None

# ---------------- 配色 ----------------
GREEN = "#07C160"
GREEN_DARK = "#06AD56"
GREEN_SOFT = "#EAF9F1"
RED = "#E5484D"
RED_SOFT = "#FDEDED"
BG = "#F4F5F7"
CARD = "#FFFFFF"
LINE = "#EBEBEB"
TEXT = "#1A1A1A"
SUB = "#8C8C8C"
NAV_BG = "#F5F6F8"
NAV_BG_HOVER = "#ECEEF2"
NAV_FG = "#3D3D3D"
INPUT_BG = "#F7F8FA"
PLACEHOLDER = "#B0B0B0"
FONT = "Microsoft YaHei UI"
ICON_FONT = "Segoe MDL2 Assets"
RADIUS = 12
FRIEND_NAME = "微信好友"

NAV_FG_PALETTE = ["#3D3D3D", "#1A1A1A", "#8C8C8C", "#FFFFFF",
                  "#07C160", "#4A90D9", "#E5484D", "#E5A02C"]
NOTE_FG_PALETTE = ["#1A1A1A", "#3D3D3D", "#5C5C5C", "#8C8C8C",
                   "#07C160", "#4A90D9", "#E5484D", "#E5A02C"]
NOTE_BG_PALETTE = ["#F7F8FA", "#FFFFFF", "#F4F5F7", "#EAF9F1",
                   "#EAF2FB", "#FDF3E7", "#FBF0F6", "#F2F5EC"]
FONT_CHOICES = ["Microsoft YaHei UI", "Microsoft YaHei", "宋体", "黑体", "楷体", "Segoe UI"]
SLIDER_QSS = ("QSlider::groove:horizontal { height:5px; background:#EDEEF1; border-radius:2px; }"
              "QSlider::sub-page:horizontal { background:" + GREEN + "; border-radius:2px; }"
              "QSlider::handle:horizontal { width:16px; height:16px; margin:-6px 0;"
              " background:#FFFFFF; border:1px solid #D9DCE1; border-radius:8px; }")
PUBLIC_KEY = "__公共__"
PUBLIC_HANDLE = "公共备注"


# ---------------- 微信对接（找窗口 / 读当前好友） ----------------
def _proc_exe(pid):
    """取进程可执行文件名（大小写不敏感比较用），失败返回空串"""
    return os.path.basename(_proc_path(pid)).lower()


def _proc_path(pid):
    """取进程完整可执行路径（读微信版本号、写诊断报告用）"""
    try:
        import ctypes
        import ctypes.wintypes as wt
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wt.DWORD(32768)
            ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
                h, 0, buf, ctypes.byref(size))
            return buf.value if ok else ""
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return ""


class WeChatLink:
    """找微信主窗口、读当前聊天对象、算吸附位置。任何一步失败都只返回空。"""

    @staticmethod
    def proc_names(target=None):
        """用户填的进程名优先；再自动兜住：微信（4.x Weixin.exe / 3.9 WeChat.exe）
        或钉钉（DingTalk.exe），按对接目标自动切换。
        v1.5：可传 target 探测「另一半」的窗口（跟随模式兜底用）"""
        raw = store.config("wx_process", "") or ""
        names = [p.strip().lower() for p in raw.replace("，", ",").split(",") if p.strip()]
        d = TARGET_DEFS.get(target) if target else None
        for n in (d or target_def())["procs"]:
            if n not in names:
                names.append(n)
        return names

    @staticmethod
    def find_hwnd(target=None):
        """返回对接目标的主窗口句柄（v1.5 可指定 target 探测另一半）。
        只认「正在显示」或「被最小化」的窗口。
        微信：已经藏进托盘（不可见但没最小化）的窗口一律不返回——
        那种窗口被强行 ShowWindow 会凭空冒出一个空白的微信窗，
        关掉它还会把微信带崩。
        钉钉：主窗常年带 WS_EX_TOOLWINDOW（不在任务栏，只在托盘），
        不能按 TOOLWINDOW 过滤，改按「Qt5 壳 + 标题 钉钉/DingTalk」认。
        飞书（v1.5.0.4）：Chromium 外壳，主窗是 Chrome_WidgetWin_1 + 标题「飞书」；
        同进程还会开文档窗、小程序窗等独立窗口，标题不同，靠标题过滤掉。"""
        if win32gui is None or win32process is None:
            return 0
        names = WeChatLink.proc_names(target)
        tgt = target or wx_target()
        ding = tgt == TARGET_DING
        feishu = tgt == TARGET_FEISHU
        titles = TARGET_DEFS[tgt]["titles"]
        best = [0, 0]           # 可见、未最小化
        mini = [0, 0]           # 最小化（还能正常恢复）
        cache = {}

        def cb(h, _):
            try:
                vis = win32gui.IsWindowVisible(h)
                _, pid = win32process.GetWindowThreadProcessId(h)
                exe = cache.get(pid)
                if exe is None:
                    exe = _proc_exe(pid)
                    cache[pid] = exe
                if exe not in names:
                    return True
                cls = win32gui.GetClassName(h) or ""
                title = win32gui.GetWindowText(h) or ""
                if feishu:
                    # 飞书：Chromium 外壳 + 标题匹配；文档/小程序等独立窗标题对不上
                    if not (cls == "Chrome_WidgetWin_1" and title in titles):
                        return True
                elif ding:
                    # 钉钉：Qt 壳 + 标题匹配（托盘窗 CTrayUIMgr、隐藏小窗都不是 Qt5 前缀）
                    if not (cls.startswith("Qt5") and title in titles):
                        return True
                else:
                    # 微信进程里还挂着托盘消息窗（类名带 TrayIconMessageWindow、
                    # 尺寸 1920×1023、平时隐藏）、工具窗这些「假窗口」，
                    # 认错它们就会凭空弹出一个空白微信窗，认窗时一律跳过
                    if "MessageWindow" in cls or "MessageClass" in cls:
                        return True
                    ex_style = win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE)
                    if ex_style & win32con.WS_EX_TOOLWINDOW:
                        return True
                r = WeChatLink.rect_of(h)
                if not r:
                    return True
                w, hh = r[2] - r[0], r[3] - r[1]
                if w < 480 or hh < 400:
                    return True
                if vis and not win32gui.IsIconic(h):
                    slot = best
                elif win32gui.IsIconic(h):
                    slot = mini
                else:
                    return True         # 托盘里的隐藏窗口，不认
                if w * hh > slot[0]:
                    slot[0] = w * hh
                    slot[1] = h
            except Exception:
                pass
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            return 0
        return best[1] or mini[1]

    @staticmethod
    def target_alive():
        """目标进程还活着吗——主窗可能缩在托盘里（点 × 收起、停在登录页都算）。
        按顶层窗口反查：进程名对得上的顶层窗口还有一个就算活着；一个不剩才是
        真退出了（进程退出时窗口必被系统销毁，不会误判）。
        钉钉点 × 是「主窗销毁 + 进程转后台」（实测主窗 hwnd 会换、窗口全隐藏），
        微信收进托盘也是这种。这种状态 find_hwnd 认不到可用主窗（返回 0），
        必须靠这里区分「在托盘」还是「真退出」——前者助手要跟着收起，
        后者助手得留在桌面上，不然用户就找不到入口了。"""
        if win32gui is None or win32process is None:
            return False
        names = WeChatLink.proc_names()
        cache = {}
        state = {"alive": False}

        def cb(h, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(h)
                exe = cache.get(pid)
                if exe is None:
                    exe = _proc_exe(pid)
                    cache[pid] = exe
                if exe in names:
                    state["alive"] = True
                    return False            # 找到一个就够了，停止枚举
            except Exception:
                pass
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return bool(state["alive"])

    @staticmethod
    def restore_if_needed(hwnd):
        """只在「被最小化」时恢复窗口；托盘里的隐藏窗绝不强行 ShowWindow。
        返回 True 表示窗口现在是可以操作的正常状态。"""
        try:
            u32 = ctypes.windll.user32
            if not hwnd or not u32.IsWindow(hwnd):
                return False
            if u32.IsIconic(hwnd):
                u32.ShowWindow(hwnd, 9)      # SW_RESTORE
                return True
            return bool(u32.IsWindowVisible(hwnd))
        except Exception:
            return False

    @staticmethod
    def rect_of(hwnd):
        if not hwnd or win32gui is None:
            return None
        try:
            if win32gui.IsIconic(hwnd):
                r = win32gui.GetWindowPlacement(hwnd)[4]   # rcNormalPosition
                return (r[0], r[1], r[2], r[3])
            return win32gui.GetWindowRect(hwnd)
        except Exception:
            return None

    @staticmethod
    def current_friend(hwnd=0):
        """读当前聊天对象名（1.3.3 加了耗时日志：慢查询会记一笔，便于定位卡顿/崩溃前动作）"""
        t0 = time.monotonic()
        nm = WeChatLink._current_friend_impl(hwnd)
        cost = (time.monotonic() - t0) * 1000
        if cost > 600:
            write_log("current_friend %.0fms -> %r" % (cost, nm or ""))
        return nm

    @staticmethod
    def _current_friend_impl(hwnd=0):
        """读当前聊天对象名：AutomationId 含关键字的节点，取它的 Name。
        微信 4.x 界面树没物化时整棵树是空壳（一个内容节点都没有），
        第一轮读不到会把树热激活（WxGate.ensure）再读一遍。
        钉钉走专用分支：IM 内容区 → 会话头部 ChatHeadView → title_label。
        飞书走专用分支：网页渲染区热激活后，会话名在 chatWindow_chatName 容器里。"""
        if uia is None:
            return ""
        hwnd = hwnd or WeChatLink.find_hwnd()
        if not hwnd:
            return ""
        if wx_target() == TARGET_DING:
            return WeChatLink._ding_friend(hwnd)
        if wx_target() == TARGET_FEISHU:
            return WeChatLink._feishu_friend(hwnd)
        key = (store.config("wx_name_node", "current_chat_name_label") or "").strip()
        for turn in (0, 1):
            if turn:
                if not WxGate.ensure(hwnd):
                    break
            try:
                root = uia.ControlFromHandle(hwnd)
            except Exception:
                return ""
            if root is None:
                return ""
            nm = WeChatLink._find_friend(root, key)
            if nm:
                return nm
        return ""

    @staticmethod
    def _ding_friend(hwnd):
        """钉钉：读当前会话名（IM 内容区 → ChatHeadView → title_label）。
        没开会话（停在欢迎页）时返回空串。"""
        if uia is None or not hwnd:
            return ""
        try:
            root = uia.ControlFromHandle(hwnd)
        except Exception:
            return ""
        if root is None:
            return ""
        im = WeChatSender.find(
            root, lambda el: "IMViewWidget" in (el.ClassName or ""),
            depth=20, guard=3000)
        if im is None:
            return ""
        head = WeChatSender.find(
            im, lambda el: "ChatHeadView" in (el.ClassName or ""),
            depth=26, guard=4000)
        if head is None:
            return ""
        t = WeChatSender.find(
            head, lambda el: "title_label" in (el.AutomationId or "").split(".")[-1],
            depth=14, guard=600)
        if t is not None:
            nm = (t.Name or "").strip()
            if nm:
                return nm
        # 兜底：标题节点 aid 对不上时，取会话头部第一个有名字的 TextControl
        t = WeChatSender.find(
            head, lambda el: el.ControlTypeName == "TextControl" and (el.Name or "").strip(),
            depth=12, guard=400)
        if t is not None:
            return (t.Name or "").strip()
        return ""

    @staticmethod
    def _feishu_friend(hwnd):
        """飞书（v1.5.0.4）：读当前会话名。
        网页渲染区默认是空壳，先热激活 UIA 树再读（第一轮读不到就激活后重试）。
        会话名挂在 chatWindow_chatName 容器下，容器本身无名，名字在它的子节点里。
        没开会话（停在欢迎页）时返回空串。"""
        if uia is None or not hwnd:
            return ""
        for turn in (0, 1):
            if turn:
                if not FeishuGate.ensure(hwnd):
                    break
            try:
                root = uia.ControlFromHandle(hwnd)
            except Exception:
                return ""
            if root is None:
                return ""
            node = WeChatSender.find(
                root,
                lambda el: (el.ClassName or "").startswith("chatWindow_chatName"),
                depth=32, guard=5000)
            if node is None:
                continue
            try:
                for c in node.GetChildren():
                    nm = (c.Name or "").strip()
                    if nm:
                        return nm
            except Exception:
                pass
            nm = (node.Name or "").strip()
            if nm:
                return nm
        return ""

    @staticmethod
    def _find_friend(root, key):
        """在一棵已经拿到的微信 UIA 树里找当前聊天对象名，找不到返回空串"""
        from collections import deque
        # 1) 全树广度优先：AutomationId 含关键字（兼容 3.x 短名与 4.x 点分路径）
        queue = deque([(root, 0)])
        guard = 0
        while queue:
            el, depth = queue.popleft()
            if depth > 26 or guard > 6000:
                break
            guard += 1
            try:
                kids = el.GetChildren()
            except Exception:
                continue
            for ch in kids:
                try:
                    aid = ch.AutomationId or ""
                except Exception:
                    aid = ""
                if key and key in aid:
                    try:
                        nm = (ch.Name or "").strip()
                    except Exception:
                        nm = ""
                    if nm:
                        return nm
                queue.append((ch, depth + 1))
        # 2) 4.x 结构兜底：先定位聊天信息面板（mmui::ChatInfoView）再搜，
        #    范围小、速度快，避免全树大搜索
        try:
            info = WeChatSender.find(
                root, lambda el: "ChatInfoView" in (el.ClassName or ""),
                depth=24, guard=4000)
            if info is not None:
                el = WeChatSender.find(
                    info, lambda c: key in (c.AutomationId or ""),
                    depth=18, guard=3000)
                if el is not None:
                    nm = (el.Name or "").strip()
                    if nm:
                        return nm
        except Exception:
            pass
        # 3) 输入框 Name 兜底：3.x 老版 Name 就是好友名；
        #    4.x 是「好友名 + 按住鼠标 语音输入文字」这种占位尾巴，剥掉再用
        try:
            el = root.EditControl(AutomationId=re.compile("chat_input_field"),
                                  searchDepth=40)
            if el.Exists(0.3, 0.3):
                nm = (el.Name or "").strip()
                if nm:
                    return _CHAT_TAIL_RE.sub("", nm).strip() or nm
        except Exception:
            pass
        return ""


def keep_above(win, hwnd):
    """把 win 排在微信窗口的上一层：不动位置、不抢焦点、也不是总在最前。
    主界面和快捷条都走这一套，点了微信它们不会被盖住，点了它们微信也还看得见。"""
    if win32gui is None or win32con is None or not hwnd:
        return
    try:
        me = int(win.winId())
        if not me or not win.isVisible():
            return
        if win32gui.GetWindow(hwnd, win32con.GW_HWNDPREV) == me:
            return                          # 已经排在微信上面，别反复折腾
        setter = getattr(win, "set_topmost", None)
        if setter is not None and getattr(win, "_topmost", False):
            setter(False)
        after = win32gui.GetWindow(hwnd, win32con.GW_HWNDPREV) or win32con.HWND_TOP
        win32gui.SetWindowPos(me, after, 0, 0, 0, 0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE
                              | win32con.SWP_NOACTIVATE | win32con.SWP_NOOWNERZORDER)
    except Exception:
        pass


# 微信 4.x 输入框 Name 的占位符尾巴：「会话名 + 按住鼠标 语音输入文字」这类。
# 读好友名的兑底路径要把它剥掉，不然备注卡片上会显示一长串。
_CHAT_TAIL_RE = re.compile(r"(?:(?:长按|按住)鼠标\s*)?语音输入(?:文字)?$")

# ---------------- 对接目标（微信 / 钉钉） ----------------
# 1.2.0 起：同一套助手，可对接微信或钉钉。两个软件的进程名、窗口规则、
# 节点名都不一样，全部差异集中在这张表里，其余代码只看 target_def()。
# 钉钉的 UIA 树默认完整暴露，不需要 WxGate 热激活。
TARGET_WECHAT = "wechat"
TARGET_DING = "dingtalk"
TARGET_FEISHU = "feishu"
TARGET_DEFS = {
    TARGET_WECHAT: {
        "label": "微信",
        "procs": ("weixin.exe", "wechat.exe"),
        "titles": ("微信", "WeChat", "Weixin"),
        "name_node": "current_chat_name_label",
        "input_node": "chat_input_field",
        "send_btn": "发送",
        "name_view": "ChatInfoView",
    },
    TARGET_DING: {
        "label": "钉钉",
        "procs": ("dingtalk.exe",),
        "titles": ("钉钉", "DingTalk"),
        "name_node": "title_label",
        "input_node": "textEdit",
        "send_btn": "发送(S)",
        "name_view": "ChatHeadView",
    },
    TARGET_FEISHU: {
        # 飞书（v1.5.0.4）：外壳是原生 Views，聊天区却是 Chromium 网页渲染。
        # 三个锚点都是 class 而不是 AutomationId（飞书网页节点的 aid 基本为空），
        # 输入框是富文本编辑器、没有 ValuePattern，所以「有没有内容」靠发送
        # 按钮上的 --disable 标记判断（见 WeChatSender.field_empty）。
        "label": "飞书",
        "procs": ("feishu.exe", "lark.exe"),
        "titles": ("飞书", "Feishu", "Lark"),
        "name_node": "chatWindow_chatName",
        "input_node": "innerdocbody",
        "send_btn": "send-button-container",
        "name_view": "chatContainer__headerWrapper",
        "web": True,          # 网页渲染内核：UIA 树要热激活才能读
    },
}


def wx_target():
    """当前对接目标：'wechat'（默认）/ 'dingtalk' / 'feishu'"""
    try:
        return store.config("wx_target", TARGET_WECHAT) or TARGET_WECHAT
    except Exception:
        return TARGET_WECHAT


def target_def():
    """当前对接目标的差异参数表（进程名/标题/节点默认值）"""
    return TARGET_DEFS.get(wx_target(), TARGET_DEFS[TARGET_WECHAT])


def target_of_exe(exe):
    """按进程名反查对接目标（跟随活动窗口用）；不认识返回 None"""
    e = (exe or "").lower()
    if not e:
        return None
    for app, d in TARGET_DEFS.items():
        if e in [p.lower() for p in d["procs"]]:
            return app
    return None


def apply_target(app):
    """跟随模式（v1.5.0）：把对接目标切成指定应用（写 wx_target + 四项默认参数）。
    返回 True 表示确实切换了。设置页的界面文字由调用方刷新。"""
    if app not in TARGET_DEFS or wx_target() == app:
        return False
    store.set_config("wx_target", app)
    d = TARGET_DEFS[app]
    for key, val in (("wx_process", ",".join(d["procs"])),
                     ("wx_name_node", d["name_node"]),
                     ("wx_input_node", d["input_node"]),
                     ("wx_send_btn", d["send_btn"])):
        store.set_config(key, val)
    return True


class _MODULEENTRY32W(ctypes.Structure):
    """Win32 工具快照的模块条目（CreateToolhelp32Snapshot 用）"""
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("th32ModuleID", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("GlblcntUsage", ctypes.c_ulong),
        ("ProccntUsage", ctypes.c_ulong),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_ubyte)),
        ("modBaseSize", ctypes.c_ulong),
        ("hModule", ctypes.c_void_p),
        ("szModule", ctypes.c_wchar * 256),
        ("szExePath", ctypes.c_wchar * 260),
    ]


class FeishuGate:
    """飞书（Chromium 内核）UIA 树热激活（v1.5.0.4）。

    现象：飞书主窗的外壳是原生 Views，侧栏、标题栏、最小化按钮这些 UIA 都看得见；
    但聊天区是网页渲染，挂在子窗 Chrome_RenderWidgetHostHWND 下。默认状态下
    那棵树只有一个空壳（一个没有子节点的 DocumentControl），会话名、输入框、
    发送按钮一个都读不到——Chromium 的无障碍树没开。

    原理：Chromium 只有检测到「有辅助技术在用」才物化无障碍树。向渲染子窗发一条
    WM_GETOBJECT（UiaRootObjectId = -25）就相当于打了个招呼，飞书随即把整棵树建起来
    （实测 0.6~1 秒内 160 多个节点）。空闲一段时间它会自己关回去，所以每次读之前
    调一次 ensure；刚预热过的 8 秒内不重复发，避免反复打扰主线程。

    做法：只发一条窗口消息，不改文件、不注入代码、不挂钩子。
    代价：ensure 里有 0.55 秒等待（只在冷启动/过期时发生）。
    """

    _WM_GETOBJECT = 0x003D
    _UIA_ROOT_ID = -25
    _TTL = 8.0                 # 预热有效秒数
    _warm = {}                 # hwnd -> 上次预热时刻

    @staticmethod
    def render_windows(hwnd):
        """主窗里宽度超过 400 的渲染子窗（会话列表和聊天区各一个，还有 0×0 的空壳）"""
        out = []
        if win32gui is None or not hwnd:
            return out

        def cb(h, _):
            try:
                if win32gui.GetClassName(h) != "Chrome_RenderWidgetHostHWND":
                    return True
                r = win32gui.GetWindowRect(h)
                if r[2] - r[0] > 400 and r[3] - r[1] > 300:
                    out.append(h)
            except Exception:
                pass
            return True

        try:
            win32gui.EnumChildWindows(hwnd, cb, None)
        except Exception:
            pass
        return out

    @classmethod
    def ensure(cls, hwnd):
        """确保 UIA 树是热的。返回 False 表示这个窗口里没有网页渲染区（大概不是飞书主窗）"""
        if uia is None or not hwnd:
            return False
        now = time.time()
        if now - cls._warm.get(hwnd, 0) < cls._TTL:
            return True
        targets = cls.render_windows(hwnd)
        if not targets:
            return False
        for h in targets:
            try:
                ctypes.windll.user32.SendMessageW(
                    h, cls._WM_GETOBJECT, cls._UIA_ROOT_ID, 0)
            except Exception:
                pass
        time.sleep(0.55)
        cls._warm[hwnd] = time.time()
        return True

    @classmethod
    def note(cls):
        """日志用：最近预热过哪些窗口"""
        try:
            return {k: round(time.time() - v, 1) for k, v in cls._warm.items()}
        except Exception:
            return {}


class WxGate:
    """微信 4.x（Weixin.exe）Qt 无障碍门控热激活。

    现象（诊断报告里的样子）：微信 4.1.x 起聊天界面改为自绘渲染，主窗的 UIA
    树只剩 Qt 外壳（Qt51514QWindowIcon 下两个 Pane：1×1 的 Weixin 和占满
    全窗的 MMUIRenderSubWindowHW），输入框、发送按钮、好友名一个都读不到。
    这不是节点名改了，而是 Qt 的无障碍桥根本没开。

    原理：微信进程里有一个 Qt 无障碍 active 字节，启动时系统没开「读屏软件」
    标志它就是 0——QAccessible 收到 WM_GETOBJECT 也不物化 mmui 控件树。
    把这个字节热写成 1，当前进程立刻开始返回 mmui:: 控件树（根节点
    mmui::MainWindow，chat_input_field / current_chat_name_label / 发送按钮
    全部恢复可见），不用重启微信。

    做法：在 Weixin.dll 里按字节码模式扫出这个字节的 RVA——找引用
    「qt.accessibility.core」字符串的 lea rip-rel 指令，再找附近的
    「test rcx,rcx; je rel32; cmp byte ptr [rip+disp32],0; je rel32」，
    由 RIP 相对寻址算出字节地址；OpenProcess + WriteProcessMemory 写 1，
    写完用「mmui:: 树是否物化」回读校验，失败就还原原值试下一个候选。
    只改 1 个字节的运行时状态位（系统读屏软件本来就会写它），不注入代码、
    不挂钩子、不改任何文件。机制参考开源项目 wechatauto-replica（Apache-2.0）。

    成本与缓存：Weixin.dll 约 198MB，第一次扫描要 2~10 秒；扫描结果按
    DLL 身份（版本目录+文件大小+修改时间）缓存到软件目录 wxgate_rva.json，
    之后零扫描，微信重启（新进程字节又归零）也能秒级重新热写。

    兜底：全部候选都写不中时，设系统「读屏软件」标志（SPI_SETSCREENREADER），
    下次微信启动时微信自己会把树建起来。
    """

    _CORE_STR = b"qt.accessibility.core"
    _GATE_RE = re.compile(rb"\x48\x85\xc9\x0f\x84....\x80\x3d(.{4})\x00\x0f\x84",
                          re.DOTALL)
    _LEA_RE = re.compile(rb"\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](....)", re.DOTALL)
    _RVA_BY_VER = {          # 特征扫描失败时的版本兜底表（社区真机验证过的 RVA）
        "4.1.11.22": 0x0A1E7DB8,
        "4.1.13.65": 0x0AE2B0C8,
        "4.1.15.13": 0x0B135C38,
        "4.1.15.53": 0x0B3959D8,
    }
    _COOL = 15.0             # 完整热写失败后的冷却秒数（定时轮询别反复扫 198MB）
    _MAX_TRY = 6             # 一次热写最多试多少个候选

    _last_try = 0.0          # 上次完整热写尝试的时刻
    _fail_note = ""          # 最近一次失败原因（诊断报告、日志用）

    # ---------- 基础工具 ----------
    @staticmethod
    def _dll_identity(dll_path):
        """Weixin.dll 身份串：版本目录 + 文件大小 + mtime（升级/热更新可区分）"""
        try:
            st = os.stat(dll_path)
            return "%s|%d|%d" % (os.path.basename(os.path.dirname(dll_path)),
                                 st.st_size, int(st.st_mtime))
        except OSError:
            return dll_path

    @classmethod
    def _cache_file(cls):
        base = _exe_base()
        return os.path.join(base, "wxgate_rva.json")

    @classmethod
    def _cache_read(cls):
        """读落盘的扫描缓存（损坏/不存在都按空表处理，不抛）"""
        try:
            import json
            with open(cls._cache_file(), "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    @classmethod
    def _cache_put(cls, identity, **fields):
        try:
            import json
            data = cls._cache_read()
            data.setdefault(identity, {}).update(fields)
            tmp = cls._cache_file() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, sort_keys=True)
            os.replace(tmp, cls._cache_file())
        except Exception:
            pass                      # 缓存丢了不过是重扫一次

    @classmethod
    def _proc_modules(cls, pid):
        """枚举进程加载的模块（模块基址、大小、文件名、文件路径）"""
        import ctypes.wintypes as wt
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        k32.Module32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_MODULEENTRY32W)]
        k32.Module32FirstW.restype = wt.BOOL
        k32.Module32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_MODULEENTRY32W)]
        k32.Module32NextW.restype = wt.BOOL
        snap = k32.CreateToolhelp32Snapshot(0x8 | 0x10, pid)   # TH32CS_SNAPMODULE|32
        if not snap or snap == ctypes.c_void_p(-1).value:
            return
        entry = _MODULEENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        try:
            if k32.Module32FirstW(snap, ctypes.byref(entry)):
                while True:
                    yield (ctypes.cast(entry.modBaseAddr, ctypes.c_void_p).value or 0,
                           int(entry.modBaseSize), entry.szModule, entry.szExePath)
                    if not k32.Module32NextW(snap, ctypes.byref(entry)):
                        break
        finally:
            k32.CloseHandle(snap)

    @classmethod
    def _weixin_dll(cls, pid):
        """在微信进程里找 Weixin.dll：返回 (基址, 文件路径) 或 None"""
        try:
            for base, _size, name, path in cls._proc_modules(pid) or ():
                if name.lower() == "weixin.dll":
                    return base, path
        except Exception:
            pass
        return None

    @staticmethod
    def _pe_sections(data):
        """解析 PE 段表：RVA、大小、文件偏移、段属性"""
        try:
            pe_off = struct.unpack_from("<I", data, 0x3C)[0]
            if data[pe_off:pe_off + 4] != b"PE\0\0":
                return []
            coff = pe_off + 4
            count = struct.unpack_from("<H", data, coff + 2)[0]
            opt_size = struct.unpack_from("<H", data, coff + 16)[0]
            sec_off = coff + 20 + opt_size
            secs = []
            for i in range(count):
                off = sec_off + i * 40
                vsize, rva, raw_size, raw_ptr = struct.unpack_from("<IIII", data, off + 8)
                chars = struct.unpack_from("<I", data, off + 36)[0]
                secs.append({"rva": rva, "vsize": vsize, "raw_size": raw_size,
                             "raw_ptr": raw_ptr, "chars": chars})
            return secs
        except Exception:
            return []

    @staticmethod
    def _sec_of(secs, rva, want_write=False, want_exec=False):
        """RVA 落在哪一段；可选要求该段可写/可执行"""
        for s in secs:
            if s["rva"] <= rva < s["rva"] + max(s["vsize"], s["raw_size"]):
                if want_write and not (s["chars"] & 0x80000000):
                    return None
                if want_exec and not (s["chars"] & 0x20000000):
                    return None
                return s
        return None

    @staticmethod
    def _off2rva(secs, off):
        """文件偏移 → RVA"""
        for s in secs:
            if s["raw_ptr"] <= off < s["raw_ptr"] + s["raw_size"]:
                return s["rva"] + off - s["raw_ptr"]
        return None

    # ---------- 特征扫描 ----------
    @classmethod
    def _scan(cls, dll_path):
        """在 Weixin.dll 里扫 gate 字节的 RVA 候选，按可信度从高到低返回。

        思路：先找引用「qt.accessibility.core」字符串的 lea rip-rel 指令；
        gate 指令模式（test rcx,rcx; je; cmp byte ptr [rip+x],0; je）每处
        算出它检查的字节 RVA；候选按「离 core 引用点近的优先」排序——
        真正的 gate 代码和无障碍核心字符串在同一片代码岛里。
        """
        try:
            with open(dll_path, "rb") as fh:
                data = fh.read()
        except OSError:
            return []
        secs = cls._pe_sections(data)
        if not secs:
            return []
        exec_secs = [s for s in secs if s["chars"] & 0x20000000]

        core_off = data.find(cls._CORE_STR)
        core_rva = cls._off2rva(secs, core_off) if core_off >= 0 else None
        core_xrefs = []
        if core_rva is not None:
            for s in exec_secs:
                k = core_rva - s["rva"] + s["raw_ptr"] - 6     # lea 长 6 的 RIP 基准
                start = s["raw_ptr"]
                end = min(len(data), s["raw_ptr"] + s["raw_size"])
                if end - start < 8:
                    continue
                for m in cls._LEA_RE.finditer(data, start, end):
                    disp = struct.unpack_from("<i", data, m.start(1))[0]
                    if m.start() + disp == k:
                        core_xrefs.append(s["rva"] + m.start() - s["raw_ptr"])

        cands = []
        for m in cls._GATE_RE.finditer(data):
            mrva = cls._off2rva(secs, m.start())
            drva = cls._off2rva(secs, m.start(1))
            if mrva is None or drva is None:
                continue
            if cls._sec_of(secs, mrva, want_exec=True) is None:
                continue
            disp = struct.unpack("<i", m.group(1))[0]
            target = drva - 2 + 7 + disp        # cmp 指令头在 disp 域前 2 字节，长 7
            if cls._sec_of(secs, target, want_write=True) is None:
                continue                        # gate 字节一定在可写数据段
            dist = min((abs(mrva - x) for x in core_xrefs), default=0x7FFFFFFF)
            cands.append((dist, target))
        cands.sort(key=lambda t: t[0])
        near = [rva for d, rva in cands if d <= 0x20000]
        return list(dict.fromkeys(near or [rva for _d, rva in cands]))

    @classmethod
    def _candidates(cls, dll_path):
        """候选 RVA 序列：磁盘已验证 > 扫描缓存 > 现场扫描 > 版本表"""
        identity = cls._dll_identity(dll_path)
        disk = cls._cache_read().get(identity) or {}
        out = []
        v = disk.get("verified")
        if isinstance(v, int) and v not in out:
            out.append(v)
        cands = disk.get("candidates")
        if not isinstance(cands, list):     # 没扫过（或没落盘）：现场扫一次并落盘
            cands = cls._scan(dll_path)
            cls._cache_put(identity, candidates=cands)
        for r in cands:
            if isinstance(r, int) and r not in out:
                out.append(r)
        fallback = cls._RVA_BY_VER.get(os.path.basename(os.path.dirname(dll_path)))
        if fallback is not None and fallback not in out:
            out.append(fallback)
        return out

    # ---------- 进程内存读写 ----------
    @staticmethod
    def _read_byte(handle, address):
        k32 = ctypes.windll.kernel32
        buf = (ctypes.c_ubyte * 1)()
        got = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(handle, ctypes.c_void_p(address), buf, 1,
                                   ctypes.byref(got))
        return int(buf[0]) if ok and got.value == 1 else None

    @staticmethod
    def _write_byte(handle, address, value):
        k32 = ctypes.windll.kernel32
        buf = (ctypes.c_ubyte * 1)(value & 0xFF)
        wrote = ctypes.c_size_t(0)
        ok = k32.WriteProcessMemory(handle, ctypes.c_void_p(address), buf, 1,
                                    ctypes.byref(wrote))
        return bool(ok and wrote.value == 1)

    @staticmethod
    def _screen_reader(enable):
        """设系统「正在使用读屏软件」标志（SPI_SETSCREENREADER）。
        值必须放在第三个参数（pvParam），uiParam 传 0，否则 API 静默失败。"""
        try:
            u32 = ctypes.windll.user32.SystemParametersInfoW
            u32(0x1047, 0, ctypes.c_void_p(1 if enable else 0), 0x02)   # SET, SPIF_SENDCHANGE
            v = ctypes.c_int(0)
            u32(0x1046, 0, ctypes.byref(v), 0)                          # GET 回读确认
            return bool(v.value) == bool(enable)
        except Exception:
            return False

    # ---------- 树物化检测 ----------
    @staticmethod
    def _mmui_present(hwnd, timeout=1.5):
        """微信窗口的 UIA 树里出现 mmui:: 控件没有（没物化时树是 Qt 空壳）。"""
        if uia is None or not hwnd:
            return False
        deadline = time.time() + max(0.0, timeout)
        while True:
            try:
                c = uia.ControlFromHandle(hwnd)
            except Exception:
                c = None
            if c is not None:
                try:
                    if (c.ClassName or "").startswith("mmui::"):
                        return True
                except Exception:
                    pass
                try:
                    kids = c.GetChildren()
                except Exception:
                    kids = []
                for k in kids:
                    try:
                        if (k.ClassName or "").startswith("mmui::"):
                            return True
                    except Exception:
                        pass
            if time.time() >= deadline:
                return False
            time.sleep(0.2)

    # ---------- 主入口 ----------
    @classmethod
    def ensure(cls, hwnd):
        """确保微信窗口的 mmui 控件树已物化；需要时热写 gate 字节。

        返回 True＝树可用；False＝激活失败（原因见 note()）。
        定时轮询会高频调用：树已物化时只做一次轻量检测就返回。
        """
        if uia is None or not hwnd:
            return False
        if wx_target() == TARGET_DING:
            return True            # 钉钉的 UIA 树默认完整，无需热激活
        if wx_target() == TARGET_FEISHU:
            # 飞书：树默认是空壳，靠 FeishuGate 热激活（v1.5.0.4）
            return FeishuGate.ensure(hwnd)
        if cls._mmui_present(hwnd, 0.0):       # 已物化：零成本直接过
            cls._fail_note = ""
            return True
        now = time.time()
        if now - cls._last_try < cls._COOL:    # 刚失败过，冷却中，别反复扫
            return False
        cls._last_try = now
        pid = 0
        try:
            if win32process is not None:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        except Exception:
            pid = 0
        if not pid:
            cls._fail_note = "拿不到微信进程 id"
            return False
        mod = cls._weixin_dll(pid)
        if not mod:
            cls._fail_note = ("微信进程里没有 Weixin.dll（3.x 老版微信不需要热激活，"
                              "界面树本来就是完整的）")
            write_log("gate: 微信进程里没有 Weixin.dll pid=%d" % pid)
            return False
        base, dll_path = mod
        cands = cls._candidates(dll_path)
        write_log("gate pid=%d dll=%s cands=%d" % (
            pid, os.path.basename(os.path.dirname(dll_path)), len(cands)))
        if not cands:
            cls._fail_note = ("没扫到 gate 候选（Weixin.dll %s 特征扫描未命中，"
                              "版本表也没有这个版本）"
                              % os.path.basename(os.path.dirname(dll_path)))
            return False
        import ctypes.wintypes as wt
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        k32.OpenProcess.restype = wt.HANDLE
        handle = k32.OpenProcess(0x0400 | 0x0008 | 0x0010 | 0x0020, False, pid)
        if not handle:
            cls._fail_note = ("打不开微信进程（OpenProcess 失败）：助手和微信权限不一致，"
                              "或安全软件拦截了内存读取")
            return False
        try:
            for rva in cands[:cls._MAX_TRY]:
                addr = int(base) + int(rva)
                cur = cls._read_byte(handle, addr)
                if cur is None:
                    continue
                wrote = False
                if cur != 1:
                    if not cls._write_byte(handle, addr, 1):
                        continue
                    wrote = True
                if cls._mmui_present(hwnd, 1.5):       # 树物化才算真命中
                    cls._cache_put(cls._dll_identity(dll_path), verified=int(rva))
                    cls._fail_note = ""
                    write_log("gate ok 写入 rva=0x%X 后控件树已物化" % int(rva))
                    return True
                if wrote:
                    cls._write_byte(handle, addr, cur)  # 候选不对：还原原值再试下一个
        finally:
            k32.CloseHandle(handle)
        cls._screen_reader(True)     # 兜底：下次微信启动时由微信自己建树
        cls._fail_note = ("%d 个候选都没能让控件树物化；已设系统读屏标志，"
                          "重启微信后界面树会完整起来" % min(len(cands), cls._MAX_TRY))
        write_log("gate 失败 %s" % cls._fail_note)
        return False

    @classmethod
    def note(cls):
        return cls._fail_note


class WeChatSender:
    """把文字 / 图片 / 文件发到微信当前聊天：读 UIA 节点定位输入框，剪贴板 + 按键，绝不注入"""

    k32 = None

    @staticmethod
    def _kernel():
        if WeChatSender.k32 is None:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True) if ctypes else None
            if k32 is not None:
                k32.GlobalAlloc.restype = ctypes.c_void_p
                k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
                k32.GlobalLock.restype = ctypes.c_void_p
                k32.GlobalLock.argtypes = [ctypes.c_void_p]
                k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            WeChatSender.k32 = k32
        return WeChatSender.k32

    @staticmethod
    def root(hwnd):
        if uia is None or not hwnd:
            return None
        try:
            return uia.ControlFromHandle(hwnd)
        except Exception:
            return None

    @staticmethod
    def find(root, pred, depth=28, guard=6000):
        """在 UIA 树里广度优先找第一个满足条件的节点"""
        from collections import deque
        queue = deque([(root, 0)])
        n = 0
        while queue:
            el, d = queue.popleft()
            n += 1
            if n > guard:
                break
            try:
                if pred(el):
                    return el
            except Exception:
                pass
            if d >= depth:
                continue
            try:
                for ch in el.GetChildren():
                    queue.append((ch, d + 1))
            except Exception:
                pass
        return None

    @staticmethod
    def _rect(el):
        try:
            r = el.BoundingRectangle
            return (r.left, r.top, r.right, r.bottom)
        except Exception:
            return None

    @staticmethod
    def click_center(el):
        """点一下控件中心把焦点抢过来（老版微信 SetFocus 不生效，只能真的点一下）"""
        r = WeChatSender._rect(el)
        if not r:
            return False
        try:
            cx, cy = int((r[0] + r[2]) / 2), int((r[1] + r[3]) / 2)
            u32 = ctypes.windll.user32
            u32.SetCursorPos(cx, cy)
            time.sleep(0.12)
            u32.mouse_event(0x0002, 0, 0, 0, 0)
            u32.mouse_event(0x0004, 0, 0, 0, 0)
            return True
        except Exception:
            return False

    @staticmethod
    def input_field(root):
        """定位聊天输入框。对接目标不同节点名也不同，这里三层兑底：
        1) 设置里的节点名 + 几个已知的节点名；2) 按类名认；3) 按位置认（窗口下半屏最宽的那个输入框）。
        微信 4.2 是 chat_input_field / mmui::ChatInputField，3.9 是 RichEdit；
        钉钉是 textEdit / im_chat::InputRichTextEdit；
        飞书（v1.5.0.4）是类名带 innerdocbody 的富文本编辑器（没有 AutomationId）。"""
        if wx_target() == TARGET_FEISHU:
            # 飞书：按类名认。树没热起来时先激活再搜一遍（两轮就够）
            for turn in (0, 1):
                hit = WeChatSender.find(
                    root, lambda el: "innerdocbody" in (el.ClassName or ""),
                    depth=32, guard=5000)
                if hit is not None:
                    return hit
                if turn:
                    break
                try:
                    h = root.NativeWindowHandle
                except Exception:
                    h = 0
                if not h or not FeishuGate.ensure(h):
                    break
                root = WeChatSender.root(h) or root
            return None
        key = (store.config("wx_input_node", "") or target_def()["input_node"]).strip()
        keys = [key, "chat_input_field", "chat_input", "input_field", "chatInput", "textEdit"]
        tried = set()
        for k in keys:
            if not k or k in tried:
                continue
            tried.add(k)
            # 先按「可编辑控件」找：钉钉这类把 aid 挂在容器（textEditWidget）上的，
            # 容器会先被搜到，必须限定 Edit/Document 才能命中真正的输入框
            hit = WeChatSender.find(
                root, lambda el: k in (el.AutomationId or "")
                and el.ControlTypeName in ("EditControl", "DocumentControl"))
            if hit is not None:
                return hit
            # 退一步不限类型再找（老版本 aid 可能挂在特殊类型上）
            hit = WeChatSender.find(root, lambda el: k in (el.AutomationId or ""))
            if hit is not None:
                return hit
        for frag in ("ChatInputField", "ChatInput", "RichEdit", "InputField", "Edit"):
            low = frag.lower()
            hit = WeChatSender.find(
                root, lambda el: low in (el.ClassName or "").lower()
                and el.ControlTypeName in ("EditControl", "DocumentControl", "PaneControl"))
            if hit is not None:
                try:
                    WeChatSender._remember("wx_input_node", hit.AutomationId)
                except Exception:
                    pass
                return hit
        # 几何：窗口下半屏、宽度超过窗口 40% 的输入类控件，取面积最大的那个
        r0 = WeChatSender._rect(root)
        best, best_area = None, 0
        for el in WeChatSender.collect(
                root, lambda x: x.ControlTypeName in ("EditControl", "DocumentControl")):
            r = WeChatSender._rect(el)
            if not r or not r0:
                continue
            w, h = r[2] - r[0], r[3] - r[1]
            if w <= 0 or h <= 0:
                continue
            if r0[3] - r0[1] > 0 and r[1] < r0[1] + (r0[3] - r0[1]) * 0.55:
                continue
            if r0[2] - r0[0] > 0 and w < (r0[2] - r0[0]) * 0.4:
                continue
            if w * h > best_area:
                best, best_area = el, w * h
        if best is not None:
            try:
                WeChatSender._remember("wx_input_node", best.AutomationId)
            except Exception:
                pass
        return best

    @staticmethod
    def input_field_any():
        """主窗里找不到输入框时，把微信进程的每个大窗口都翻一遍
        （4.1 这类版本界面可能拆在别的子窗里，主树里搜不到）。
        返回 (输入框节点, 它所在的窗口句柄)。"""
        names = WeChatLink.proc_names()
        hits = []

        def cb(h, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(h)
                exe = _proc_exe(pid)
                if exe not in names:
                    return True
                r = WeChatLink.rect_of(h)
                if not r:
                    return True
                if r[2] - r[0] < 300 or r[3] - r[1] < 200:
                    return True
                root = WeChatSender.root(h)
                if root is None:
                    return True
                hit = WeChatSender.input_field(root)
                if hit is not None:
                    hits.append((hit, h))
                    return False
            except Exception:
                pass
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return hits[0] if hits else (None, 0)

    @staticmethod
    def send_button(root):
        if wx_target() == TARGET_FEISHU:
            # 飞书：发送按钮 Name 是空的，靠类名认（空输入时类名多一段 --disable）
            return WeChatSender.find(
                root, lambda el: "send-button-container" in (el.ClassName or ""),
                depth=32, guard=5000)
        name = (store.config("wx_send_btn", "") or target_def()["send_btn"]).strip()
        if name:
            hit = WeChatSender.find(
                root, lambda el: el.ControlTypeName == "ButtonControl"
                and (el.Name or "").strip() == name)
            if hit is not None:
                return hit
        # 微信升级后按钮名可能变：按 mmui::XOutlineButton 兜底，取最靠右下角那个
        cands = WeChatSender.collect(
            root, lambda el: el.ControlTypeName == "ButtonControl"
            and "XOutlineButton" in (el.ClassName or ""))
        best, best_key = None, -1
        for el in cands:
            try:
                r = el.BoundingRectangle
                key = r.right + r.bottom
                if key > best_key:
                    best, best_key = el, key
            except Exception:
                pass
        if best is not None:
            try:
                WeChatSender._remember("wx_send_btn", best.Name)
            except Exception:
                pass
        return best

    @staticmethod
    def file_send_button(root):
        """钉钉粘贴文件/图片后会弹「发送给 XXX」确认浮层，里面有个「直接发送」按钮
        （v1.3.9.4）。这个浮层可能是独立顶层窗口，主窗口树里搜不到，所以先在
        root 里找，再把当前目标的进程窗口都翻一遍。找不到返回 None。"""
        def is_confirm(el, loose=False):
            if el.ControlTypeName != "ButtonControl":
                return False
            name = (el.Name or "").strip()
            if "直接发送" in name:
                return True
            # 浮层窗口里容错：“发送”/“发送(S)”也算（主窗口不放宽，免得点到主按钮）
            return bool(loose and name in ("发送", "发送(S)"))

        hit = WeChatSender.find(root, is_confirm)
        if hit is not None:
            return hit
        names = WeChatLink.proc_names()
        hits = []

        def cb(h, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(h)
                if _proc_exe(pid) not in names:
                    return True
                r = WeChatLink.rect_of(h)
                if not r or (r[2] - r[0] < 200 or r[3] - r[1] < 80):
                    return True
                rt = WeChatSender.root(h)
                if rt is None:
                    return True
                b = WeChatSender.find(rt, lambda el: is_confirm(el, loose=True))
                if b is not None:
                    hits.append(b)
                    return False
            except Exception:
                pass
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return hits[0] if hits else None

    @staticmethod
    def collect(root, pred, depth=28, guard=6000):
        """整棵树里所有满足条件的节点（用于兜底取最合适的那个）"""
        from collections import deque
        queue = deque([(root, 0)])
        out, n = [], 0
        while queue:
            el, d = queue.popleft()
            n += 1
            if n > guard:
                break
            try:
                if pred(el):
                    out.append(el)
            except Exception:
                pass
            if d >= depth:
                continue
            try:
                for ch in el.GetChildren():
                    queue.append((ch, d + 1))
            except Exception:
                pass
        return out

    @staticmethod
    def draft(root):
        """输入框里现有的文字；取不到就当空的。
        飞书（v1.5.0.4）：富文本编辑器没有 ValuePattern，读不到真字；
        改用发送按钮上的 --disable 标记判断空/满（空的时候它是灰的）。
        返回的占位串只用来做「有没有内容」判断，不参与内容比对。"""
        field = WeChatSender.input_field(root)
        if field is None:
            return None, ""
        if wx_target() == TARGET_FEISHU:
            return field, ("" if WeChatSender.field_empty(root) else "\u200b")
        try:
            return field, (field.GetValuePattern().Value or "")
        except Exception:
            return field, ""

    @staticmethod
    def field_empty(root):
        """输入框是不是空的。飞书读不到文字，用发送按钮的禁用标记间接判断；
        其它目标沿用原来的「读 ValuePattern 看是不是空白」。"""
        if wx_target() == TARGET_FEISHU:
            btn = WeChatSender.send_button(root)
            if btn is None:
                return True
            try:
                return "--disable" in (btn.ClassName or "")
            except Exception:
                return True
        field = WeChatSender.input_field(root)
        if field is None:
            return True
        try:
            return not (field.GetValuePattern().Value or "").strip()
        except Exception:
            return True

    @staticmethod
    def clip_text(txt):
        if win32clipboard is None:
            return False
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, txt)
        finally:
            win32clipboard.CloseClipboard()
        return True

    @staticmethod
    def clip_files(paths):
        """把本地文件放进剪贴板（CF_HDROP），粘到微信就是待发送的图片 / 文件"""
        if win32clipboard is None:
            return False
        k32 = WeChatSender._kernel()
        if k32 is None:
            return False
        data = struct.pack("IiiII", 20, 0, 0, 0, 1)      # DROPFILES 头，fWide=1
        data += "\0".join(paths).encode("utf-16-le") + b"\0\0"
        h = k32.GlobalAlloc(0x0002, len(data))
        if not h:
            return False
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_HDROP, int(h))
        finally:
            win32clipboard.CloseClipboard()
        return True

    @staticmethod
    def paste():
        """Ctrl+V 到当前焦点控件"""
        try:
            uia.SendKeys("{Ctrl}v", waitTime=0.2)
            return True
        except Exception:
            return False

    @staticmethod
    def _remember(key, val):
        """兜底认出来的节点顺手记进配置，下次直接命中，微信再小改版也不用手改"""
        try:
            val = (val or "").strip()
            if val and (store.config(key, "") or "") != val:
                store.set_config(key, val)
        except Exception:
            pass

    @staticmethod
    def autodetect():
        """扫一遍目标界面，猜出四个参数该填什么——界面改了名，用户点一下这个就行。
        飞书（v1.5.0.4）的锚点都是类名且固定，直接填，不用扫。"""
        out = {"wx_process": "", "wx_name_node": "", "wx_input_node": "", "wx_send_btn": ""}
        if wx_target() == TARGET_FEISHU:
            out["wx_name_node"] = "chatWindow_chatName"
            out["wx_input_node"] = "innerdocbody"
            out["wx_send_btn"] = "send-button-container"
            return out
        hwnd = WeChatLink.find_hwnd()
        if not hwnd or uia is None:
            return out
        WxGate.ensure(hwnd)     # 4.x 界面树没物化时先热激活，不然什么都扫不到
        try:
            for w in WeChatDiag.windows():
                if w["hwnd"] == hwnd:
                    out["wx_process"] = os.path.basename(w["exe"])
                    break
        except Exception:
            pass
        root = WeChatSender.root(hwnd)
        if root is None:
            return out
        try:
            field = WeChatSender.input_field(root)
            if field is not None:
                out["wx_input_node"] = (field.AutomationId or field.ClassName or "").strip()
        except Exception:
            pass
        try:
            btn = WeChatSender.send_button(root)
            if btn is not None and (btn.Name or "").strip():
                out["wx_send_btn"] = btn.Name.strip()
        except Exception:
            pass
        try:
            cands = [el for el in WeChatSender.collect(
                root, lambda el: "name" in (el.AutomationId or "").lower())
                if (el.AutomationId or "").strip()]
            if cands:
                def rank(el):
                    aid = el.AutomationId.lower()
                    if "name_label" in aid:
                        return (0, len(aid))
                    if "chat" in aid or "friend" in aid:
                        return (1, len(aid))
                    return (2, len(aid))
                best = min(cands, key=rank).AutomationId
                # 只留最后一段当关键词，配置里那一格本来就是「包含这段文字」
                out["wx_name_node"] = best.split(".")[-1] if "." in best else best
        except Exception:
            pass
        if wx_target() == TARGET_DING:
            # 钉钉：直接找会话头部的 title_label，避免撞上 identity_nick_name 之类的误报
            try:
                im = WeChatSender.find(
                    root, lambda el: "IMViewWidget" in (el.ClassName or ""),
                    depth=20, guard=3000)
                if im is not None:
                    head = WeChatSender.find(
                        im, lambda el: "ChatHeadView" in (el.ClassName or ""),
                        depth=26, guard=4000)
                    if head is not None:
                        t = WeChatSender.find(
                            head, lambda el: "title_label" in (el.AutomationId or "").split(".")[-1],
                            depth=14, guard=600)
                        if t is not None:
                            out["wx_name_node"] = "title_label"
            except Exception:
                pass
        return out


class WeChatDiag:
    """导出「认微信」需要的全部信息：客户点一下，把这个文件发过来就能直接改节点"""

    @staticmethod
    def _ver(path):
        """读 exe 文件版本号，也就是微信版本"""
        try:
            v = ctypes.windll.version
            v.GetFileVersionInfoSizeW.argtypes = [ctypes.c_wchar_p,
                                                  ctypes.POINTER(ctypes.c_uint)]
            v.GetFileVersionInfoSizeW.restype = ctypes.c_uint
            v.GetFileVersionInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint,
                                              ctypes.c_uint, ctypes.c_void_p]
            v.GetFileVersionInfoW.restype = ctypes.c_int
            v.VerQueryValueW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p,
                                         ctypes.POINTER(ctypes.c_void_p),
                                         ctypes.POINTER(ctypes.c_uint)]
            v.VerQueryValueW.restype = ctypes.c_int
            size = v.GetFileVersionInfoSizeW(path, None)
            if not size:
                return ""
            buf = ctypes.create_string_buffer(size)
            if not v.GetFileVersionInfoW(path, 0, size, buf):
                return ""
            ptr = ctypes.c_void_p()
            ln = ctypes.c_uint()
            if not v.VerQueryValueW(ctypes.cast(buf, ctypes.c_void_p), "\\",
                                    ctypes.byref(ptr), ctypes.byref(ln)):
                return ""
            vals = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32 * 4)).contents
            ms, ls = vals[2], vals[3]
            return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
        except Exception:
            return ""

    @staticmethod
    def windows():
        """列出所有「像对接目标」的窗口。进程名可能变成别的，所以除了进程名，
        还按窗口类名和标题一起猜（微信：Qt5xxxx/WeChatMainWndForPC + 微信标题；
        钉钉：dingtalk.exe / Qt5xxxx + 钉钉标题）。"""
        out = []
        ding = wx_target() == TARGET_DING
        feishu = wx_target() == TARGET_FEISHU
        titles = target_def()["titles"]

        def cb(h, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(h)
                exe = _proc_path(pid)
                base = os.path.basename(exe).lower()
                if base in ("wechathelper.exe", "wedingchathelper.exe"):
                    return True          # 助手自己（新老文件名都排除），别把自己当成对端窗口
                cls = win32gui.GetClassName(h) or ""
                title = win32gui.GetWindowText(h) or ""
                r = WeChatLink.rect_of(h)
                if not r:
                    return True
                w, hh = r[2] - r[0], r[3] - r[1]
                if w < 200 or hh < 150:
                    return True
                if feishu:
                    hit = (base in ("feishu.exe", "lark.exe")
                           or (cls == "Chrome_WidgetWin_1" and title in titles))
                elif ding:
                    hit = (base == "dingtalk.exe"
                           or (cls.startswith("Qt5") and title in titles))
                else:
                    hit = (base in ("weixin.exe", "wechat.exe", "wechatappex.exe")
                           or cls == "WeChatMainWndForPC"
                           or (cls.lower().startswith("qt")
                               and title in ("微信", "WeChat", "Weixin")))
                if not hit:
                    return True
                out.append({
                    "hwnd": h, "pid": pid, "exe": exe, "ver": WeChatDiag._ver(exe),
                    "cls": cls, "title": title, "rect": r,
                    "visible": bool(win32gui.IsWindowVisible(h)),
                    "iconic": bool(win32gui.IsIconic(h)),
                })
            except Exception:
                pass
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return out

    @staticmethod
    def tree(root, limit=500):
        """把 UIA 树拍平成文本：控件类型 | 类名 | 节点名 | 节点自动名 | 坐标"""
        from collections import deque
        rows, n = [], 0
        q = deque([(root, 0)])
        while q and n < limit:
            el, d = q.popleft()
            n += 1
            try:
                ct = el.ControlTypeName or ""
            except Exception:
                ct = ""
            try:
                cls = el.ClassName or ""
            except Exception:
                cls = ""
            try:
                aid = el.AutomationId or ""
            except Exception:
                aid = ""
            try:
                nm = (el.Name or "").replace("\n", " ").replace("\r", " ")[:30]
            except Exception:
                nm = ""
            r = WeChatSender._rect(el) or (0, 0, 0, 0)
            rows.append("%s%s | %s | %s | Name=%s | %d,%d,%d,%d" % (
                "  " * min(d, 16), ct, cls or "-", aid or "-", nm, r[0], r[1], r[2], r[3]))
            try:
                for ch in el.GetChildren():
                    q.append((ch, d + 1))
            except Exception:
                pass
        return rows

    @staticmethod
    def report():
        """生成 诊断报告.txt，返回文件路径"""
        lines = []
        lines.append("微钉助手 诊断报告")
        lines.append("时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        try:
            lines.append("程序版本：%s（%s）" % (
                globals().get("APP_VERSION", "?"),
                "打包版" if getattr(sys, "frozen", False) else "源码运行"))
        except Exception:
            pass
        lines.append("系统：%s %s" % (sys.platform, os.environ.get("PROCESSOR_ARCHITECTURE", "")))
        try:
            lines.append("uiautomation：%s / comtypes：%s" % (
                getattr(uia, "__version__", "有") if uia else "没装",
                (__import__("comtypes").__version__ if True else "?")))
        except Exception:
            lines.append("uiautomation：%s" % ("有" if uia else "没装"))
        lines.append("")
        lines.append("== 当前配置 ==")
        lines.append("  对接目标 = %s" % target_def()["label"])
        for k in ("wx_process", "wx_input_node", "wx_name_node", "wx_send_btn", "wx_send_method"):
            lines.append("  %s = %s" % (k, store.config(k, "") or "（空）"))
        lines.append("")
        lines.append("== 微信窗口 ==")
        wins = WeChatDiag.windows()
        wins.sort(key=lambda x: -((x["rect"][2] - x["rect"][0]) * (x["rect"][3] - x["rect"][1])))
        if not wins:
            lines.append("  一个都没找到。（微信没登录 / 没打开？）")
        for w in wins:
            lines.append("  hwnd=%s pid=%s 版本=%s 可见=%s 最小化=%s 尺寸=%dx%d" % (
                w["hwnd"], w["pid"], w["ver"] or "?",
                "是" if w["visible"] else "否", "是" if w["iconic"] else "否",
                w["rect"][2] - w["rect"][0], w["rect"][3] - w["rect"][1]))
            lines.append("    进程：%s" % (w["exe"] or "?"))
            lines.append("    类名：%s   标题：%s" % (w["cls"], w["title"]))
        lines.append("")
        hwnd = WeChatLink.find_hwnd()
        # 微信 4.x 界面树没物化时，下面会全是空结果：先热激活一次再下结论
        gate_note = ""
        if hwnd and uia is not None:
            if wx_target() == TARGET_DING:
                gate_note = "钉钉界面树默认完整暴露（无需热激活）"
            elif wx_target() == TARGET_FEISHU:
                gate_note = ("飞书网页渲染区 UIA 树已热激活" if FeishuGate.ensure(hwnd)
                             else "飞书渲染子窗没找到，树没热起来")
            elif WxGate.ensure(hwnd):
                gate_note = "界面树已物化（mmui 控件可见）"
            else:
                gate_note = "未物化；热激活结果：" + (WxGate.note() or "原因不明")
        lines.append("== 无障碍树状态 ==")
        lines.append("  %s" % (gate_note or "uiautomation 没装，没法判断"))
        lines.append("== 结论 ==")
        lines.append("  窗口：%s" % ("认到 hwnd=%s" % hwnd if hwnd else "没认到"))
        field = btn = None
        if hwnd and uia is not None:
            root0 = WeChatSender.root(hwnd)
            if root0 is not None:
                field = WeChatSender.input_field(root0)
                btn = WeChatSender.send_button(root0)
        if uia is None:
            lines.append("  输入框：uiautomation 没装")
            lines.append("  发送按钮：uiautomation 没装")
            lines.append("  好友名：uiautomation 没装")
        else:
            lines.append("  输入框：%s" % (
                "找到 %s / %s" % (field.ClassName, field.AutomationId) if field is not None
                else "没找到"))
            lines.append("  发送按钮：%s" % (btn.Name if btn is not None else "没找到（会用回车）"))
            lines.append("  好友名：%s" % ((WeChatLink.current_friend(hwnd) or "没读到") if hwnd else "没窗口"))
        lines.append("")
        lines.append("== 程序现在认到的窗口 ==")
        lines.append("  find_hwnd = %s" % (hwnd or "没认到"))
        if uia is None:
            lines.append("  uiautomation 没装，下面是空的")
        else:
            def diag_rank(w):
                # 微信主进程的窗口排前面（WeChatAppEx.exe 是小程序运行时，
                # 拍它的树没有排查价值），程序认到的那个主窗排第一
                main = os.path.basename(w["exe"] or "").lower() in ("weixin.exe", "wechat.exe")
                return (0 if w["hwnd"] == hwnd else (1 if main else 2),
                        -((w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1])))
            big = sorted([w for w in wins if "MessageWindow" not in w["cls"]], key=diag_rank)
            for w in big[:3]:
                root = WeChatSender.root(w["hwnd"])
                lines.append("")
                lines.append("== 界面节点（hwnd=%s 类名=%s）==" % (w["hwnd"], w["cls"]))
                if root is None:
                    lines.append("  读不到这棵树")
                    continue
                field = WeChatSender.input_field(root)
                btn = WeChatSender.send_button(root)
                lines.append("  输入框：%s" % (
                    "%s / %s / %s" % (field.ClassName, field.AutomationId, field.ControlTypeName)
                    if field is not None else "没找到"))
                lines.append("  发送按钮：%s" % (
                    "%s" % btn.Name if btn is not None else "没找到（会用回车）"))
                lines.append("  好友名：%s" % (WeChatLink.current_friend(w["hwnd"]) or "没读到"))
                lines.append("")
                lines.append("  树（控件类型 | 类名 | 节点名 | 自动名 | 坐标）：")
                for row in WeChatDiag.tree(root, 500):
                    lines.append("    " + row)
        text = "\n".join(lines) + "\n"
        path = os.path.join(store.BASE or os.getcwd(), "诊断报告.txt")
        try:
            with open(path, "w", encoding="utf-8-sig") as fh:
                fh.write(text)
        except Exception:
            path = os.path.join(os.path.expanduser("~"), "诊断报告.txt")
            with open(path, "w", encoding="utf-8-sig") as fh:
                fh.write(text)
        return path


ICON_REPLY = "\uE8BD"
ICON_EDIT = "\uE70F"
ICON_SET = "\uE713"
ICON_CLOSE = "\uE711"
ICON_ADD = "\uE710"
ICON_DEL = "\uE74D"
ICON_PIC = "\uEB9F"
ICON_FILE = "\uE7C3"
ICON_CHK = "\uE73E"
ICON_SEARCH = "\uE721"
ICON_EYE_OPEN = "\uE890"       # 眼睛（View）：显示常用短语
ICON_EYE_CLOSED = "\uED1A"     # 划线眼睛（Hide）：隐藏常用短语
ICON_MAIN_HIDE = "\uE921"       # ChromeMinimize：主面板显示中，点它收起主面板
ICON_MAIN_SHOW = "\uE922"       # ChromeMaximize：主面板已收起，点它唤回主面板

# 表情库：话术里能插进去的常用表情（一格 9 个，按分类切换）
EMOJI_GROUPS = [
    ("常用", "😊 😄 👍 🙏 ❤️ 🎉 ✅ ❗ 😂 🤝 💪 🙌 😉 😍 🥰 😘 👌 ✌️ 🔥 ✨ ⭐ 💯 💰 📦 📅 ⏰ 📞 ☕ 🌹 🎁"),
    ("笑脸", "😀 😃 😄 😁 😆 😅 🤣 😂 🙂 🙃 😉 😊 😇 🥰 😍 🤩 😘 😗 😚 😙 😋 😛 😜 🤪 😝 🤑 🤗 🤭 🤫 🤔 🙄 😏 😌 😔 😪 😴 😷 🥺"),
    ("手势", "👍 👎 👌 ✌️ 🤞 🤟 🤘 🤙 👈 👉 👆 👇 ☝️ 👏 🙌 🤝 🙏 💪 ✋ 🤚 👋 🖖 👊 ✊ 🫶 👐 🤲 🙇 🙋"),
    ("心情", "❤️ 🧡 💛 💚 💙 💜 🖤 🤍 💔 ❣️ 💕 💞 💓 💗 💖 💘 💝 💯 🔥 ✨ ⭐ 🌟 💫 ⚡ ☀️ 🌙 🌈 💤 😭 😢 😤 😡"),
    ("动物", "🐶 🐱 🐭 🐹 🐰 🦊 🐻 🐼 🐨 🐯 🦁 🐮 🐷 🐸 🐵 🐔 🐧 🐦 🐤 🦆 🦉 🐺 🐴 🦄 🐝 🦋 🐢 🐍 🐙 🐟 🐬 🐳"),
    ("美食", "🍎 🍊 🍋 🍌 🍉 🍇 🍓 🍒 🍑 🥭 🍍 🥥 🍞 🍔 🍟 🍕 🌭 🍿 🍰 🎂 🍫 🍬 🍭 ☕ 🍵 🥤 🍺 🍻 🥂 🍜 🍚 🍲 🥟 🍤 🥗"),
    ("物品", "🎁 🎉 🎊 🎈 🎀 💐 🕯️ 🎵 🎶 📱 💻 ⌨️ 📷 🎧 🎤 🎸 🎹 🎬 📺 💡 📦 📫 📝 ✏️ 📌 📎 🔒 🔑 ⏰ 💰 💳 🧾 📅 🗂️"),
    ("符号", "✅ ❌ ❗ ❓ ⚠️ ♻️ 🔴 🟠 🟡 🟢 🔵 🟣 ⚫ ⚪ 🔺 🔻 ▶️ ⏸️ ➡️ ⬅️ ⬆️ ⬇️ 🔄 🔁 ➕ ➖ ✔️ ✖️ 🎯 💬 💭"),
]


def qt_font(family, size, weight=QFont.Normal):
    f = QFont(family)
    f.setPixelSize(int(round(size)))
    f.setWeight(weight)
    return f


def qss_font(size, weight="normal", color=TEXT):
    return f"font-family:'{FONT}'; font-size:{size}px; font-weight:{weight}; color:{color};"


def label_qss(family, size, weight="normal", color=TEXT):
    """可指定字体族的文字样式（label() 也可以事后用它重刷字体）"""
    return (f"font-family:'{family}'; font-size:{size:.1f}px;"
            f" font-weight:{weight}; color:{color}; background:transparent;")


def label(text, size=12, weight="normal", color=TEXT):
    lb = QLabel(text)
    lb.setProperty("px0", float(size))
    lb.setProperty("pxw", weight)
    lb.setProperty("pxc", color)
    lb.setStyleSheet(qss_font(size, weight, color) + " background:transparent;")
    lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return lb


def vline(color=LINE, height=1):
    w = QWidget()
    w.setFixedHeight(height)
    w.setStyleSheet(f"background:{color};")
    w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return w


def flat_btn(text, size=11.5, color="#5A5A5A", bg=NAV_BG, hover=NAV_BG_HOVER, h=30, pad=12):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(h)
    b.setStyleSheet(
        f"QPushButton {{ {qss_font(size, 'normal', color)} background:{bg};"
        f" border:none; border-radius:{h//2}px; padding:0 {pad}px; }}"
        f"QPushButton:hover {{ background:{hover}; }}"
    )
    return b


def primary_btn(text, size=12, h=34):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(h)
    b.setStyleSheet(
        f"QPushButton {{ {qss_font(size, '500', '#FFFFFF')} background:{GREEN};"
        f" border:none; border-radius:{h//2}px; padding:0 18px; }}"
        f"QPushButton:hover {{ background:{GREEN_DARK}; }}"
    )
    return b


def icon_btn(icon, color=SUB, size=26, fs=12, danger=False):
    b = QPushButton(icon)
    b.setFixedSize(size, size)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(
        f"QPushButton {{ font-family:'{ICON_FONT}'; font-size:{fs}px; color:{color};"
        f" border:none; border-radius:{size//2}px; background:transparent; }}"
        f"QPushButton:hover {{ background:{RED_SOFT if danger else NAV_BG_HOVER};"
        f" color:{RED if danger else TEXT}; }}"
        f"QPushButton:disabled {{ color:#C2C6CD; background:transparent; }}"
    )
    return b


def line_edit(placeholder, height=34, size=12):
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    e.setFixedHeight(height)
    e.setStyleSheet(
        f"QLineEdit {{ {qss_font(size, 'normal', TEXT)} background:{INPUT_BG};"
        f" border:1px solid {LINE}; border-radius:8px; padding:0 10px;"
        f" selection-background-color:{GREEN_SOFT}; selection-color:{GREEN}; }}"
        f"QLineEdit:focus {{ border:1px solid {GREEN}; }}"
    )
    return e


def text_edit(placeholder, height=110, size=12.5, family=None, fg=None, bg=None):
    e = QTextEdit()
    e.setObjectName("te")
    e.setPlaceholderText(placeholder)
    e.setFixedHeight(height)
    fam = family or FONT
    e.setStyleSheet(
        f"#te {{ font-family:'{fam}'; font-size:{size}px; color:{fg or TEXT};"
        f" background:{bg or INPUT_BG};"
        f" border:1px solid {LINE}; border-radius:8px; padding:8px 10px;"
        f" selection-background-color:{GREEN_SOFT}; selection-color:{GREEN}; }}"
        f"#te:focus {{ border:1px solid {GREEN}; }}"
        f"#te QScrollBar:vertical {{ background:transparent; width:8px; margin:2px; }}"
        f"#te QScrollBar::handle:vertical {{ background:#D8D8D8; border-radius:3px; min-height:26px; }}"
        f"#te QScrollBar::add-line:vertical, #te QScrollBar::sub-line:vertical {{ height:0; }}"
    )
    return e


def white_card(inner, margins=(12, 10, 12, 12), fixed_height=None, bg=None):
    box = QFrame()
    box.setObjectName("card")
    box.setStyleSheet(f"#card {{ background:{bg or CARD}; border:1px solid {LINE};"
                      " border-radius:10px; }")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(*margins)
    lay.setSpacing(0)
    lay.addWidget(inner)
    if fixed_height:
        box.setFixedHeight(fixed_height)
    return box


def scroll_area(host, bar_min=26):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setWidget(host)
    sc.setStyleSheet(
        "QScrollArea { background:transparent; border:none; }"
        "QScrollArea > QWidget > QWidget { background:transparent; }"
        "QScrollBar:vertical { background:transparent; width:8px; margin:2px; }"
        f"QScrollBar::handle:vertical {{ background:#D8D8D8; border-radius:3px; min-height:{bar_min}px; }}"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }"
        "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }"
    )
    return sc


class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _do_layout(self, rect, test_only):
        x, y, line_h = rect.x(), rect.y(), 0
        for item in self._items:
            w, h = item.sizeHint().width(), item.sizeHint().height()
            if x + w > rect.right() + 1 and line_h > 0:
                x, y = rect.x(), y + line_h + self._spacing
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(x, y, w, h))
            x += w + self._spacing
            line_h = max(line_h, h)
        return y + line_h - rect.y()


# 各窗口标题栏底色：用柔和但可辨识的颜色，方便一眼看出当前是哪个窗
HEAD_GREEN = "#E4F5EC"
HEAD_AMBER = "#FBEEDA"
HEAD_BLUE = "#E7F0FB"
HEAD_NEUTRAL = "#EDEFF3"


def head_bar(title, color, on_close, height=46, size=13):
    """统一的窗口标题栏：带底色 + 标题 + 关闭钮"""
    head = QWidget()
    head.setAttribute(Qt.WA_StyledBackground, True)
    head.setFixedHeight(height)
    head.setStyleSheet(
        f"background:{color}; border-top-left-radius:{RADIUS}px;"
        f" border-top-right-radius:{RADIUS}px;")
    hl = QHBoxLayout(head)
    hl.setContentsMargins(16, 0, 12, 0)
    hl.addWidget(label(title, size, "500", TEXT))
    hl.addStretch(1)
    close = icon_btn(ICON_CLOSE, danger=True)
    close.clicked.connect(on_close)
    hl.addWidget(close)
    return head


# ============================================================
# 窗口基类
# ============================================================
class RoundedWindow(QWidget):
    def __init__(self, w, h, bg=BG, resizable=False, min_size=(600, 520), flexible=False,
                 tool=False):
        super().__init__()
        # tool=True（v1.5.0.2）：任务栏不显示本窗口按钮（有托盘就够）
        self.setWindowFlags(Qt.FramelessWindowHint | (Qt.Tool if tool else Qt.Window))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resizable = resizable
        self._min_size = min_size
        if resizable:
            self.resize(w, h)
            self.setMinimumSize(*min_size)
        elif flexible:      # 不锁尺寸、也不给拖拽缩放把手（主窗跟随微信高度用）
            self.resize(w, h)
            self.setMinimumSize(*min_size)
        else:
            self.setFixedSize(w, h)
        self._bg = QColor(bg)
        self._drag_from = None
        self._resize_edge = None
        self._resize_origin = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        p.fillPath(path, self._bg)

    def set_head_color(self, color):
        head = getattr(self, "head_widget", None)
        if head is None:
            return
        head.setStyleSheet(
            f"background:{color}; border-top-left-radius:{RADIUS}px;"
            f" border-top-right-radius:{RADIUS}px;")

    def set_window_bg(self, color):
        self._bg = QColor(color)
        self.update()

    def _edge_at(self, pos):
        if not self.resizable:
            return None
        m = 7
        w, h = self.width(), self.height()
        edge = ""
        if pos.x() <= m:
            edge += "l"
        if pos.x() >= w - m:
            edge += "r"
        if pos.y() >= h - m:
            edge += "b"
        return edge or None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            edge = self._edge_at(event.position().toPoint())
            if edge:
                self._resize_edge = edge
                self._resize_origin = (event.globalPosition().toPoint(), self.geometry())
                return
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._resize_edge and event.buttons() & Qt.LeftButton and self._resize_origin:
            gp = event.globalPosition().toPoint()
            o_gp, o_geo = self._resize_origin
            dx, dy = gp.x() - o_gp.x(), gp.y() - o_gp.y()
            g = QRect(o_geo)
            if "l" in self._resize_edge:
                width = max(self._min_size[0], o_geo.width() - dx)
                g.setLeft(o_geo.right() - width + 1)
            if "r" in self._resize_edge:
                g.setWidth(max(self._min_size[0], o_geo.width() + dx))
            if "b" in self._resize_edge:
                g.setHeight(max(self._min_size[1], o_geo.height() + dy))
            self.setGeometry(g)
            return
        if self._drag_from is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_from)
            return
        if self.resizable and not event.buttons():
            edge = self._edge_at(event.position().toPoint())
            if edge in ("l", "r"):
                self.setCursor(Qt.SizeHorCursor)
            elif edge == "b":
                self.setCursor(Qt.SizeVerCursor)
            else:
                self.unsetCursor()

    def mouseReleaseEvent(self, event):
        self._drag_from = None
        self._resize_edge = None
        self._resize_origin = None

    def center_on_screen(self):
        screen = self.screen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2,
                  max(30, screen.center().y() - self.height() // 2))


class RoundDialog(QDialog):
    def __init__(self, w, h, title, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(w, h)
        self.setModal(True)
        self._drag_from = None

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)

        self.head_widget = head_bar(title, HEAD_NEUTRAL, self.reject, height=44)
        self.root.addWidget(self.head_widget)
        self.root.addWidget(vline())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        p.fillPath(path, QColor(BG))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_from is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, event):
        self._drag_from = None


class NavButton(QWidget):
    def __init__(self, icon, text, danger=False, on_click=None, bg=NAV_BG, fg=None,
                 width=116):
        super().__init__()
        self.icon, self.text, self.danger, self.on_click = icon, text, danger, on_click
        self.bg = QColor(bg)
        self.fg = QColor(fg) if fg else None
        self._w = width
        self.setFixedSize(width, 54)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False

    def set_bg(self, color):
        self.bg = QColor(color)
        self.update()

    def set_fg(self, color):
        self.fg = QColor(color) if color else None
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.on_click:
            self.on_click()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        if self._hover:
            base = QColor(RED_SOFT if self.danger else self.bg.darker(106))
        else:
            base = QColor(self.bg)
        p.fillPath(path, base)
        if self._hover and self.danger:
            fg = QColor(RED)
        elif self.fg is not None:
            fg = QColor(self.fg)
        else:
            fg = QColor("#FFFFFF" if self.bg.lightness() < 150 else NAV_FG)
        p.setPen(fg)
        p.setFont(qt_font(ICON_FONT, 15))
        p.drawText(QRectF(0, 9, self._w, 20), Qt.AlignHCenter | Qt.AlignVCenter, self.icon)
        p.setFont(qt_font(FONT, 11))
        p.drawText(QRectF(0, 30, self._w, 18), Qt.AlignHCenter | Qt.AlignVCenter, self.text)


class Chip(QWidget):
    def __init__(self, text, index, checked, on_click, color=GREEN):
        super().__init__()
        self.text, self.index, self.checked, self.on_click = text, index, checked, on_click
        self.color = QColor(color)
        self.setCursor(Qt.PointingHandCursor)
        try:
            self.size_px = float(store.config("cat_chip_size", "11") or 11)
        except ValueError:
            self.size_px = 11.0
        self.fam = store.config("cat_chip_font", FONT) or FONT
        self.fg = store.config("cat_chip_fg", "") or ""
        self.tint = (store.config("cat_chip_tint", "1") or "1") == "1"
        self.flat_bg = QColor(store.config("cat_chip_bg", "#F4F5F7") or "#F4F5F7")
        fm = QFontMetrics(qt_font(self.fam, self.size_px))
        self.setFixedSize(fm.horizontalAdvance(text) + 24,
                          max(26, int(round(self.size_px * 2.55)) + 4))
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.on_click(self.index)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                            self.height() / 2.0, self.height() / 2.0)
        if self.checked:
            p.fillPath(path, self.color)
            p.setPen(QColor("#FFFFFF"))
        else:
            if self.tint:
                soft = QColor(self.color)
                soft.setAlpha(34 if self._hover else 20)
                p.fillPath(path, soft)
                edge = QColor(self.color)
                edge.setAlpha(110)
                p.setPen(QPen(edge, 1))
            else:
                base = QColor(self.flat_bg)
                if self._hover:
                    base = base.darker(104)
                p.fillPath(path, base)
                p.setPen(QPen(base.darker(112), 1))
            p.drawPath(path)
            p.setPen(QColor(self.fg) if self.fg else self.color.darker(125))
        p.setFont(qt_font(self.fam, self.size_px))
        p.drawText(self.rect(), Qt.AlignCenter, self.text)


class SegButton(QWidget):
    """分段选择按钮（自绘）。不用 QComboBox —— 它的下拉在本机经常弹到错位置，看着像没反应。"""

    def __init__(self, items, index, on_change, seg_w=92, height=32):
        super().__init__()
        self.items = list(items)
        self.index = index
        self.on_change = on_change
        self.seg_w, self.hh = seg_w, height
        self.setFixedSize(seg_w * len(self.items) + 2, height)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = -1

    def _seg_at(self, x):
        return max(0, min(len(self.items) - 1, int(x // self.seg_w)))

    def mouseMoveEvent(self, event):
        i = self._seg_at(event.position().x())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()

    def set_items(self, items):
        """更新分段文字（对接目标切换时「微信左侧」→「钉钉左侧」）"""
        if list(items) == self.items:
            return
        self.items = list(items)
        self._hover = -1
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        i = self._seg_at(event.position().x())
        if i != self.index:
            self.index = i
            self.update()
            self.on_change(i)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, r.height() / 2.0, r.height() / 2.0)
        p.fillPath(path, QColor("#F2F3F5"))
        p.setPen(QPen(QColor("#E2E4E8"), 1))
        p.drawPath(path)
        for i, txt in enumerate(self.items):
            seg = QRectF(1 + i * self.seg_w, 1, self.seg_w, self.height() - 2)
            if i == self.index:
                sp = QPainterPath()
                sp.addRoundedRect(seg.adjusted(1, 1, -1, -1),
                                  (seg.height() - 2) / 2.0, (seg.height() - 2) / 2.0)
                p.fillPath(sp, QColor("#FFFFFF"))
                p.setPen(QPen(QColor("#DDE0E5"), 1))
                p.drawPath(sp)
                p.setPen(QColor(GREEN))
            else:
                p.setPen(QColor(TEXT if i == self._hover else SUB))
            p.setFont(qt_font(FONT, 11.5))
            p.drawText(seg, Qt.AlignCenter, txt)


class TipLayer(QWidget):
    """窗口内浮层提示：白底圆角卡片。

    不用系统 QToolTip —— 它是半透明独立窗口，在部分机器上会被合成成纯黑方块。
    """

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self._text = ""
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setObjectName("tipLayer")
        self.hide()

    def show_tip(self, text, anchor_global):
        if not text:
            return
        self._text = text
        fm = QFontMetrics(qt_font(FONT, 12))
        max_w = min(330, max(160, self.host.width() - 24))
        br = fm.boundingRect(QRect(0, 0, max_w - 24, 10000), Qt.TextWordWrap, text)
        width = min(max_w, br.width() + 26)
        height = br.height() + 20

        p = self.host.mapFromGlobal(anchor_global)
        x = p.x() + 12
        y = p.y() + 16
        if x + width > self.host.width() - 8:
            x = self.host.width() - width - 8
        if y + height > self.host.height() - 8:
            y = p.y() - height - 10
        x = max(8, x)
        y = max(8, y)
        self.setGeometry(x, y, width, height)
        self.show()
        self.raise_()
        self.update()

    def hide_tip(self):
        self._text = ""
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        p.fillPath(path, QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#DCDEE3"), 1))
        p.drawPath(path)
        p.setPen(QColor(TEXT))
        p.setFont(qt_font(FONT, 12))
        p.drawText(self.rect().adjusted(13, 10, -13, -10),
                   Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, self._text)


def tip_layer_of(host):
    layer = getattr(host, "tip_layer", None)
    if layer is None:
        layer = TipLayer(host)
        host.tip_layer = layer
    return layer


class ScriptCard(QWidget):
    """主窗口话术条：白卡 + 右侧发送圆钮"""

    def __init__(self, sid, text, sent, has_attach, on_send, raw=None, on_double=None):
        super().__init__()
        self.sid, self.text, self.sent = sid, text, sent
        self.has_attach, self.on_send = has_attach, on_send
        self.on_double = on_double
        self.raw = raw if raw is not None else text
        self.tip_text = ""
        self.setFixedHeight(48)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False
        self.size_px, self.fam, self.fg, self.card_bg = script_style()
        self._refresh_tip()

    def _avail(self):
        right = 88 if self.has_attach else 62
        return self.width() - right + 8

    def _refresh_tip(self):
        fm = QFontMetrics(qt_font(self.fam, self.size_px))
        self.tip_text = tip_text(self.raw) if fm.horizontalAdvance(self.text) > self._avail() else ""
        self.setToolTip("")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_tip()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        if self.tip_text:
            layer = tip_layer_of(self.window())
            layer.show_tip(self.tip_text, self.mapToGlobal(QPoint(120, 20)))

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        layer = getattr(self.window(), "tip_layer", None)
        if layer is not None:
            layer.hide_tip()

    def mouseReleaseEvent(self, event):
        # 只有点在右侧那个圆钮上才算「点一下就发」，
        # 卡片中间的位置留给双击，免得双击时连发两次
        if event.button() == Qt.LeftButton and self.on_send is not None:
            if event.position().x() >= self.width() - 52:
                self.on_send(self.sid)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and self.on_double is not None:
            self.on_double(self.sid)

    def flash(self, ms=2600):
        """发出去后短暂变灰（标出刚发的是哪条），过几秒自己恢复"""
        self._flash_until = time.monotonic() + ms / 1000.0
        self.update()

    def flash_active(self):
        return getattr(self, "_flash_until", 0.0) > time.monotonic()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        base = QColor(self.card_bg)
        if base.lightness() < 240:
            fill = base.lighter(97)
        else:
            fill = QColor("#FBFBFB")
        p.fillPath(path, fill if self._hover else base)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawPath(path)

        font = qt_font(self.fam, self.size_px)
        fm = QFontMetrics(font)
        p.setFont(font)
        p.setPen(QColor("#B8B8B8" if (self.sent or self.flash_active()) else self.fg))
        right = 62 if not self.has_attach else 88
        p.drawText(QRectF(14, 0, self.width() - right, 48), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self.text, Qt.ElideRight, self.width() - right + 8))

        if self.has_attach:
            p.setFont(qt_font(ICON_FONT, 11))
            p.setPen(QColor("#B8B8B8"))
            p.drawText(QRectF(self.width() - 84, 0, 20, 48), Qt.AlignCenter, ICON_PIC)

        cx, cy, r = self.width() - 26, 24, 14
        circle = QPainterPath()
        circle.addEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        busy = self.sent or self.flash_active()
        p.fillPath(circle, QColor(GREEN_SOFT if not busy else "#F2F3F5"))
        if busy:
            p.setPen(QColor("#C0C0C0"))
            p.setFont(qt_font(ICON_FONT, 11))
            p.drawText(QRectF(cx - r, cy - r, 2 * r, 2 * r), Qt.AlignCenter, ICON_CHK)
        else:
            tri = QPolygonF([QPoint(cx - 4, cy - 5), QPoint(cx + 5, cy), QPoint(cx - 4, cy + 5)])
            p.setBrush(QColor(GREEN))
            p.setPen(Qt.NoPen)
            p.drawPolygon(tri)


class ToggleSwitch(QWidget):
    def __init__(self, checked=True, on_toggle=None):
        super().__init__()
        self.checked = checked
        self.on_toggle = on_toggle
        self.setFixedSize(44, 24)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(44, 24)

    def set_checked(self, value):
        self.checked = bool(value)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.checked = not self.checked
            self.update()
            if self.on_toggle:
                self.on_toggle(self.checked)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        track = QPainterPath()
        track.addRoundedRect(QRectF(0, 0, 44, 24), 12, 12)
        p.fillPath(track, QColor(GREEN if self.checked else "#D9DBE0"))
        knob = QPainterPath()
        knob.addRoundedRect(QRectF(23 if self.checked else 1, 1, 22, 22), 11, 11)
        p.fillPath(knob, QColor("#FFFFFF"))


def note_style():
    """备注区样式：字号 / 字体 / 文字色 / 背景色，全部来自配置表"""
    try:
        size = float(store.config("note_font_size", "12.5") or 12.5)
    except ValueError:
        size = 12.5
    fam = store.config("note_font", FONT) or FONT
    fg = store.config("note_fg", TEXT) or TEXT
    bg = store.config("note_bg", INPUT_BG) or INPUT_BG
    return size, fam, fg, bg


def note_box(placeholder, height):
    size, fam, fg, bg = note_style()
    return text_edit(placeholder, height, size, fam, fg, bg)


def script_style():
    """主界面分类话术样式：字号 / 字体 / 文字色 / 卡片底色"""
    try:
        size = float(store.config("script_size", "12") or 12)
    except ValueError:
        size = 12.0
    fam = store.config("script_font", FONT) or FONT
    fg = store.config("script_fg", TEXT) or TEXT
    bg = store.config("script_bg", CARD) or CARD
    return size, fam, fg, bg


def reply_style():
    """回复窗样式：分类与话术的字号、字体、文字色、底色"""
    def num(key, dft):
        try:
            return float(store.config(key, str(dft)) or dft)
        except ValueError:
            return float(dft)
    bg = store.config("reply_cat_bg", "transparent") or "transparent"
    if bg.lower() in ("transparent", "none"):
        bg = ""
    return dict(
        cat_size=num("reply_cat_size", 14),
        cat_fg=store.config("reply_cat_fg", TEXT) or TEXT,
        cat_font=store.config("reply_cat_font", FONT) or FONT,
        cat_bg=bg,
        script_size=num("reply_script_size", 12.5),
        name_size=num("reply_name_size", 11.5),
        script_fg=store.config("reply_script_fg", TEXT) or TEXT,
        script_font=store.config("reply_script_font", FONT) or FONT,
        script_bg=store.config("reply_script_bg", CARD) or CARD,
    )


def tip_text(text, per_line=24):
    """把长文本按字符数软换行，作为纯文本悬停提示（不用富文本，避免渲染成黑块）"""
    src = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not src.strip():
        return ""
    out = []
    for raw in src.split("\n"):
        raw = raw.rstrip()
        while len(raw) > per_line:
            cut = per_line
            while cut > 8 and raw[cut - 1] in " ，。、！？；：,.!?;:":
                cut -= 1
            out.append(raw[:cut])
            raw = raw[cut:]
        out.append(raw)
    return "\n".join(out)


def cat_color(color):
    """分类是否用颜色区分的开关；关掉时统一用微信绿"""
    if (store.config("cat_color_on", "1") or "1") == "1":
        return color or GREEN
    return GREEN


# ============================================================
# 对话框：输入 / 确认
# ============================================================
class Swatch(QWidget):
    """色板小圆点"""

    def __init__(self, color, checked, on_click, size=40):
        super().__init__()
        self.color = color
        self.checked = checked
        self.on_click = on_click
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.on_click(self.color)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        s = self.width()
        m = s * 0.12
        ring = QRectF(m, m, s - 2 * m, s - 2 * m)
        if self.checked:
            soft = QColor(c)
            soft.setAlpha(80)
            p.setPen(QPen(soft, max(3, s * 0.1)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(ring.adjusted(-s * 0.09, -s * 0.09, s * 0.09, s * 0.09))
        elif self._hover:
            soft = QColor(c)
            soft.setAlpha(65)
            p.setPen(Qt.NoPen)
            p.setBrush(soft)
            p.drawEllipse(ring.adjusted(-s * 0.09, -s * 0.09, s * 0.09, s * 0.09))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(ring)
        p.setPen(QPen(QColor(0, 0, 0, 20), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(ring)
        if self.checked:
            dark = QColor("#3D3D3D") if c.lightness() > 170 else QColor("#FFFFFF")
            p.setPen(QPen(dark, max(1.6, s * 0.06)))
            k = s / 40.0
            path = QPainterPath()
            path.moveTo(11 * k, 17 * k)
            path.lineTo(15.5 * k, 21.5 * k)
            path.lineTo(23 * k, 13 * k)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)


class CategoryDialog(RoundDialog):
    """分类名称 + 颜色（20 色预设，两行铺开）"""

    def __init__(self, title, value="", color=None):
        super().__init__(500, 348, title)
        self.value = None
        self.color = color or store.PALETTE[0]
        self.swatches = {}

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(18, 12, 18, 16)
        bl.setSpacing(8)

        bl.addWidget(label("分类名称", 12, "normal", SUB))
        self.edit = line_edit("例如：续租提醒", 36)
        self.edit.setText(value)
        self.edit.selectAll()
        bl.addWidget(self.edit)

        bl.addSpacing(4)
        chead = QHBoxLayout()
        chead.addWidget(label("分类颜色", 12, "normal", SUB), 1)
        custom = flat_btn("自定义取色", 10.5, GREEN, h=26, pad=12)
        custom.clicked.connect(self.pick_custom_color)
        chead.addWidget(custom)
        bl.addLayout(chead)

        self.flow_host = QWidget()
        self.flow_host.setStyleSheet("background:transparent;")
        FlowLayout(self.flow_host, spacing=6)
        bl.addWidget(self.flow_host)
        self.rebuild_colors()
        bl.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = flat_btn("取消", 12, h=34, pad=18)
        cancel.clicked.connect(self.reject)
        ok = primary_btn("保存", 12, 34)
        ok.clicked.connect(self.accept_value)
        row.addWidget(cancel)
        row.addWidget(ok)
        bl.addLayout(row)
        self.root.addWidget(body, 1)
        self.edit.returnPressed.connect(self.accept_value)

    def rebuild_colors(self):
        lay = self.flow_host.layout()
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.swatches = {}
        colors = list(store.PALETTE)
        if self.color and self.color.upper() not in [c.upper() for c in colors]:
            colors.insert(0, self.color)
        for c in colors:
            sw = Swatch(c, c.upper() == self.color.upper(), self.pick_color, size=38)
            self.swatches[c.upper()] = sw
            lay.addWidget(sw)

    def pick_color(self, color):
        self.color = color.upper()
        for c, sw in self.swatches.items():
            sw.checked = (c == self.color)
            sw.update()

    def pick_custom_color(self):
        c = QColorDialog.getColor(QColor(self.color), self, "选择分类颜色")
        if c.isValid():
            self.color = c.name().upper()
            self.rebuild_colors()

    def accept_value(self):
        self.value = self.edit.text().strip()
        if self.value:
            self.accept()


class ConfirmDialog(RoundDialog):
    def __init__(self, title, message, ok_text="确定删除", danger=True):
        super().__init__(440, 230, title)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 16, 20, 16)
        bl.setSpacing(10)
        msg = label(message, 12.5, "normal", "#5A5A5A")
        msg.setWordWrap(True)
        msg.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        bl.addWidget(msg)
        bl.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = flat_btn("取消", 12, h=34, pad=18)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(ok_text)
        ok.setCursor(Qt.PointingHandCursor)
        ok.setFixedHeight(34)
        ok.setStyleSheet(
            f"QPushButton {{ {qss_font(12, '500', '#FFFFFF')} background:{RED if danger else GREEN};"
            f" border:none; border-radius:17px; padding:0 18px; }}"
            f"QPushButton:hover {{ background:{'#C93A3F' if danger else GREEN_DARK}; }}"
        )
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        bl.addLayout(row)
        self.root.addWidget(body, 1)


# ============================================================
# 话术编辑对话框（支持图片 / 文件）
# ============================================================
class EmojiPicker(RoundDialog):
    """独立的表情库：分好类，点一下就插到话术光标处"""

    COLS = 9

    def __init__(self, parent=None, on_pick=None):
        # parent 必须真的传给 QDialog：挂到编辑弹窗上，子窗口才永远在它
        # 上层、也不被它的模态拦截；不传就成了顶层窗口，会被压在模态弹窗
        # 下面点不了（v1.3.4 修复的 bug）
        super().__init__(480, 400, "表情库", parent)
        self.setModal(False)
        self.on_pick = on_pick
        self.tab_btns = []

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 10, 14, 12)
        bl.setSpacing(8)

        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        tabs.setContentsMargins(0, 0, 0, 0)
        for i, (name, _) in enumerate(EMOJI_GROUPS):
            b = QPushButton(name)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(26)
            b.clicked.connect(lambda _=False, k=i: self.switch_group(k))
            tabs.addWidget(b)
            self.tab_btns.append(b)
        tabs.addStretch(1)
        bl.addLayout(tabs)

        self.grid_host = QWidget()
        self.grid_host.setMaximumWidth(self.COLS * 46 + (self.COLS - 1) * 2)
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(2)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)
        row0 = QHBoxLayout()
        row0.setContentsMargins(0, 0, 0, 0)
        row0.addWidget(self.grid_host, 0, Qt.AlignLeft | Qt.AlignTop)
        row0.addStretch(1)
        hv.addLayout(row0)
        hv.addStretch(1)
        bl.addWidget(scroll_area(holder, 24), 1)

        self.hint = label("点一下就插到光标位置，可以连着点好几个", 10.5, "normal", SUB)
        bl.addWidget(self.hint)
        self.root.addWidget(body, 1)

        self.switch_group(0)

    def switch_group(self, k):
        for i, b in enumerate(self.tab_btns):
            on = (i == k)
            b.setStyleSheet(
                f"QPushButton {{ border:none; border-radius:8px; padding:3px 10px;"
                f" background:{GREEN_SOFT if on else NAV_BG};"
                f" {qss_font(10.5, '600' if on else 'normal', GREEN_DARK if on else SUB)} }}"
                f"QPushButton:hover {{ background:{GREEN_SOFT}; }}")
        self.fill_grid(k)

    def fill_grid(self, k):
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        emojis = EMOJI_GROUPS[k][1].split()
        for i, ch in enumerate(emojis):
            b = QPushButton(ch)
            b.setFixedSize(46, 42)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { border:none; border-radius:8px; background:transparent;"
                f" font-family:'Segoe UI Emoji'; font-size:17px; color:{TEXT}; }}"
                "QPushButton:hover { background:#F2FBF6; }")
            b.clicked.connect(lambda _=False, c=ch: self.pick(c))
            self.grid.addWidget(b, i // self.COLS, i % self.COLS)
        self.grid.setColumnStretch(self.COLS, 1)

    def pick(self, ch):
        if self.on_pick is not None:
            self.on_pick(ch)
        else:
            QApplication.clipboard().setText(ch)
            self.hint.setText(f"已复制 {ch} 到剪贴板")
            QTimer.singleShot(2000, lambda: self.hint.setText(
                "点一下就插到光标位置，可以连着点好几个"))


class ScriptDialog(RoundDialog):
    def __init__(self, cat_name, script=None):
        super().__init__(600, 620, f"{'编辑' if script else '新增'}话术 · {cat_name}")
        self.script = script
        self.sid = script["编号"] if script else None
        self.new_attachments = []      # 保存后才入库：(临时路径)
        self.temp_items = []           # 显示用 (attachment_dict 或 临时项)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 12, 16, 16)
        bl.setSpacing(10)

        bl.addWidget(label("话术名称", 11.5, "normal", SUB))
        self.name_edit = line_edit("例如：问候1 / 催尾款", 34)
        self.name_edit.setText(script["名称"] if script else "")
        bl.addWidget(self.name_edit)

        chead = QHBoxLayout()
        chead.setContentsMargins(0, 0, 0, 0)
        chead.addWidget(label("话术内容", 11.5, "normal", SUB))
        chead.addStretch(1)
        emo = flat_btn("😊 表情", 11, GREEN_DARK, GREEN_SOFT, GREEN_SOFT, 26, 10)
        emo.setFont(qt_font(FONT, 11))
        emo.clicked.connect(self.open_emoji)
        chead.addWidget(emo)
        bl.addLayout(chead)
        self.content_edit = text_edit("这里是发送给好友的文字内容", 130, 13)
        self.content_edit.setPlainText(script["内容"] if script else "")
        cur = self.content_edit.textCursor()
        cur.movePosition(QTextCursor.End)
        self.content_edit.setTextCursor(cur)
        bl.addWidget(self.content_edit)

        bl.addWidget(label("备注（仅自己看）", 11.5, "normal", SUB))
        self.note_edit = text_edit("例如：周末用 / 老客户专用", 62, 12)
        self.note_edit.setPlainText(script["备注"] if script else "")
        bl.addWidget(self.note_edit)

        # 附件区
        head = QHBoxLayout()
        head.addWidget(label("图片 / 文件", 11.5, "normal", SUB))
        head.addStretch(1)
        pic = flat_btn("＋ 添加图片", 11, GREEN, GREEN_SOFT, GREEN_SOFT, 28, 12)
        pic.clicked.connect(self.pick_images)
        fileb = flat_btn("＋ 添加文件", 11, "#5A5A5A", NAV_BG, NAV_BG_HOVER, 28, 12)
        fileb.clicked.connect(self.pick_files)
        head.addWidget(pic)
        head.addWidget(fileb)
        bl.addLayout(head)

        self.attach_host = QWidget()
        self.attach_host.setStyleSheet("background:transparent;")
        self.attach_flow = FlowLayout(self.attach_host, spacing=8)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.addWidget(self.attach_host)
        self.attach_scroll = scroll_area(holder, 20)
        self.attach_scroll.setFixedHeight(96)
        bl.addWidget(self.attach_scroll)

        bl.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = flat_btn("取消", 12, h=34, pad=18)
        cancel.clicked.connect(self.reject)
        ok = primary_btn("保存", 12, 34)
        ok.clicked.connect(self.save)
        row.addWidget(cancel)
        row.addWidget(ok)
        bl.addLayout(row)
        self.root.addWidget(body, 1)

        if script:
            for a in store.attachments(self.sid):
                self.temp_items.append(dict(a, 临时=False))
        self.render_attachments()

    # ---- 表情 ----
    def open_emoji(self):
        """打开表情库（v1.3.4：挂在编辑窗上不会被压住；位置优先放编辑窗旁边，
        不盖住话术内容框，两边都放不下才屏幕居中）"""
        dlg = getattr(self, "emoji_dlg", None)
        try:
            if dlg is not None and dlg.isVisible():
                dlg.raise_()               # 已经开着：置顶就好，别反复重建
                dlg.activateWindow()
                return
        except RuntimeError:
            dlg = None
        dlg = EmojiPicker(self, on_pick=self.insert_emoji)
        self.emoji_dlg = dlg
        try:
            scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
            pw, ph = dlg.width(), dlg.height()
            dlgr = self.frameGeometry()
            x = dlgr.left() - pw - 12          # 先放编辑窗左边
            if x < scr.left():
                x = dlgr.right() + 12          # 放不下再试右边
            if x + pw > scr.right():
                x = scr.left() + max(0, (scr.width() - pw) // 2)
            y = max(scr.top(), min(dlgr.top() + 56, scr.bottom() - ph))
            dlg.move(x, y)
        except Exception:
            pass
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def insert_emoji(self, ch):
        cursor = self.content_edit.textCursor()
        cursor.insertText(ch)
        self.content_edit.setTextCursor(cursor)
        self.content_edit.setFocus()

    # ---- 附件 ----
    def pick_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择图片", "", "图片 (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        for p in paths:
            self.temp_items.append(dict(编号=None, 类型="图片", 路径=p,
                                        文件名=os.path.basename(p), 临时=True))
        self.render_attachments()

    def pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择文件", "", "所有文件 (*.*)")
        for p in paths:
            self.temp_items.append(dict(编号=None, 类型="文件", 路径=p,
                                        文件名=os.path.basename(p), 临时=True))
        self.render_attachments()

    def render_attachments(self):
        while self.attach_flow.count():
            item = self.attach_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.temp_items:
            hint = label("还没有附件，点右上角添加图片或文件", 11, "normal", PLACEHOLDER)
            hint.setFixedHeight(64)
            self.attach_flow.addWidget(hint)
            return

        for idx, a in enumerate(self.temp_items):
            box = QWidget()
            box.setFixedSize(88, 84)
            box.setStyleSheet(f"background:{CARD}; border:1px solid {LINE}; border-radius:8px;")
            lay = QVBoxLayout(box)
            lay.setContentsMargins(4, 4, 4, 4)
            lay.setSpacing(2)

            if a["类型"] == "图片" and os.path.exists(a["路径"]):
                thumb = QLabel()
                thumb.setFixedSize(76, 52)
                thumb.setAlignment(Qt.AlignCenter)
                pm = QPixmap(a["路径"])
                if not pm.isNull():
                    thumb.setPixmap(pm.scaled(76, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                thumb.setStyleSheet("border:none; background:transparent;")
                lay.addWidget(thumb)
            else:
                ico = label(ICON_FILE, 22, "normal", "#C0C0C0")
                ico.setFont(qt_font(ICON_FONT, 22))
                ico.setFixedHeight(52)
                ico.setAlignment(Qt.AlignCenter)
                lay.addWidget(ico)

            name = label(a["文件名"], 9, "normal", SUB)
            name.setFixedHeight(14)
            name.setAlignment(Qt.AlignHCenter)
            fm = QFontMetrics(qt_font(FONT, 9))
            name.setText(fm.elidedText(a["文件名"], Qt.ElideMiddle, 72))
            lay.addWidget(name)

            rm = QPushButton("✕", box)
            rm.setGeometry(66, 2, 18, 18)
            rm.setCursor(Qt.PointingHandCursor)
            rm.setStyleSheet(
                "QPushButton { background:#F0F0F0; color:#8C8C8C; border:none;"
                " border-radius:9px; font-size:10px; }"
                "QPushButton:hover { background:#FDEDED; color:#E5484D; }"
            )
            rm.clicked.connect(lambda _=False, i=idx: self.remove_attachment(i))
            self.attach_flow.addWidget(box)

    def remove_attachment(self, idx):
        a = self.temp_items.pop(idx)
        if a.get("编号"):
            store.delete_attachment(a["编号"])
        self.render_attachments()

    # ---- 保存 ----
    def save(self):
        content = self.content_edit.toPlainText().strip()
        if not content:
            QMessageBox.warning(self, "提示", "话术内容不能为空")
            return
        name = self.name_edit.text().strip() or content[:12]
        note = self.note_edit.toPlainText().strip()
        self.payload = (name, content, note)
        self.accept()


# ============================================================
# 备注编辑对话框
# ============================================================
class NoteDialog(RoundDialog):
    def __init__(self, note=None):
        super().__init__(520, 420, "编辑备注" if note else "新增备注")
        self.note = note

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 12, 16, 16)
        bl.setSpacing(10)

        bl.addWidget(label("好友昵称", 11.5, "normal", SUB))
        self.handle = line_edit("微信里显示的昵称", 34)
        self.handle.setText(note["好友标识"] if note else "")
        bl.addWidget(self.handle)

        bl.addWidget(label("备注内容", 11.5, "normal", SUB))
        self.content = text_edit("例如：客户，周三下午空，喜欢川菜", 170, 12.5)
        self.content.setPlainText(note["备注内容"] if note else "")
        bl.addWidget(self.content)

        if note:
            bl.addWidget(label(f"创建 {note['创建时间']} · 修改 {note['修改时间']}", 10.5,
                               "normal", PLACEHOLDER))
        bl.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = flat_btn("取消", 12, h=34, pad=18)
        cancel.clicked.connect(self.reject)
        ok = primary_btn("保存", 12, 34)
        ok.clicked.connect(self.check)
        row.addWidget(cancel)
        row.addWidget(ok)
        bl.addLayout(row)
        self.root.addWidget(body, 1)

    def check(self):
        if not self.handle.text().strip():
            QMessageBox.warning(self, "提示", "好友昵称不能为空")
            return
        self.accept()


# ============================================================
# 回复窗口：分类 + 话术增删改查
# ============================================================
class CatDragGhost(QWidget):
    """拖拽分类时跟在鼠标旁的半透明胶囊浮块（v1.3.6）：
    顶层无框窗，贴着鼠标右下，避让屏幕边缘。"""

    def __init__(self, name):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        fm = QFontMetrics(qt_font(FONT, 11))
        w = fm.horizontalAdvance(name) + 60
        self.setFixedSize(max(96, w), 30)
        self._name = name

    def follow(self, gp):
        x = gp.x() + 14
        y = gp.y() + 16
        scr = QApplication.primaryScreen().availableGeometry()
        x = min(x, scr.right() - self.width())
        y = min(y, scr.bottom() - self.height())
        self.move(x, y)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 15, 15)
        p.fillPath(path, QColor(255, 255, 255, 226))
        p.setPen(QColor(TEXT))
        p.setFont(qt_font(FONT, 11))
        p.drawText(QRectF(26, 0, self.width() - 26, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(qt_font(FONT, 11)).elidedText(
                       self._name, Qt.ElideRight, self.width() - 32))
        p.setPen(QColor(SUB))
        p.setFont(qt_font(ICON_FONT, 10))
        p.drawText(QRectF(6, 0, 18, self.height()), Qt.AlignCenter, "↕")
        p.setPen(QPen(QColor(LINE), 1))
        p.drawPath(path)


class CategoryRow(QWidget):
    def __init__(self, cid, name, color, count, active, on_select, on_edit, on_delete,
                 on_move=None, on_drag=None, on_drop=None,
                 cat_size=14, cat_fg=TEXT, cat_font=FONT, cat_bg=""):
        super().__init__()
        self.cid, self.name, self.count, self.active = cid, name, count, active
        self.color = QColor(color)
        self.cat_size = float(cat_size)
        self.cat_fg = cat_fg
        self.cat_font = cat_font or FONT
        self.cat_bg = cat_bg
        self.on_select, self.on_edit, self.on_delete = on_select, on_edit, on_delete
        self.on_move = on_move        # 上移/下移一位（右键菜单）
        self.on_drag = on_drag        # (cid, name, 鼠标全局y) 拖拽过程上报（v1.3.6）
        self.on_drop = on_drop        # 松手落位上报（v1.3.7：Qt 隐式抓取，松手
                                      # 事件只会送到发起行，容器接不到，必须主动报）
        self.setFixedHeight(52)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = False
        self._hover_btn = None
        self._press_pos = None        # 按下时的全局 y（区分点击还是拖拽）
        self._press_local = None
        self._drag_started = False

    def contextMenuEvent(self, event):
        """右键：上移/下移（v1.3.5，拖拽的保险）"""
        if not self.on_move:
            return
        m = QMenu(self)
        up = m.addAction("上移一位")
        down = m.addAction("下移一位")
        act = m.exec(event.globalPos())
        if act == up:
            self.on_move(self.cid, -1)
        elif act == down:
            self.on_move(self.cid, +1)

    def btn_rects(self):
        w = self.width()
        return QRect(w - 24, 5, 18, 18), QRect(w - 24, 27, 18, 18)

    def _hit_btn(self, pos):
        e, d = self.btn_rects()
        if e.contains(pos):
            return "edit"
        if d.contains(pos):
            return "del"
        return None

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self._hover_btn = None
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._press_local = event.position().toPoint()
            self._drag_started = False

    def mouseMoveEvent(self, event):
        """悬停高亮 + 上报拖拽（v1.3.6：拖过阈值后交给容器层接管，
        自己不再做逐格换位——那样只能一格一格挪）"""
        if (self._press_pos is not None and event.buttons() & Qt.LeftButton
                and self.on_drag):
            g = event.globalPosition().toPoint()
            if not self._drag_started:
                if abs(g.y() - self._press_pos.y()) < 7 \
                        and abs(g.x() - self._press_pos.x()) < 7:
                    return              # 没拖够阈值：先当普通点击
                self._drag_started = True
            self.on_drag(self.cid, self.name, g.y())
            return
        key = self._hit_btn(event.position().toPoint())
        if key != self._hover_btn:
            self._hover_btn = key
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            self._press_pos = None
            self._drag_started = False
            return
        dragged = self._drag_started
        self._press_pos = None
        self._drag_started = False
        if dragged:
            # 松手＝落位（v1.3.7）：按下的行收到 release（Qt 隐式抓取），
            # 主动告诉容器落位；不在容器里等这个事件，它等不到
            if self.on_drop:
                self.on_drop()
            return
        if self._press_local is None:
            return                    # 没在这行按过就松开（拖拽中划过），不当点击
        key = self._hit_btn(event.position().toPoint())
        if key == "edit":
            self.on_edit(self.cid, self.name)
        elif key == "del":
            self.on_delete(self.cid, self.name)
        else:
            self.on_select(self.cid)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        if self.active:
            soft = QColor(self.color)
            soft.setAlpha(26)
            p.fillPath(path, soft)
        elif self._hover:
            p.fillPath(path, QColor("#F7F8FA"))
        elif self.cat_bg:
            p.fillPath(path, QColor(self.cat_bg))

        # 拖拽经过：整行变淡 + 上缘画插入线（v1.3.6）
        if getattr(self, "_drop_here", False):
            p.setPen(QPen(QColor("#111111"), 2.4))
            p.drawLine(QPointF(2, 1.2), QPointF(self.width() - 2, 1.2))
        if getattr(self, "_drag_source", False):
            p.setOpacity(0.45)

        # 颜色标识条
        dot = QColor(self.color)
        p.setPen(Qt.NoPen)
        p.setBrush(dot if self.active else QColor(dot.red(), dot.green(), dot.blue(), 150))
        p.drawRoundedRect(QRectF(7, 15, 3, 22), 1.5, 1.5)

        p.setFont(qt_font(self.cat_font, self.cat_size,
                          QFont.DemiBold if self.active else QFont.Normal))
        p.setPen(QColor(self.color.darker(118) if self.active else self.cat_fg))
        fm = QFontMetrics(qt_font(self.cat_font, self.cat_size))
        avail = self.width() - 16 - (26 if self._hover else 6)
        p.drawText(QRectF(16, 5, max(40, avail), 20), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self.name, Qt.ElideRight, max(40, avail)))
        sub_size = max(9.5, min(11.5, self.cat_size * 0.82))
        p.setFont(qt_font(self.cat_font, sub_size))
        p.setPen(QColor(self.color.darker(118) if self.active else PLACEHOLDER))
        p.drawText(QRectF(16, 28, max(40, avail), 16), Qt.AlignVCenter | Qt.AlignLeft,
                   f"{self.count} 条话术")

        # 悬停时才出现的编辑 / 删除
        if self._hover:
            for rect, icon, hot in ((self.btn_rects()[0], ICON_EDIT, self._hover_btn == "edit"),
                                    (self.btn_rects()[1], ICON_DEL, self._hover_btn == "del")):
                bg = QColor(RED_SOFT if (hot and icon == ICON_DEL) else "#FFFFFF")
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(QRectF(rect), 5, 5)
                p.setPen(QColor(RED if (hot and icon == ICON_DEL) else SUB))
                p.setFont(qt_font(ICON_FONT, 9))
                p.drawText(QRectF(rect), Qt.AlignCenter, icon)


class ScriptRow(QFrame):
    """一条话术（v1.3.8）：外观跟原来一样，整张卡片可以按住拖动排序。
    规则完全照分类那套——拖过 7px 才算拖、鼠标旁跟胶囊标签、落点画黑线、
    松手落位、Esc 取消；卡片本身没有点击动作，右侧编辑/删除照常点。
    搜索筛选时不启用拖拽（显示的是子集，落点序号对不上全量顺序）。"""

    def __init__(self, rec, st, avail, on_edit, on_delete, on_drag, on_drop,
                 drag_on=True, on_move=None):
        super().__init__()
        self.sid = rec["编号"]
        self._name = rec["名称"] or (rec["内容"][:14] if rec["内容"] else "（未命名）")
        self.on_drag = on_drag
        self.on_drop = on_drop
        self.on_move = on_move
        self.drag_on = drag_on
        self._press_pos = None
        self._drag_started = False
        self._drop_here = False      # 插入线画在本行上缘
        self._drop_below = False     # 拖到列表末尾时画在最后一行下缘
        self._drag_source = False    # 本行就是被拖的那条：画成半透明
        self._dim = None

        card_bg = st["script_bg"]
        hover = QColor(card_bg).lighter(97).name() if QColor(card_bg).lightness() < 240 else "#FBFBFB"
        self.setObjectName("srow")
        self.setStyleSheet(
            f"#srow {{ background:{card_bg}; border:1px solid {LINE}; border-radius:10px; }}"
            f"#srow:hover {{ background:{hover}; }}"
        )
        if drag_on:
            self.setCursor(Qt.OpenHandCursor)
        self.setMouseTracking(True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 10, 9)
        lay.setSpacing(8)

        col = QVBoxLayout()
        col.setSpacing(3)
        nl = label(self._name, st["name_size"], "600", st["script_fg"])
        nl.setStyleSheet(label_qss(st["script_font"], st["name_size"], "600", st["script_fg"]))
        col.addWidget(nl)
        fm = QFontMetrics(qt_font(st["script_font"], st["script_size"]))
        body = fm.elidedText((rec["内容"] or "").replace("\n", " "), Qt.ElideRight, avail)
        bl2 = label(body, st["script_size"], "normal", st["script_fg"])
        bl2.setStyleSheet(label_qss(st["script_font"], st["script_size"], "normal", st["script_fg"]))
        col.addWidget(bl2)

        att = store.attachment_count(self.sid)
        if att:
            marks = []
            if att.get("图片"):
                marks.append(f"图片 {att['图片']}")
            if att.get("文件"):
                marks.append(f"文件 {att['文件']}")
            col.addWidget(label(" · ".join(marks), 9.5, "normal", GREEN))
        lay.addLayout(col, 1)

        edit = icon_btn(ICON_EDIT, SUB, 26)
        edit.clicked.connect(lambda _=False: on_edit(rec))
        dele = icon_btn(ICON_DEL, SUB, 26, danger=True)
        dele.clicked.connect(lambda _=False: on_delete(rec))
        lay.addWidget(edit, 0, Qt.AlignVCenter)
        lay.addWidget(dele, 0, Qt.AlignVCenter)

    # ---- 拖拽（v1.3.8，照 CategoryRow 的 1.3.6/1.3.7 做法） ----
    def contextMenuEvent(self, event):
        """右键：上移/下移（跟分类一样留个保险）"""
        if not self.on_move or not self.drag_on:
            return
        m = QMenu(self)
        up = m.addAction("上移一位")
        down = m.addAction("下移一位")
        act = m.exec(event.globalPos())
        if act == up:
            self.on_move(self.sid, -1)
        elif act == down:
            self.on_move(self.sid, +1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.drag_on:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_started = False
            event.accept()
            return
        self._press_pos = None
        event.accept()

    def mouseMoveEvent(self, event):
        if (self._press_pos is not None and event.buttons() & Qt.LeftButton
                and self.on_drag and self.drag_on):
            g = event.globalPosition().toPoint()
            if not self._drag_started:
                if abs(g.y() - self._press_pos.y()) < 7 \
                        and abs(g.x() - self._press_pos.x()) < 7:
                    return          # 没拖够阈值：不算拖拽
                self._drag_started = True
                self.setCursor(Qt.ClosedHandCursor)
            self.on_drag(self.sid, self._name, g.y())
            return
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            self._press_pos = None
            self._drag_started = False
            return
        dragged = self._drag_started
        self._press_pos = None
        self._drag_started = False
        if self.drag_on:
            self.setCursor(Qt.OpenHandCursor)
        if dragged:
            # 松手＝落位：Qt 按下后隐式抓取，只有发起行收得到 release，
            # 必须主动告诉容器（跟分类 1.3.7 同一套原因）
            if self.on_drop:
                self.on_drop()
            return
        event.accept()

    def set_dim(self, on):
        """拖动中的源卡片画成半透明（不重建控件，避免鼠标事件丢）"""
        if on and self._dim is None:
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.45)
            self.setGraphicsEffect(eff)
            self._dim = eff
        elif not on and self._dim is not None:
            self.setGraphicsEffect(None)
            self._dim = None

    def paintEvent(self, event):
        super().paintEvent(event)
        if not (self._drop_here or self._drop_below):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#111111"), 2.4))
        if self._drop_here:
            p.drawLine(QPointF(4, 1.2), QPointF(self.width() - 4, 1.2))
        if self._drop_below:
            y = self.height() - 1.2
            p.drawLine(QPointF(4, y), QPointF(self.width() - 4, y))


class ReplyWindow(RoundedWindow):
    def __init__(self, owner):
        try:
            start_w = int(float(store.config("reply_win_w", "820") or 820))
        except ValueError:
            start_w = 820
        super().__init__(max(700, start_w), 920, flexible=True, min_size=(700, 720))
        self.owner = owner
        self.current = None
        self.keyword = ""
        # 拖拽状态（v1.3.6/1.3.7）：_drag_cid 拖的分类，_drop_at 落点序号，
        # ghost 跟鼠标的胶囊浮块。过滤器装在 qApp 上——行控件才是事件的
        # 真正接收者，装在自己身上什么也看不到（v1.3.7 修复）；行松手时会
        # 主动报 on_drop，过滤器只当兑底（Esc、拖出窗口时的松手）
        self._drag_cid = None
        self._drop_at = None
        self._drag_sid = None        # 拖的是哪条话术（v1.3.8，与分类拖拽互斥）
        self._drop_sat = None        # 话术插入位置
        self._ghost = None
        self._app_filter = False
        self._install_app_filter()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.head_widget = head_bar("回复 · 分类与话术管理",
                                    store.config("head_reply", HEAD_GREEN), self.close)
        root.addWidget(self.head_widget)
        root.addWidget(vline())

        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(12, 12, 12, 12)
        bl.setSpacing(10)
        root.addWidget(body, 1)

        # 左栏：分类
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        lhead = QHBoxLayout()
        self.cat_count = label("分类", 11.5, "700", "#5C5C5C")
        lhead.addWidget(self.cat_count)
        lhead.addStretch(1)
        addc = icon_btn(ICON_ADD, GREEN, 24)
        addc.clicked.connect(self.add_category)
        lhead.addWidget(addc)
        ll.addLayout(lhead)

        host = QWidget()
        host.setStyleSheet("background:transparent;")
        self.cat_lay = QVBoxLayout(host)
        self.cat_lay.setContentsMargins(0, 0, 0, 0)
        self.cat_lay.setSpacing(4)
        ll.addWidget(scroll_area(host), 1)
        left.setFixedWidth(120)
        bl.addWidget(left)

        bl.addWidget(vline_inline())

        # 右栏：话术
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        top = QHBoxLayout()
        self.title_label = label("话术", 11.5, "700", "#5C5C5C")
        top.addWidget(self.title_label)
        top.addStretch(1)
        self.search = line_edit("搜索话术", 30, 11)
        self.search.setFixedWidth(160)
        self.search.textChanged.connect(self.on_search)
        top.addWidget(self.search)
        add = primary_btn("＋ 新增话术", 11.5, 30)
        add.clicked.connect(self.add_script)
        top.addWidget(add)
        rl.addLayout(top)

        s_host = QWidget()
        s_host.setStyleSheet("background:transparent;")
        self.script_lay = QVBoxLayout(s_host)
        self.script_lay.setContentsMargins(0, 0, 4, 0)
        self.script_lay.setSpacing(6)
        self.script_scroll = scroll_area(s_host, 30)
        rl.addWidget(self.script_scroll, 1)

        self.foot = label("", 10.5, "normal", PLACEHOLDER)
        rl.addWidget(self.foot)
        bl.addWidget(right, 1)

        self.set_window_bg(store.config("bg_reply", BG))
        self.load_categories()

    # ---- 分类 ----
    def refresh_style(self):
        self.style = reply_style()

    def apply_style_settings(self):
        self.set_window_bg(store.config("bg_reply", BG))
        self.set_head_color(store.config("head_reply", HEAD_GREEN))
        self.load_categories()

    def load_categories(self):
        self.refresh_style()
        while self.cat_lay.count():
            item = self.cat_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        cats = store.categories()
        self.cat_count.setText(f"分类 · {len(cats)}")
        if not cats:
            self.cat_lay.addWidget(label("还没有分类，点右上 ＋ 新建", 11, "normal", PLACEHOLDER))
            self.cat_lay.addStretch(1)
            self.current = None
            self.render_scripts()
            return

        if self.current not in [c[0] for c in cats]:
            self.current = cats[0][0]

        for cid, name, color in cats:
            row = CategoryRow(cid, name, cat_color(color), store.scripts_count(cid),
                              cid == self.current,
                              self.select_category, self.edit_category, self.del_category,
                              on_move=self.move_category, on_drag=self.on_cat_drag,
                              on_drop=self.finish_cat_drag,
                              cat_size=self.style["cat_size"], cat_fg=self.style["cat_fg"],
                              cat_font=self.style["cat_font"], cat_bg=self.style["cat_bg"])
            self.cat_lay.addWidget(row)
        self.cat_lay.addStretch(1)
        self.render_scripts()

    # ---- 分类拖拽（v1.3.6 / 1.3.7） ----
    def _install_app_filter(self):
        if self._app_filter:
            return
        try:
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self)
                self._app_filter = True
        except Exception:
            pass
    def _rows(self):
        """分类栏里当前所有行控件（跳过占位 stretch）"""
        out = []
        for i in range(self.cat_lay.count()):
            w = self.cat_lay.itemAt(i).widget()
            if w is not None and isinstance(w, CategoryRow):
                out.append(w)
        return out

    def _drop_index_at(self, gpos, rows=None):
        """鼠标全局 y 对应的插入位置（0..n）：落在行的上半＝插它前面，
        下半＝插它后面；拖到列表外（上/下）就钳到头/尾。
        rows 不传时按分类栏算，传了就按传入的行（话术列表用）。"""
        rows = self._rows() if rows is None else rows
        if not rows:
            return 0
        for i, r in enumerate(rows):
            rc = QRect(r.mapToGlobal(QPoint(0, 0)), r.size())
            if rc.top() <= gpos.y() < rc.bottom():
                return i if gpos.y() < rc.center().y() else i + 1
        first = rows[0].mapToGlobal(QPoint(0, 0))
        if gpos.y() < first.y():
            return 0
        return len(rows)

    def _paint_drop(self, idx):
        """重画插入线/源行半透明：_drop_at 变了才重画，避免闪深"""
        if idx == self._drop_at:
            return
        self._drop_at = idx
        rows = self._rows()
        for i, r in enumerate(rows):
            r._drop_here = (i == idx)                 # 线画在目标行上缘
            r._drag_source = (r.cid == self._drag_cid)
            r.update()

    def on_cat_drag(self, cid, name, gy):
        """拖拽过程回调（来自 CategoryRow）"""
        if self._drag_cid != cid:
            self._drag_cid = cid
            if self._ghost is None:
                self._ghost = CatDragGhost(name)
                self._ghost.show()
        gp = QCursor.pos()
        self._ghost.follow(gp)
        self._paint_drop(self._drop_index_at(gp))

    def finish_cat_drag(self):
        """发起行松手时上报（v1.3.7）：立即落位，不等下一个点击"""
        self._commit_drop()

    # ---- 话术拖拽（v1.3.8） ----
    def _script_rows(self):
        """右侧话术列表里当前所有行控件（跳过占位 stretch）"""
        out = []
        for i in range(self.script_lay.count()):
            w = self.script_lay.itemAt(i).widget()
            if w is not None and isinstance(w, ScriptRow):
                out.append(w)
        return out

    def _paint_script_drop(self, idx):
        """重画话术插入线/源卡片半透明：idx 变了才重画"""
        if idx == self._drop_sat:
            return
        self._drop_sat = idx
        rows = self._script_rows()
        for i, r in enumerate(rows):
            r._drop_here = (i == idx)
            r._drop_below = (idx >= len(rows) and i == len(rows) - 1)
            r._drag_source = (r.sid == self._drag_sid)
            r.set_dim(r._drag_source)
            r.update()

    def on_script_drag(self, sid, name, gy):
        """话术拖拽过程回调（来自 ScriptRow）"""
        if self._drag_sid != sid:
            self._drag_sid = sid
            if self._ghost is None:
                self._ghost = CatDragGhost(name)
                self._ghost.show()
        gp = QCursor.pos()
        self._ghost.follow(gp)
        self._paint_script_drop(self._drop_index_at(gp, self._script_rows()))

    def finish_script_drag(self):
        """发起卡片松手时上报：立即落位"""
        self._commit_drop()

    def eventFilter(self, obj, ev):
        """拖拽期间兑底（v1.3.7/v1.3.8）：Esc 取消；拖出窗口后松手也能落位；
        拖拽中吃掉鼠标事件，避免误选中/误弹菜单。落位主路径是行的 on_drop。"""
        if self._drag_cid is None and self._drag_sid is None:
            return False
        t = ev.type()
        if t == QEvent.MouseButtonRelease:
            if ev.button() == Qt.LeftButton:
                self._commit_drop()
            return True
        if t == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
            self._cancel_drag()
            return True
        if t == QEvent.MouseButtonPress or t == QEvent.ContextMenu:
            return True               # 拖拽中：压掉新按下/右键菜单
        if t in (QEvent.MouseMove, QEvent.HoverMove):
            gp = ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else QCursor.pos()
            if self._ghost is not None:
                self._ghost.follow(gp)
            if self._drag_sid is not None:
                self._paint_script_drop(self._drop_index_at(gp, self._script_rows()))
            elif self._drag_cid is not None:
                self._paint_drop(self._drop_index_at(gp))
            return True
        return False

    def _end_drag_visual(self):
        if self._ghost is not None:
            self._ghost.close()
            self._ghost.deleteLater()
            self._ghost = None
        for r in self._rows():
            r._drop_here = False
            r._drag_source = False
            r.update()
        for r in self._script_rows():
            r._drop_here = False
            r._drop_below = False
            r._drag_source = False
            r.set_dim(False)
            r.update()

    def _cancel_drag(self):
        """Esc：不落位，只恢复视觉"""
        self._drag_cid = None
        self._drop_at = None
        self._drag_sid = None
        self._drop_sat = None
        self._end_drag_visual()

    def _commit_drop(self):
        """松手：按当前拖的是分类还是话术分别落位。行的 on_drop 与过滤器
        兑底都进这里，双重保险；二次调用因状态已置 None 自然跳过。"""
        if self._drag_sid is not None:
            return self._commit_script_drop()
        cid = self._drag_cid
        at = self._drop_at
        self._drag_cid = None
        self._drop_at = None
        self._end_drag_visual()
        if cid is None or at is None:
            return
        ids = [r.cid for r in self._rows()]
        if cid not in ids:
            return
        ids.remove(cid)
        at = max(0, min(at, len(ids)))
        store.reorder_category(cid, at)
        self.load_categories()
        self.owner.reload_all()
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.reload()
            except Exception:
                pass

    def _commit_script_drop(self):
        """话术松手：把对话术挪到 _drop_sat（按本分类内序号重算，越过自己），
        写库后重建列表并同步主界面话术列表与快捷条（与分类落位同一套刷新）。"""
        sid = self._drag_sid
        at = self._drop_sat
        self._drag_sid = None
        self._drop_sat = None
        self._end_drag_visual()
        if sid is None or at is None:
            return
        ids = [r.sid for r in self._script_rows()]
        if sid not in ids:
            return
        ids.remove(sid)
        at = max(0, min(at, len(ids)))
        store.reorder_script(sid, at)
        self.render_scripts()
        self.owner.reload_all()
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.reload()
            except Exception:
                pass

    def move_category(self, cid, delta):
        """上移/下移一位（v1.3.5）：拖拽和右键菜单都走这里，
        排序写库后三处同步刷新：本窗口、主窗分类卡、快捷条"""
        cats = store.categories()
        ids = [c[0] for c in cats]
        if cid not in ids or not delta:
            return
        i = ids.index(cid)
        j = max(0, min(i + delta, len(ids) - 1))
        if j == i:
            return
        store.reorder_category(cid, j)
        self.load_categories()
        self.owner.reload_all()
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.reload()
            except Exception:
                pass

    def select_category(self, cid):
        self.current = cid
        self.keyword = ""
        self.search.setText("")
        self.load_categories()

    def add_category(self):
        dlg = CategoryDialog("新建分类")
        if dlg.exec() == QDialog.Accepted and dlg.value:
            cid = store.add_category(dlg.value, dlg.color)
            self.current = cid
            self.load_categories()
            self.owner.reload_all()

    def edit_category(self, cid, name):
        dlg = CategoryDialog("编辑分类", name, store.color_of(cid))
        if dlg.exec() == QDialog.Accepted and dlg.value:
            store.rename_category(cid, dlg.value, dlg.color)
            self.load_categories()
            self.owner.reload_all()

    def del_category(self, cid, name):
        n = store.scripts_count(cid)
        dlg = ConfirmDialog("删除分类",
                            f"确定删除分类「{name}」吗？\n该分类下的 {n} 条话术和附件会一起删除，不能恢复。")
        if dlg.exec() == QDialog.Accepted:
            store.delete_category(cid)
            if self.current == cid:
                self.current = None
            self.load_categories()
            self.owner.reload_all()

    # ---- 话术 ----
    def on_search(self, text):
        self.keyword = text.strip()
        self.render_scripts()

    def render_scripts(self):
        self.refresh_style()
        while self.script_lay.count():
            item = self.script_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.current:
            self.title_label.setText("话术")
            self.foot.setText("")
            self.script_lay.addWidget(label("先在左边新建一个分类", 11.5, "normal", PLACEHOLDER))
            self.script_lay.addStretch(1)
            return

        cat_name = {c[0]: c[1] for c in store.categories()}.get(self.current, "")
        rows = store.scripts(self.current)
        if self.keyword:
            rows = [r for r in rows if self.keyword in r["内容"] or self.keyword in r["名称"]]
        self.title_label.setText(f"{cat_name} · {len(rows)} 条")
        self.foot.setText(f"共 {len(rows)} 条话术" + ("（已筛选）" if self.keyword else ""))

        if not rows:
            self.script_lay.addWidget(
                label("这个分类还没有话术，点右上「＋ 新增话术」", 11.5, "normal", PLACEHOLDER))
            self.script_lay.addStretch(1)
            return

        for r in rows:
            self.script_lay.addWidget(self.make_row(r))
        self.script_lay.addStretch(1)

    def make_row(self, r):
        """一条话术卡（v1.3.8）：整卡可拖动排序，规则同分类；
        搜索筛选时不启用拖拽（显示的是子集，落点序号对不上全量）"""
        st = self.style
        avail = max(240, self.script_scroll.viewport().width() - 150)
        return ScriptRow(r, st, avail, self.edit_script, self.del_script,
                         self.on_script_drag, self.finish_script_drag,
                         drag_on=not self.keyword, on_move=self.move_script)

    def move_script(self, sid, delta):
        """话术上移/下移一位（v1.3.8）：右键菜单走后门，拖拽的保险。
        排序写库后重建本窗列表，并同步主界面与快捷条"""
        ids = [r["编号"] for r in store.scripts(self.current)]
        if sid not in ids or not delta:
            return
        i = ids.index(sid)
        j = max(0, min(i + delta, len(ids) - 1))
        if j == i:
            return
        store.reorder_script(sid, j)
        self.render_scripts()
        self.owner.reload_all()
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.reload()
            except Exception:
                pass

    def add_script(self):
        if not self.current:
            QMessageBox.information(self, "提示", "请先新建一个分类")
            return
        cat_name = {c[0]: c[1] for c in store.categories()}.get(self.current, "")
        dlg = ScriptDialog(cat_name)
        if dlg.exec() == QDialog.Accepted:
            sid = store.add_script(self.current, dlg.payload[0], dlg.payload[1], dlg.payload[2])
            for a in dlg.temp_items:
                if a.get("临时"):
                    store.add_attachment(sid, a["路径"])
            self.load_categories()
            self.owner.reload_all()

    def edit_script(self, r):
        cat_name = {c[0]: c[1] for c in store.categories()}.get(self.current, "")
        dlg = ScriptDialog(cat_name, r)
        if dlg.exec() == QDialog.Accepted:
            store.update_script(r["编号"], dlg.payload[0], dlg.payload[1], dlg.payload[2])
            for a in dlg.temp_items:
                if a.get("临时"):
                    store.add_attachment(r["编号"], a["路径"])
            self.load_categories()
            self.owner.reload_all()

    def del_script(self, r):
        dlg = ConfirmDialog("删除话术", f"确定删除「{r['名称'] or r['内容'][:14]}」吗？附件会一起删除。")
        if dlg.exec() == QDialog.Accepted:
            store.delete_script(r["编号"])
            self.load_categories()
            self.owner.reload_all()


def vline_inline():
    w = QWidget()
    w.setFixedWidth(1)
    w.setStyleSheet(f"background:{LINE};")
    return w


class TipCell(QWidget):
    """带悬停全文提示的单元格容器：提示走窗口内浮层，不用系统 tooltip"""

    def __init__(self, tip=""):
        super().__init__()
        self.tip_source = tip

    def enterEvent(self, event):
        super().enterEvent(event)
        if self.tip_source:
            layer = tip_layer_of(self.window())
            layer.show_tip(tip_text(self.tip_source), self.mapToGlobal(QPoint(140, 10)))

    def leaveEvent(self, event):
        super().leaveEvent(event)
        layer = getattr(self.window(), "tip_layer", None)
        if layer is not None:
            layer.hide_tip()


# ============================================================
# 备注窗口：好友备注管理
# ============================================================
class NoteManagerWindow(RoundedWindow):
    def __init__(self, owner):
        try:
            start_w = int(float(store.config("note_win_w", "1120") or 1120))
        except ValueError:
            start_w = 1120
        super().__init__(max(840, start_w), 880, resizable=True, min_size=(840, 620))
        self.owner = owner
        self.keyword = ""
        self._resize_timer = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.head_widget = head_bar("备注 · 好友备注管理",
                                    store.config("head_note", HEAD_AMBER), self.close)
        root.addWidget(self.head_widget)
        root.addWidget(vline())

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(12, 12, 12, 12)
        bl.setSpacing(10)
        root.addWidget(body, 1)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = line_edit("搜索昵称或备注内容", 32, 11.5)
        self.search.textChanged.connect(self.on_search)
        top.addWidget(self.search, 1)
        add = primary_btn("＋ 新增备注", 11.5, 32)
        add.clicked.connect(self.add_note)
        top.addWidget(add)
        bl.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["好友昵称", "备注内容", "修改时间", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 176)
        self.table.setColumnWidth(2, 166)
        self.table.setColumnWidth(3, 50)
        self.table.verticalHeader().setDefaultSectionSize(56)
        self.apply_table_style()
        self.table.doubleClicked.connect(self.on_double_click)
        bl.addWidget(self.table, 1)

        self.foot = label("", 10.5, "normal", PLACEHOLDER)
        bl.addWidget(self.foot)

        self.rows = []
        self.apply_style_settings()

    # ---- 样式：字号 / 字体 / 配色 / 底色 ----
    @staticmethod
    def note_style():
        def num(key, dft):
            try:
                return float(store.config(key, str(dft)) or dft)
            except ValueError:
                return float(dft)
        return dict(
            size=num("note_list_size", 12.5),
            font=store.config("note_list_font", FONT) or FONT,
            fg=store.config("note_list_fg", TEXT) or TEXT,
            bg=store.config("note_list_bg", CARD) or CARD,
            head_size=num("note_head_size", 11),
            head_fg=store.config("note_head_fg", SUB) or SUB,
            head_bg=store.config("note_head_bg", CARD) or CARD,
        )

    def apply_table_style(self):
        st = self.note_style()
        row_h = max(48, int(st["size"] * 3.6))
        self.table.verticalHeader().setDefaultSectionSize(row_h)
        fam = st["font"].replace("'", "")
        self.table.setStyleSheet(
            f"QTableWidget {{ background:{st['bg']}; border:1px solid {LINE}; border-radius:10px;"
            f" outline:none; font-family:'{fam}'; font-size:{st['size']}px; color:{st['fg']}; }}"
            f"QTableWidget::item {{ padding:6px 10px; border-bottom:1px solid #F2F3F5; }}"
            f"QTableWidget::item:selected {{ background:{GREEN_SOFT}; color:{st['fg']}; }}"
            f"QTableWidget::item:focus {{ border:none; }}"
            f"QHeaderView::section {{ background:{st['head_bg']}; color:{st['head_fg']}; border:none;"
            f" border-bottom:1px solid {LINE}; padding:8px 10px;"
            f" font-family:'{fam}'; font-size:{st['head_size']}px; }}"
            + SCROLLBAR_QSS
        )

    def apply_style_settings(self):
        self.set_window_bg(store.config("bg_note", BG))
        self.set_head_color(store.config("head_note", HEAD_AMBER))
        self.apply_table_style()
        self.load_notes()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._resize_timer is None:
            self._resize_timer = QTimer(self)
            self._resize_timer.setSingleShot(True)
            self._resize_timer.timeout.connect(self.load_notes)
        self._resize_timer.start(260)

    def on_search(self, text):
        self.keyword = text.strip()
        self.load_notes()

    @staticmethod
    def _cell(text, size, color, bold=False, tooltip=None, badge=None, bg=None, fam=FONT):
        w = TipCell(tooltip or "")
        w.setStyleSheet(f"background:{bg or 'transparent'};")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(6)
        lb = QLabel(text)
        lb.setFont(qt_font(fam or FONT, size, QFont.DemiBold if bold else QFont.Normal))
        lb.setStyleSheet(f"color:{color}; background:transparent; border:none;")
        lb.setWordWrap(False)
        lay.addWidget(lb, 0, Qt.AlignVCenter)
        if badge:
            tag = QLabel(badge)
            tag.setFont(qt_font(FONT, 9.5, QFont.DemiBold))
            tag.setStyleSheet(
                "color:#B07A1E; background:#FFF3D9; border-radius:6px; padding:1px 5px;")
            lay.addWidget(tag, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        return w

    def load_notes(self):
        st = self.note_style()
        self.rows = store.notes(self.keyword)
        self.table.setRowCount(len(self.rows))
        for i, n in enumerate(self.rows):
            pinned = (n["备注类型"] == store.TYPE_PUBLIC or (n["好友标识"] or "") == store.PUBLIC_HANDLE)
            bg = "#FFFCF3" if pinned else None
            handle = n["好友标识"] or ("（公共备注）" if pinned else "（未命名）")
            self.table.setCellWidget(i, 0, self._cell(
                handle, st["size"], st["fg"], True,
                badge="置顶" if pinned else None, fam=st["font"]))
            body = n["备注内容"].replace("\n", "  ")
            fm = QFontMetrics(qt_font(st["font"], st["size"] - 0.5))
            avail = max(120, self.table.columnWidth(1) - 26)
            self.table.setCellWidget(
                i, 1, self._cell(fm.elidedText(body, Qt.ElideRight, avail), st["size"] - 0.5,
                                 st["fg"], tooltip=n["备注内容"], fam=st["font"]))
            self.table.setCellWidget(i, 2, self._cell(
                n["修改时间"] or "", max(9.5, st["size"] - 2), PLACEHOLDER, fam=st["font"]))

            delb = QPushButton(ICON_DEL)
            delb.setFixedSize(26, 26)
            delb.setCursor(Qt.PointingHandCursor)
            delb.setStyleSheet(
                f"QPushButton {{ font-family:'{ICON_FONT}'; font-size:11px; color:{SUB};"
                f" border:none; border-radius:13px; background:transparent; }}"
                f"QPushButton:hover {{ background:{RED_SOFT}; color:{RED}; }}"
            )
            delb.clicked.connect(lambda _=False, x=n: self.del_note(x))
            holder = QWidget()
            holder.setStyleSheet("background:transparent;")
            hh = QHBoxLayout(holder)
            hh.setContentsMargins(0, 0, 6, 0)
            hh.addWidget(delb, 0, Qt.AlignCenter)
            self.table.setCellWidget(i, 3, holder)

        self.foot.setText(f"共 {len(self.rows)} 条备注" + ("（已筛选）" if self.keyword else "") +
                          "　·　公共备注固定置顶　·　双击任意一行即可编辑")
        if not self.rows:
            self.foot.setText("还没有备注，点右上「＋ 新增备注」")
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)

    def on_double_click(self, index):
        row = index.row()
        if 0 <= row < len(self.rows):
            self.edit_note(self.rows[row])

    def add_note(self):
        dlg = NoteDialog()
        if dlg.exec() == QDialog.Accepted:
            handle = dlg.handle.text().strip()
            content = dlg.content.toPlainText().strip()
            if store.get_note(handle, store.TYPE_FRIEND):
                store.save_note(handle, content, store.TYPE_FRIEND)
            else:
                store.add_note(handle, content, store.TYPE_FRIEND)
            self.load_notes()
            self.owner.reload_all()

    def edit_note(self, n):
        dlg = NoteDialog(n)
        if dlg.exec() == QDialog.Accepted:
            store.update_note(n["编号"], dlg.handle.text().strip(),
                              dlg.content.toPlainText().strip())
            self.load_notes()
            self.owner.reload_all()

    def del_note(self, n):
        handle = n["好友标识"] or "（公共备注）"
        dlg = ConfirmDialog("删除备注", f"确定删除「{handle}」的备注吗？此操作不能恢复。")
        if dlg.exec() == QDialog.Accepted:
            store.delete_note(n["编号"])
            self.load_notes()
            self.owner.reload_all()


SCROLLBAR_QSS = (
    "QScrollBar:vertical { background:transparent; width:8px; margin:2px; }"
    "QScrollBar::handle:vertical { background:#D8D8D8; border-radius:3px; min-height:26px; }"
    "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }"
    "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }"
)


# ============================================================
# 设置窗口
# ============================================================
NAV_PALETTE = [
    "#F5F6F8", "#EAF9F1", "#EAF2FB", "#FDF3E7", "#F1EDE6",
    "#E7F2F0", "#EFF3E4", "#EDEFF2", "#FDEFF0", "#EFEDFA",
    "#E9F6FB", "#F8F1E6", "#F2F5EC", "#EDF1F8", "#FBF0F6", "#EDF3F1",
]


class SetNavItem(QWidget):
    """设置窗左侧导航项"""

    def __init__(self, text, active, on_click):
        super().__init__()
        self.text, self.active, self.on_click = text, active, on_click
        self.setFixedHeight(44)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.on_click()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        if self.active:
            p.fillPath(path, QColor(GREEN_SOFT))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(GREEN))
            p.drawRoundedRect(QRectF(6, 13, 3, 18), 1.5, 1.5)
        elif self._hover:
            p.fillPath(path, QColor("#F7F8FA"))
        p.setFont(qt_font(FONT, 12.5, QFont.DemiBold if self.active else QFont.Normal))
        p.setPen(QColor(GREEN if self.active else TEXT))
        p.drawText(QRectF(16, 0, self.width() - 24, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self.text)


class SettingWindow(RoundedWindow):
    PAGES = ("常规参数", "主界面", "快捷回复", "回复窗口", "备注窗口", "设置窗口",
             "附件目录", "危险操作", "关于")

    # 「附件目录」页要列的东西：(名字, 放哪, 能不能删, 说明)
    APP_ITEMS = [
        ("WeDingChatHelper.exe", "软件根目录", "必需",
         "双击这个启动。以后换新版本，覆盖这个文件就行，数据不会动。"),
        ("微钉助手.db", "软件根目录", "必需",
         "所有数据都在这一个文件里：分类、话术、备注、附件记录、全部设置。备份就复制它。"),
        ("本机设置.json", "软件根目录", "自动维护",
         "本实例的对接参数、发送方式。删了回默认值，数据不丢。"),
        ("微钉助手.ico", "软件根目录", "必需",
         "软件图标，桌面快捷方式和任务栏上显示的那一个。"),
        ("使用说明.txt", "软件根目录", "可选",
         "给看的人一份说明，删掉不影响软件运行。"),
        ("附件\\", "软件根目录", "必需",
         "话术里挂的图片和文件原样存在这个目录，删掉它话术里的附件就打不开了。"),
        ("微钉助手.lock", "软件根目录", "自动维护",
         "运行时的锁文件，防止同时开两个。软件关了它会自己消失，删掉也没事。"),
        ("助手日志.txt", "软件根目录", "自动维护",
         "排查问题用的运行记录（启动/退出、心跳、发送失败原因）。默认会生成；"
         "设置 → 常规参数 里关掉「记录助手日志」就不再生成新内容，"
         "也可以在那里一键清空。遇到问题把这个文件发给作者，最快定位。"),
    ]

    def __init__(self, owner):
        super().__init__(860, 760)
        self.owner = owner
        self.page = 0
        self.stat_labels = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.head_widget = head_bar("设置", store.config("head_set", HEAD_BLUE), self.close)
        root.addWidget(self.head_widget)
        root.addWidget(vline())

        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(12, 12, 12, 12)
        bl.setSpacing(12)
        root.addWidget(body, 1)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 2, 4, 2)
        ll.setSpacing(4)
        self.nav_items = []
        for i, name in enumerate(self.PAGES):
            item = SetNavItem(name, i == self.page, lambda k=i: self.goto(k))
            self.nav_items.append(item)
            ll.addWidget(item)
        ll.addStretch(1)
        left.setFixedWidth(176)
        bl.addWidget(left)
        bl.addWidget(vline_inline())

        right_host = QWidget()
        self.right_lay = QVBoxLayout(right_host)
        self.right_lay.setContentsMargins(6, 2, 2, 2)
        self.right_lay.setSpacing(10)
        bl.addWidget(scroll_area(right_host, 30), 1)

        self.build_page()
        self.apply_style_settings()

    # ---------- 页面切换 ----------
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and isinstance(obj, QSlider):
            return True
        return super().eventFilter(obj, ev)

    def goto(self, idx):
        self.page = idx
        for i, it in enumerate(self.nav_items):
            it.active = (i == idx)
            it.update()
        self.build_page()

    def build_page(self):
        while self.right_lay.count():
            item = self.right_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        # 整页控件即将重建：清掉旧页登记的标签和分段按钮引用，防死引用积累
        self._target_lbls = []
        self.dock_seg = None
        if self.page == 0:
            self.page_params()
        elif self.page == 1:
            self.page_main()
        elif self.page == 2:
            self.page_quick()
        elif self.page == 3:
            self.page_reply()
        elif self.page == 4:
            self.page_note()
        elif self.page == 5:
            self.page_set()
        elif self.page == 6:
            self.page_attach()
        elif self.page == 7:
            self.page_danger()
        else:
            self.page_about()
        self.right_lay.addStretch(1)
        self.right_lay.activate()
        self.apply_text_style()

    # ---------- 常规参数 ----------
    def page_params(self):
        lay = self.right_lay
        lay.addWidget(label("常规参数", 11, "normal", SUB))
        _tgt = target_def()["label"]
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(18)
        b = self.switch_block(
            "%s在前台时显示在它上面" % _tgt,
            "只把本窗口排在%s前面，不做系统级置顶，别的程序照常能用" % _tgt,
            "wx_top", self.on_top_toggle)
        self._reg_target_lay(b)
        il.addLayout(b)
        il.addLayout(self.switch_block(
            "双击话术直接发送",
            "双击列表里的回复内容即发送给当前好友；只想标记、不想真发就关掉",
            "wx_send_on", self.on_send_toggle))
        mrow = QHBoxLayout()
        mrow.setSpacing(10)
        mrow.addWidget(label("发送方式", 12.5, "500", TEXT), 1)
        cur_m = store.config("wx_send_method", "auto") or "auto"
        mseg = SegButton(["自动", "按钮", "回车", "Ctrl+回车"],
                         {"auto": 0, "btn": 1, "enter": 2, "ctrl": 3}.get(cur_m, 0),
                         self.on_send_method, seg_w=74, height=32)
        mrow.addWidget(mseg, 0, Qt.AlignVCenter)
        il.addLayout(mrow)
        mhint = label("自动＝先点%s「发送」按钮，没发出去再依次试回车、Ctrl+回车；"
                      "也可以指定只用某一种，%s里把发送键改成回车或是 Ctrl+回车就选对应的那个"
                      % (_tgt, _tgt),
                      10.5, "normal", PLACEHOLDER)
        self._reg_target(mhint)
        mhint.setWordWrap(True)
        il.addWidget(mhint)
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        # 运行日志（1.3.9.6）：默认开，关掉后不再生成 助手日志.txt
        inner_log = QWidget()
        gll = QVBoxLayout(inner_log)
        gll.setContentsMargins(0, 0, 0, 0)
        gll.setSpacing(10)
        gll.addLayout(self.switch_block(
            "记录助手日志",
            "排查闪退、发送失败时用，平时可以关掉",
            "log_on", self.on_log_toggle))
        note = label("日志写在软件根目录的 助手日志.txt："
                     "启动/退出、每分钟心跳、发送失败原因。"
                     "遇到问题把它发给作者，最快定位；关掉后不再生成新的日志文件。",
                     10.5, "normal", PLACEHOLDER)
        note.setWordWrap(True)
        gll.addWidget(note)
        lrow = QHBoxLayout()
        lrow.setSpacing(10)
        self.log_path_lbl = label("", 10.5, "normal", PLACEHOLDER)
        self.log_path_lbl.setWordWrap(True)
        lrow.addWidget(self.log_path_lbl, 1)
        clear_log = flat_btn("清空现有日志", 10.5, SUB, h=28, pad=14)
        clear_log.clicked.connect(self.clear_log_file)
        lrow.addWidget(clear_log, 0, Qt.AlignVCenter)
        gll.addLayout(lrow)
        self.refresh_log_path()
        lay.addWidget(white_card(inner_log, margins=(18, 16, 18, 16)))

        # 数据统计（原来单独一页，现在并到这儿）
        inner_s = QWidget()
        sl = QGridLayout(inner_s)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setHorizontalSpacing(20)
        sl.setVerticalSpacing(12)
        self.stat_labels = {}
        st = store.stats()
        for i, (k, v) in enumerate((("分类", st["分类"]), ("话术", st["话术"]),
                                    ("备注", st["备注"]), ("附件", st["附件"]))):
            box = QWidget()
            vl = QVBoxLayout(box)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(3)
            val = label(str(v), 22, "600", TEXT)
            vl.addWidget(val)
            vl.addWidget(label(k, 11, "normal", SUB))
            self.stat_labels[k] = val
            sl.addWidget(box, 0, i)
        sl.setColumnStretch(4, 1)
        lay.addWidget(white_card(inner_s, margins=(18, 16, 18, 16)))

    # ---------- 界面设置 ----------
    def color_row(self, colors, current, on_pick, size=26):
        cur = (current or "").upper()
        upper = [c.upper() for c in colors]
        if cur and cur not in upper:
            colors = [current] + list(colors)
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        flow = FlowLayout(host, spacing=5)
        sws = {}
        for c in colors:
            sw = Swatch(c, c.upper() == cur, on_pick, size=size)
            sws[c.upper()] = sw
            flow.addWidget(sw)
        return host, sws

    def set_color(self, key, color, swatches):
        store.set_config(key, color)
        for c, sw in swatches.items():
            sw.checked = (c == color.upper())
            sw.update()
        self.owner.apply_ui_settings()

    def pick_custom(self, key, title):
        cur = QColor(store.config(key, "#FFFFFF") or "#FFFFFF")
        c = QColorDialog.getColor(cur, self, title)
        if c.isValid():
            store.set_config(key, c.name())
            self.build_page()
            self.owner.apply_ui_settings()

    def card_head(self, title, hint):
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label(title, 13, "500", TEXT))
        col.addWidget(label(hint, 11, "normal", SUB))
        return col

    # ---------- 跟随对接目标换词的文案 ----------
    @staticmethod
    def _layout_labels(lay):
        """递归收集一个布局里的所有 QLabel（含子布局）"""
        out = []
        if lay is None:
            return out
        try:
            for i in range(lay.count()):
                it = lay.itemAt(i)
                w = it.widget() if it is not None else None
                if w is not None:
                    if isinstance(w, QLabel):
                        out.append(w)
                else:
                    sub = it.layout() if it is not None else None
                    if sub is not None:
                        out.extend(SettingWindow._layout_labels(sub))
        except RuntimeError:
            pass                         # 控件已被销毁
        return out

    def _reg_target(self, lbl):
        """登记单个标签：把当前目标名记成占位符，切换时统一重写"""
        if lbl is None:
            return
        if not hasattr(self, "_target_lbls"):
            self._target_lbls = []
        try:
            t = lbl.text()
        except RuntimeError:
            return
        tgt = target_def()["label"]
        if tgt and tgt in t:
            self._target_lbls.append((lbl, t.replace(tgt, "\x01")))

    def _reg_target_lay(self, lay):
        """登记一个设置块（标题+提示）里的所有带目标名的标签"""
        for w in self._layout_labels(lay):
            self._reg_target(w)

    def _apply_target_texts(self):
        """对接目标切换后，把登记过的文案换成新目标名（含吸附位置分段按钮）"""
        t = target_def()["label"]
        for lbl, tpl in getattr(self, "_target_lbls", []):
            try:
                lbl.setText(tpl.replace("\x01", t))
            except RuntimeError:
                continue
        seg = getattr(self, "dock_seg", None)
        if seg is not None:
            try:
                seg.set_items(["%s左侧" % t, "%s右侧" % t])
            except RuntimeError:
                pass

    # ---------- 通用设置块 ----------
    def slider_block(self, title, hint, key, default, lo, hi, half=True, step=1,
                     fmt="{:,.1f} px", after=None):
        col = QVBoxLayout()
        col.setSpacing(6)
        head = QHBoxLayout()
        head.addLayout(self.card_head(title, hint), 1)
        try:      # 以库里真实值为准，没存过才用默认值
            raw = store.config(key, "")
            cur = float(raw) if raw not in ("", None) else float(default)
        except ValueError:
            cur = float(default)
        val = label(fmt.format(cur), 11.5, "600", GREEN)
        head.addWidget(val, 0, Qt.AlignTop)
        col.addLayout(head)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setPageStep(step * 4)
        s.setValue(int(round(cur * 2)) if half else int(round(cur)))
        s.setCursor(Qt.PointingHandCursor)
        s.setStyleSheet(SLIDER_QSS)
        s.installEventFilter(self)      # 页面滚动时不改滑块值

        # 拖动中只改数字；停顿 350ms 自动落库（松手事件被滚动区/拖拽手势
        # 吞掉时也能生效——1.3.9.8 快捷条字号拉不动就是这么漏的）
        commit_timer = QTimer(s)
        commit_timer.setSingleShot(True)
        commit_timer.setInterval(350)

        def on_change(v):
            val.setText(fmt.format((v / 2.0) if half else float(v)))
            if s.isSliderDown():
                commit_timer.start()

        def on_commit():
            commit_timer.stop()
            real = (s.value() / 2.0) if half else float(s.value())
            txt = f"{real:.1f}"
            if txt.endswith(".0"):
                txt = txt[:-2]
            store.set_config(key, txt)
            self.owner.apply_ui_settings()
            if after:
                after(real)

        s.valueChanged.connect(on_change)
        s.sliderReleased.connect(on_commit)
        commit_timer.timeout.connect(on_commit)
        col.addWidget(s)
        return col

    def color_block(self, title, hint, key, default, palette=None, auto_label=None):
        col = QVBoxLayout()
        col.setSpacing(6)
        head = QHBoxLayout()
        head.addLayout(self.card_head(title, hint), 1)
        cur = store.config(key, default) or default
        host, sws = self.color_row(palette or NOTE_FG_PALETTE, cur,
                                   lambda c: self.set_color(key, c, sws))
        if auto_label:
            b0 = flat_btn(auto_label, 10.5, SUB, h=28, pad=12)
            b0.clicked.connect(lambda: self.set_color(key, "", sws))
            head.addWidget(b0, 0, Qt.AlignTop)
        b = flat_btn("自定义", 10.5, SUB, h=28, pad=14)
        b.clicked.connect(lambda: self.pick_custom(key, "选择" + title))
        head.addWidget(b, 0, Qt.AlignTop)
        col.addLayout(head)
        col.addWidget(host)
        return col

    def font_block(self, title, key, default):
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label(title, 13, "500", TEXT), 1)
        combo = QComboBox()
        combo.addItems(FONT_CHOICES)
        fam = store.config(key, default) or default
        if combo.findText(fam) < 0:
            combo.addItem(fam)
        combo.setCurrentText(fam)
        combo.setFixedSize(170, 32)
        combo.setCursor(Qt.PointingHandCursor)
        combo.setStyleSheet(
            f"QComboBox {{ font-family:'{FONT}'; font-size:12px; color:{TEXT};"
            " background:#FFFFFF; border:1px solid #E4E6EA; border-radius:8px; padding-left:10px; }"
            f"QComboBox:hover {{ border:1px solid {GREEN}; }}"
            "QComboBox::drop-down { width:22px; border:none; }"
            "QComboBox QAbstractItemView { border:1px solid #E4E6EA; background:#FFFFFF;"
            f" selection-background-color:{GREEN_SOFT}; selection-color:{GREEN}; outline:none; }}"
        )
        combo.currentTextChanged.connect(lambda t, k=key: self.on_font_cfg(k, t))
        row.addWidget(combo, 0, Qt.AlignVCenter)
        return row

    def on_font_cfg(self, key, text):
        if not text:
            return
        store.set_config(key, text)
        self.owner.apply_ui_settings()

    def switch_block(self, title, hint, key, on_toggle, holder=None, attr=None):
        col = QVBoxLayout()
        col.setSpacing(0)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addLayout(self.card_head(title, hint), 1)
        sw = ToggleSwitch(store.config(key, "1") == "1", on_toggle)
        row.addWidget(sw, 0, Qt.AlignVCenter)
        col.addLayout(row)
        if holder is not None and attr:
            setattr(holder, attr, sw)       # 外面要能拿它同步状态
        return col

    def sync_quick_switch(self):
        """快捷条被手动关掉时，把「开启快捷回复」开关也跟着摆成关闭"""
        sw = getattr(self, "sw_quick_on", None)
        if sw is not None:
            try:
                sw.set_checked(store.config("quick_on", "1") == "1")
            except RuntimeError:
                pass

    def sync_quick_phrases(self):
        """快捷条上点了眼睛图标，把「显示常用短语」开关摆成同状态"""
        sw = getattr(self, "sw_phrases", None)
        if sw is not None:
            try:
                sw.set_checked(store.config("quick_phrases", "1") == "1")
            except RuntimeError:
                pass

    def fold_card(self, title, opened=False):
        """可折叠的设置卡：点标题行展开 / 收起，返回 (卡片控件, 内容布局)"""
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(0)
        head = QPushButton()
        head.setCursor(Qt.PointingHandCursor)
        head.setFixedHeight(30)
        head.setStyleSheet(
            "QPushButton { background:transparent; border:none; text-align:left; padding:0;"
            f" {qss_font(13, '600', TEXT)} }}"
            f"QPushButton:hover {{ color:{GREEN}; }}")
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 12, 0, 2)
        bl.setSpacing(12)
        body.setVisible(opened)
        head.setText(("▾   " if opened else "▸   ") + title)

        def toggle():
            vis = not body.isVisible()
            body.setVisible(vis)
            head.setText(("▾   " if vis else "▸   ") + title)

        head.clicked.connect(toggle)
        il.addWidget(head)
        il.addWidget(body)
        return white_card(inner, margins=(18, 10, 18, 12)), bl

    # ---------- 主界面 ----------
    def page_main(self):
        lay = self.right_lay
        lay.addWidget(label("主界面", 11, "normal", SUB))
        tip = label("参数分了组，点标题展开 / 收起", 10.5, "normal", PLACEHOLDER)
        lay.addWidget(tip)

        card, bl = self.fold_card("外观", opened=True)
        bl.addLayout(self.color_block("主界面背景色", "整块底板的颜色，选深色时记得把文字色调亮",
                                      "bg_main", BG, NAV_PALETTE))
        bl.addLayout(self.color_block("顶部按钮背景色", "四个按钮的底色，点色块立即生效",
                                      "nav_bg", NAV_BG, NAV_PALETTE))
        bl.addLayout(self.color_block("顶部按钮文字颜色", "图标和文字一起变色，深底建议白色",
                                      "nav_fg", NAV_FG, NAV_FG_PALETTE))
        lay.addWidget(card)

        card, bl = self.fold_card("好友卡")
        bl.addLayout(self.slider_block("好友名字号", "中间那个好友昵称的大小",
                                       "friend_name_size", 19, 24, 50, fmt="{:.1f} px"))
        bl.addLayout(self.font_block("好友名字体", "friend_name_font", FONT))
        bl.addLayout(self.color_block("好友名字颜色", "昵称的文字颜色",
                                      "friend_name_fg", TEXT, NOTE_FG_PALETTE))
        bl.addLayout(self.color_block("好友卡底色", "整张好友卡的背景色",
                                      "friend_card_bg", CARD, NAV_PALETTE))
        bl.addLayout(self.slider_block("好友卡高度", "整张卡片的高度，上下各留 12 的边",
                                       "friend_card_h", 64, 52, 110,
                                       half=False, step=2, fmt="{:.0f} px"))
        lay.addWidget(card)

        card, bl = self.fold_card("分类胶囊")
        bl.addLayout(self.switch_block("分类用颜色区分", "关掉后所有分类统一用微信绿，不再各自配色",
                                       "cat_color_on", self.on_cat_color_toggle))
        bl.addLayout(self.slider_block("分类字号", "分类胶囊里文字的大小",
                                       "cat_chip_size", 11, 18, 32, fmt="{:.1f} px"))
        bl.addLayout(self.font_block("分类字体", "cat_chip_font", FONT))
        bl.addLayout(self.switch_block("分类底色跟随分类色", "关掉后所有分类用下面那个统一底色",
                                       "cat_chip_tint", self.on_chip_tint_toggle))
        bl.addLayout(self.color_block("分类统一底色", "不跟随分类色时用的底色",
                                      "cat_chip_bg", "#F4F5F7", NAV_PALETTE))
        bl.addLayout(self.color_block("分类文字颜色", "不选就用分类自身的深色，选了就固定",
                                      "cat_chip_fg", TEXT, NOTE_FG_PALETTE,
                                      auto_label="跟随分类色"))
        bl.addLayout(self.color_block("分类卡片底色", "「分类」这一整张卡的背景色，和胶囊底色分开调",
                                      "cat_card_bg", CARD, NAV_PALETTE))
        lay.addWidget(card)

        card, bl = self.fold_card("备注区")
        bl.addLayout(self.slider_block("好友备注区高度", "「好友备注」那个框的高度，编辑框会撑满整块",
                                       "note_size", store.config("note_size", "150") or 150,
                                       90, 340, half=False, step=4, fmt="{:.0f} px"))
        bl.addLayout(self.slider_block("公共备注区高度", "「公共备注」单独调，两条互不影响",
                                       "public_size", store.config("public_size", "150") or 150,
                                       90, 340, half=False, step=4, fmt="{:.0f} px"))
        bl.addLayout(self.slider_block("备注区字号", "备注内容的文字大小",
                                       "note_font_size", 12.5, 20, 44, fmt="{:.1f} px"))
        bl.addLayout(self.font_block("备注区字体", "note_font", FONT))
        bl.addLayout(self.color_block("备注文字颜色", "备注内容的文字颜色",
                                      "note_fg", TEXT, NOTE_FG_PALETTE))
        bl.addLayout(self.color_block("备注背景颜色", "每条备注框的底色",
                                      "note_bg", INPUT_BG, NAV_PALETTE))
        bl.addLayout(self.switch_block("显示公共备注区", "关掉后主窗口不再显示公共备注的编辑框",
                                       "show_public", self.on_public_toggle))
        lay.addWidget(card)

        card, bl = self.fold_card("话术区")
        bl.addLayout(self.slider_block("话术字号", "主界面每一条话术的字号",
                                       "script_size", 12, 16, 40, fmt="{:.1f} px"))
        bl.addLayout(self.font_block("话术字体", "script_font", FONT))
        bl.addLayout(self.color_block("话术文字颜色", "话术卡片里文字的颜色",
                                      "script_fg", TEXT, NOTE_FG_PALETTE))
        bl.addLayout(self.color_block("话术卡片底色", "每条话术卡片的背景色",
                                      "script_bg", CARD, NAV_PALETTE))
        lay.addWidget(card)

    # ---------- 快捷回复 ----------
    def page_quick(self):
        lay = self.right_lay
        lay.addWidget(label("快捷回复", 11, "normal", SUB))
        _tgt = target_def()["label"]
        _qlb = label("贴在%s底边下面的独立小条：一排常用短语 + 一个搜索框，"
                     "平时不挡聊天，输入关键字才展开结果" % _tgt,
                     10.5, "normal", PLACEHOLDER)
        self._reg_target(_qlb)
        lay.addWidget(_qlb)

        card, bl = self.fold_card("总开关", opened=True)
        b = self.switch_block("开启快捷回复",
                              "关掉后不显示这条小窗口，也不跟着%s跑" % _tgt,
                              "quick_on", self.on_quick_on_toggle,
                              holder=self, attr="sw_quick_on")
        self._reg_target_lay(b)
        bl.addLayout(b)
        b = self.switch_block("启动时显示",
                              "每次打开软件就自动贴到%s底部（不抢焦点）" % _tgt,
                              "quick_show", self.on_quick_show_toggle)
        self._reg_target_lay(b)
        bl.addLayout(b)
        bl.addLayout(self.switch_block("显示常用短语",
                                       "关掉后这条小窗只留搜索框，更清爽；"
                                       "快捷条右上角的眼睛图标也能随时切换，两边状态同步",
                                       "quick_phrases", self.on_quick_phrases_toggle,
                                       holder=self, attr="sw_phrases"))
        row = QHBoxLayout()
        b = flat_btn("现在显示它", 11, GREEN_DARK, GREEN_SOFT, GREEN_SOFT, 30, 14)
        b.clicked.connect(lambda: self.owner.show_quick_now())
        row.addWidget(b)
        row.addStretch(1)
        bl.addLayout(row)
        lay.addWidget(card)

        card, bl = self.fold_card("窗口")
        _wav = label("宽度自动跟着%s窗口走（和%s一样宽），%s拖宽拖窄它也跟着变"
                     % (_tgt, _tgt, _tgt), 10.5, "normal", PLACEHOLDER)
        self._reg_target(_wav)
        bl.addWidget(_wav)
        bl.addLayout(self.slider_block("收起时的高度", "平时只有常用短语和搜索框，就这个高度",
                                       "quick_strip_h", 92, 72, 170,
                                       half=False, step=2, fmt="{:.0f} px"))
        bl.addLayout(self.slider_block("展开后的最高高度",
                                       "结果少时窗口就矮、结果多时按条数长高；长到这个高度就不再长，"
                                       "多的条目在列表里滚动看",
                                       "quick_h", 520, 200, 760,
                                       half=False, step=20, fmt="{:.0f} px"))
        b = self.slider_block("离%s底边的距离" % _tgt, "正数往下离远点、负数往上贴紧",
                              "quick_gap", 8, -40, 240,
                              half=False, step=2, fmt="{:.0f} px")
        self._reg_target_lay(b)
        bl.addLayout(b)
        bl.addLayout(self.switch_block("发完一条就收起",
                                       "关掉时发完自动清空搜索框，方便接着发下一条",
                                       "quick_close", self.on_quick_close_toggle))
        lay.addWidget(card)

        card, bl = self.fold_card("外观")
        bl.addLayout(self.slider_block("字号", "常用短语、搜索框、结果列表一起变大变小",
                                       "quick_fs", 11, 18, 36, fmt="{:.1f} px"))
        bl.addLayout(self.font_block("字体", "quick_font", FONT))
        bl.addLayout(self.color_block("文字颜色", "常用短语和结果正文的文字颜色",
                                      "quick_fg", TEXT, NOTE_FG_PALETTE))
        bl.addLayout(self.color_block("背景颜色", "这条小窗口的底色",
                                      "quick_bg", "#FFFFFF", NAV_PALETTE))
        lay.addWidget(card)

        card, bl = self.fold_card("常用短语", opened=True)
        bl.addWidget(label("顶部那一排小方块，点一下就发送；按下面的顺序显示",
                           10.5, "normal", PLACEHOLDER))
        self.fav_box = QWidget()
        fbl = QVBoxLayout(self.fav_box)
        fbl.setContentsMargins(0, 0, 0, 0)
        fbl.setSpacing(6)
        bl.addWidget(self.fav_box)
        self.fill_fav_box()
        hint = label("想增删改：到主界面「★ 常用回复」分类里改话术即可，这里会自动跟着变；"
                     "那一排空了会自动补几条默认短语", 10.5, "normal", PLACEHOLDER)
        hint.setWordWrap(True)
        bl.addWidget(hint)
        lay.addWidget(card)


    def fill_fav_box(self):
        try:
            while self.fav_box.layout().count():
                it = self.fav_box.layout().takeAt(0)
                w = it.widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()
        except RuntimeError:
            return
        rows = [d for d in store.all_scripts("") if "常用" in (d.get("分类") or "")]
        if not rows:
            self.fav_box.layout().addWidget(
                label("还没有常用话术，去主界面新建一个分类名叫「常用」的放几条进去",
                      11, "normal", PLACEHOLDER))
            return
        for d in rows[:10]:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            n = label(d.get("名称") or "", 11.5, "600", TEXT)
            n.setFixedWidth(96)
            rl.addWidget(n)
            c = label((d.get("内容") or "").replace("\n", " "), 11, "normal", SUB)
            c.setWordWrap(False)
            rl.addWidget(c, 1)
            self.fav_box.layout().addWidget(row)

    # ---------- 回复窗口 ----------
    def page_reply(self):
        lay = self.right_lay
        lay.addWidget(label("回复窗口", 11, "normal", SUB))

        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(12)
        il.addLayout(self.color_block("窗口背景色", "回复窗整块底板的颜色",
                                      "bg_reply", BG, NAV_PALETTE))
        il.addLayout(self.color_block("标题栏颜色", "顶部「回复 · 分类与话术管理」那一条",
                                      "head_reply", HEAD_GREEN, NAV_PALETTE))
        il.addLayout(self.slider_block("窗口宽度", "左栏分类固定 120，多出来的宽度都给右侧话术",
                                       "reply_win_w", store.config("reply_win_w", "820") or 820,
                                       700, 1200, half=False, step=20, fmt="{:.0f} px",
                                       after=lambda v: self.apply_reply_width(v)))
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(10)
        il2.addWidget(label("左侧分类", 12, "600", SUB))
        il2.addLayout(self.slider_block("分类字号", "分类名称的字号，「N 条话术」会跟着缩放",
                                        "reply_cat_size", 14, 20, 44, fmt="{:.1f} px"))
        il2.addLayout(self.font_block("分类字体", "reply_cat_font", FONT))
        il2.addLayout(self.color_block("分类文字颜色", "未选中分类的文字颜色，选中时仍按分类自带色",
                                       "reply_cat_fg", TEXT, NOTE_FG_PALETTE))
        il2.addLayout(self.color_block("分类背景颜色", "每个分类行的底色；最前面的空心圆是「无底色」",
                                       "reply_cat_bg", CARD, NAV_PALETTE))
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

        inner3 = QWidget()
        il3 = QVBoxLayout(inner3)
        il3.setContentsMargins(0, 0, 0, 0)
        il3.setSpacing(10)
        il3.addWidget(label("右侧话术", 12, "600", SUB))
        # 说明行必须短（设置页的说明不换行，长文案会把右侧开关挤出窗口），
        # 详细解释放到下面可换行的小字提示里
        il3.addLayout(self.switch_block(
            "新话术排在最上面",
            "新加入的话术马上出现在最上面；关掉则排在最后",
            "script_order_new_first", self.on_script_order_toggle))
        _ord_tip = label(
            "切换开关的这一刻，现有话术会按创建时间整体重排一次；"
            "之后仍可按住卡片拖动自定义先后。", 10.5, "normal", PLACEHOLDER)
        _ord_tip.setWordWrap(True)
        il3.addWidget(_ord_tip)
        il3.addLayout(self.slider_block("话术名称字号", "「问候1」「问候2」这种标题的字号，一般比正文小",
                                        "reply_name_size", 11.5, 20, 30, fmt="{:.1f} px"))
        il3.addLayout(self.slider_block("话术内容字号", "话术正文的字号",
                                        "reply_script_size", 12.5, 20, 44, fmt="{:.1f} px"))
        il3.addLayout(self.font_block("话术字体", "reply_script_font", FONT))
        il3.addLayout(self.color_block("话术文字颜色", "话术名称和正文的颜色",
                                       "reply_script_fg", TEXT, NOTE_FG_PALETTE))
        il3.addLayout(self.color_block("话术卡片底色", "每条话术卡片的背景色",
                                       "reply_script_bg", CARD, NAV_PALETTE))
        lay.addWidget(white_card(inner3, margins=(18, 16, 18, 16)))

        inner4 = QWidget()
        il4 = QVBoxLayout(inner4)
        il4.setContentsMargins(0, 0, 0, 0)
        il4.setSpacing(8)
        il4.addWidget(label("表情库", 12, "600", SUB))
        tip = label("编辑话术时点「😊 表情」就能插进去；这里打开的是同一个表情库，"
                    "点一个会复制到剪贴板，方便贴到任何地方", 10.5, "normal", PLACEHOLDER)
        tip.setWordWrap(True)
        il4.addWidget(tip)
        row = QHBoxLayout()
        b = flat_btn("打开表情库", 11, GREEN_DARK, GREEN_SOFT, GREEN_SOFT, 30, 14)
        b.clicked.connect(self.open_emoji_lib)
        row.addWidget(b)
        row.addStretch(1)
        il4.addLayout(row)
        lay.addWidget(white_card(inner4, margins=(18, 16, 18, 16)))

    # ---------- 备注窗口 ----------
    def page_note(self):
        lay = self.right_lay
        lay.addWidget(label("备注窗口", 11, "normal", SUB))

        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(12)
        il.addLayout(self.color_block("窗口背景色", "备注窗整块底板的颜色",
                                      "bg_note", BG, NAV_PALETTE))
        il.addLayout(self.color_block("标题栏颜色", "顶部「备注 · 好友备注管理」那一条",
                                      "head_note", HEAD_AMBER, NAV_PALETTE))
        il.addLayout(self.slider_block("窗口宽度", "只加宽「备注内容」这一列，昵称、时间、删除列宽度不变",
                                       "note_win_w", store.config("note_win_w", "1120") or 1120,
                                       840, 1500, half=False, step=20, fmt="{:.0f} px",
                                       after=self.apply_note_width))
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(10)
        il2.addWidget(label("备注列表", 12, "600", SUB))
        il2.addLayout(self.slider_block("列表字号", "昵称与备注内容的字号，行高会跟着变",
                                        "note_list_size", 12.5, 20, 44, fmt="{:.1f} px"))
        il2.addLayout(self.font_block("列表字体", "note_list_font", FONT))
        il2.addLayout(self.color_block("列表文字颜色", "昵称与备注内容的文字颜色",
                                       "note_list_fg", TEXT, NOTE_FG_PALETTE))
        il2.addLayout(self.color_block("列表底色", "表格区域的背景色",
                                       "note_list_bg", CARD, NAV_PALETTE))
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

        inner3 = QWidget()
        il3 = QVBoxLayout(inner3)
        il3.setContentsMargins(0, 0, 0, 0)
        il3.setSpacing(10)
        il3.addWidget(label("表头", 12, "600", SUB))
        il3.addLayout(self.slider_block("表头字号", "「好友昵称 / 备注内容 / 修改时间」这一行的字号",
                                        "note_head_size", 11, 16, 40, fmt="{:.1f} px"))
        il3.addLayout(self.color_block("表头文字颜色", "表头文字的颜色",
                                       "note_head_fg", SUB, NOTE_FG_PALETTE))
        il3.addLayout(self.color_block("表头背景色", "表头这一行的背景色",
                                       "note_head_bg", CARD, NAV_PALETTE))
        lay.addWidget(white_card(inner3, margins=(18, 16, 18, 16)))

    # ---------- 设置窗口 ----------
    def page_set(self):
        lay = self.right_lay
        lay.addWidget(label("设置窗口", 11, "normal", SUB))

        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(12)
        il.addLayout(self.color_block("窗口背景色", "设置窗整块底板的颜色",
                                      "bg_set", BG, NAV_PALETTE))
        il.addLayout(self.color_block("标题栏颜色", "顶部「设置」那一条",
                                      "head_set", HEAD_BLUE, NAV_PALETTE))
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(10)
        il2.addWidget(label("设置页文字", 12, "600", SUB))
        il2.addLayout(self.slider_block("文字字号", "12 为默认大小，往右整体放大所有文字",
                                        "set_font_size", store.config("set_font_size", "12") or 12,
                                        9, 16, half=False, fmt="{:.0f} px"))
        il2.addLayout(self.font_block("文字字体", "set_font", FONT))
        il2.addLayout(self.color_block("文字颜色", "统一下所有说明文字的颜色",
                                       "set_fg", TEXT, NOTE_FG_PALETTE))
        tip = label("注：文字颜色只改设置窗口里的说明文字，带底色的徽章保持原样。",
                    10.5, "normal", PLACEHOLDER)
        tip.setWordWrap(True)
        il2.addWidget(tip)
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

    # ---------- 设置窗口自身：颜色 / 字号 ----------
    def apply_text_style(self):
        try:
            base = float(store.config("set_font_size", "12") or 12)
        except ValueError:
            base = 12.0
        fam = store.config("set_font", FONT) or FONT
        fg = (store.config("set_fg", "") or "").strip()
        scale = max(0.55, base / 12.0)
        for lb in self.findChildren(QLabel):
            px0 = lb.property("px0")
            if px0 is None:
                continue
            px = max(8.0, float(px0) * scale)
            color = fg or lb.property("pxc") or TEXT
            weight = lb.property("pxw") or "normal"
            lb.setStyleSheet(label_qss(fam, px, weight, color))

    def apply_style_settings(self):
        self.set_window_bg(store.config("bg_set", BG))
        self.set_head_color(store.config("head_set", HEAD_BLUE))
        self.apply_text_style()

    def apply_note_width(self, w):
        win = self.owner.note_win
        if win is None:
            return
        win.resize(max(840, int(w)), win.height())

    def apply_reply_width(self, w):
        win = self.owner.reply_win
        if win is None:
            return
        win.resize(max(700, int(w)), win.height())

    def page_attach(self):
        lay = self.right_lay
        lay.addWidget(label("软件目录与文件说明", 11, "normal", SUB))

        # ---- 卡一：软件所在目录 ----
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(8)
        il.addLayout(self.card_head("软件根目录", "exe、数据库、附件目录都放在这一个文件夹里"))
        path_row = QHBoxLayout()
        path_row.setSpacing(10)
        self.path_label = label(store.BASE, 11.5, "normal", "#5A5A5A")
        self.path_label.setWordWrap(True)
        path_row.addWidget(self.path_label, 1)
        openb = flat_btn("打开目录", 11, h=30, pad=14)
        openb.clicked.connect(self.open_root_folder)
        path_row.addWidget(openb, 0, Qt.AlignVCenter)
        il.addLayout(path_row)
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        # ---- 卡二：软件使用的文件 ----
        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(0)
        il2.addLayout(self.card_head(
            "软件用到的文件与目录", "客户电脑上只会出现下面这几样，每一项都写明是干什么的"))
        il2.addSpacing(4)
        for name, where, keep, note in self.APP_ITEMS:
            il2.addWidget(self.file_info_row(name, where, keep, note))
        tip = label("当前这台电脑装的还是开发版（程序是 app_pyside.py，数据库在 e代码 目录）；"
                    "打包成 exe 交给客户后，就是上面这套结构。", 10.5, "normal", PLACEHOLDER)
        tip.setWordWrap(True)
        il2.addWidget(tip)
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

        # ---- 卡三：附件目录里的实际文件 ----
        inner3 = QWidget()
        il3 = QVBoxLayout(inner3)
        il3.setContentsMargins(0, 0, 0, 0)
        il3.setSpacing(8)
        h3 = QHBoxLayout()
        h3.addLayout(self.card_head("附件目录里现在有哪些文件", "双击任意一行可以直接打开该文件"), 1)
        refresh = flat_btn("刷新", 10.5, SUB, h=26, pad=12)
        refresh.clicked.connect(self.load_files)
        h3.addWidget(refresh, 0, Qt.AlignTop)
        il3.addLayout(h3)
        self.attach_table = self.make_file_table(
            ["文件名", "用在哪条话术", "大小 · 日期"], [(0, 210), (2, 130)])
        self.attach_table.setMinimumHeight(130)
        il3.addWidget(self.attach_table)
        self.attach_foot = label("", 10.5, "normal", PLACEHOLDER)
        il3.addWidget(self.attach_foot)
        lay.addWidget(white_card(inner3, margins=(18, 16, 18, 16)))

        self.load_files()

    def file_info_row(self, name, where, keep, note):
        row = QFrame()
        row.setObjectName("firow")
        row.setStyleSheet(
            f"#firow {{ background:transparent; border:none; border-bottom:1px solid #F4F5F7; }}"
        )
        lay = QVBoxLayout(row)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(name, 13.5, "600", TEXT), 0)
        top.addWidget(label(where, 10.5, "normal", SUB), 0)
        top.addStretch(1)
        keep_bg, keep_fg = (GREEN_SOFT, GREEN_DARK) if keep == "必需" else (
            ("#FDF3E7", "#B4741A") if keep == "自动维护" else ("#F4F5F7", SUB))
        chip = label(keep, 10, "600", keep_fg)
        chip.setStyleSheet(f"color:{keep_fg}; background:{keep_bg}; border-radius:9px; padding:2px 9px;")
        top.addWidget(chip, 0)
        lay.addLayout(top)
        body = label(note, 11.5, "normal", "#5C5C5C")
        body.setWordWrap(True)
        lay.addWidget(body)
        return row

    def open_root_folder(self):
        try:
            os.startfile(store.BASE)
        except OSError:
            pass

    def make_file_table(self, headers, fixed=None):
        """fixed: [(列序号, 宽度)]；第 1 列自适应"""
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.setShowGrid(False)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setFocusPolicy(Qt.NoFocus)
        t.setSelectionMode(QTableWidget.NoSelection)
        t.horizontalHeader().setHighlightSections(False)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for idx, w in (fixed or []):
            t.setColumnWidth(idx, w)
        t.verticalHeader().setDefaultSectionSize(34)
        t.setStyleSheet(
            f"QTableWidget {{ background:{CARD}; border:1px solid {LINE}; border-radius:10px;"
            f" outline:none; {qss_font(11.5, 'normal', TEXT)} }}"
            f"QTableWidget::item {{ padding:4px 10px; border-bottom:1px solid #F2F3F5; }}"
            f"QHeaderView::section {{ background:{CARD}; color:{SUB}; border:none;"
            f" border-bottom:1px solid {LINE}; padding:6px 10px; {qss_font(10.5, 'normal', SUB)} }}"
            + SCROLLBAR_QSS
        )
        t.doubleClicked.connect(lambda idx, tb=t: self.open_file_row(tb, idx))
        return t

    @staticmethod
    def human_size(n):
        try:
            n = float(n)
        except (TypeError, ValueError):
            return "--"
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return f"{int(n)} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024.0
        return "--"

    def file_row(self, table, path, note, show_size=True):
        t = table
        i = t.rowCount()
        t.insertRow(i)
        try:
            size = os.path.getsize(path)
            mtime = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d")
        except OSError:
            size, mtime = 0, ""
        name = os.path.basename(path)
        c0 = QTableWidgetItem(name)
        c0.setData(Qt.UserRole, path)
        t.setItem(i, 0, c0)
        t.setItem(i, 1, QTableWidgetItem(note))
        if show_size:
            txt = "目录" if os.path.isdir(path) else f"{self.human_size(size)} · {mtime[5:]}"
            c2 = QTableWidgetItem(txt)
            c2.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(i, 2, c2)
        else:
            t.setItem(i, 2, QTableWidgetItem(mtime))

    def open_file_row(self, table, index):
        it = table.item(index.row(), 0)
        path = it.data(Qt.UserRole) if it else None
        if path and os.path.exists(path):
            os.startfile(path)

    def load_files(self):
        # 附件目录
        self.attach_table.setRowCount(0)
        idx = store.attachment_index()
        count, total = 0, 0
        if os.path.isdir(store.ATTACH_DIR):
            try:
                names = sorted(os.listdir(store.ATTACH_DIR))
            except OSError:
                names = []
            for n in names:
                p = os.path.join(store.ATTACH_DIR, n)
                if os.path.isdir(p):
                    continue
                info = idx.get(n)
                note = (f"{info['类型']} · 属于话术「{info['话术']}」" if info
                        else "游离文件：没有话术引用，可以删")
                self.file_row(self.attach_table, p, note)
                count += 1
                try:
                    total += os.path.getsize(p)
                except OSError:
                    pass
        self.attach_foot.setText(
            f"共 {count} 个文件，合计 {self.human_size(total)}" if count else "附件目录还是空的，去回复窗给话术加图片或文件吧")

    # ---------- 数据统计 ----------
    # 已并入「常规参数」页底部，不再单开页面


    # ---------- 危险操作 ----------
    # ---------- 关于 ----------
    def page_about(self):
        lay = self.right_lay
        lay.addWidget(label("关于", 11, "normal", SUB))

        # 卡一：软件名、版本、作者、版权
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label(APP_NAME, 19, "600", TEXT), 0)
        top.addWidget(label("v" + APP_VERSION, 11.5, "600", GREEN_DARK), 0, Qt.AlignVCenter)
        top.addStretch(1)
        il.addLayout(top)
        il.addSpacing(4)
        il.addWidget(label("贴在微信窗口旁边的桌面话术助手", 11, "normal", SUB))
        il.addSpacing(12)
        for k, v in (("作者", "%s（v1.0.0 原创）\n%s（v1.1.0 起在原版基础上继续研发）"
                       % (APP_AUTHOR, APP_AUTHOR2)),
                      ("版权", APP_COPYRIGHT),
                      ("版本", "v%s（%s）" % (APP_VERSION, APP_BUILD)),
                      ("运行环境", "Windows 10 / 11 + 微信 3.9~4.2 或钉钉桌面版"),
                      ("全部数据", "软件目录下的 微钉助手.db，复制它就是完整备份")):
            row = QHBoxLayout()
            row.setSpacing(10)
            kl = label(k, 11.5, "normal", SUB)
            kl.setFixedWidth(72)
            row.addWidget(kl, 0, Qt.AlignTop)
            vl = label(v, 12, "normal", TEXT)
            vl.setWordWrap(True)
            row.addWidget(vl, 1)
            il.addLayout(row)
            il.addSpacing(9)
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        # 卡二：软件说明
        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(0)
        il2.addLayout(self.card_head("软件说明", "把话术、备注、快捷发送都安放在微信旁边"))
        body = label(APP_INTRO, 11.5, "normal", "#5C5C5C")
        body.setWordWrap(True)
        body.setContentsMargins(0, 8, 0, 0)
        il2.addWidget(body)
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

        # 卡三：打赏作者（v1.5.0.3）
        inner4 = QWidget()
        il4 = QVBoxLayout(inner4)
        il4.setContentsMargins(0, 0, 0, 0)
        il4.setSpacing(0)
        il4.addLayout(self.card_head("打赏作者", "软件免费使用；如果它帮到了你，欢迎请作者喝杯咖啡"))
        qr_row = QHBoxLayout()
        qr_row.setSpacing(24)
        qr_row.addStretch(1)
        for name, cap in (("微信.png", "微信扫一扫"), ("支付宝.png", "支付宝扫一扫")):
            box = QVBoxLayout()
            box.setSpacing(6)
            p = _bundled_file(name)
            if p:
                pm = QPixmap(p)
                if not pm.isNull():
                    pm = pm.scaledToWidth(150, Qt.SmoothTransformation)
                    img = QLabel()
                    img.setPixmap(pm)
                    img.setAlignment(Qt.AlignCenter)
                    img.setStyleSheet(
                        "background:#FFFFFF; border:1px solid #E6E8EC;"
                        " border-radius:8px; padding:6px;")
                    box.addWidget(img)
            cap_lbl = label(cap, 10.5, "normal", SUB)
            cap_lbl.setAlignment(Qt.AlignCenter)
            box.addWidget(cap_lbl)
            host = QWidget()
            host.setLayout(box)
            qr_row.addWidget(host, 0, Qt.AlignTop)
        qr_row.addStretch(1)
        il4.addLayout(qr_row)
        il4.addSpacing(4)
        sponsor = label("任意金额都是心意。无论是否打赏，都感谢你的使用与反馈。",
                        10.5, "normal", PLACEHOLDER)
        sponsor.setWordWrap(True)
        il4.addWidget(sponsor)
        lay.addWidget(white_card(inner4, margins=(18, 16, 18, 16)))

        # 卡四：版权与使用条款
        inner3 = QWidget()
        il3 = QVBoxLayout(inner3)
        il3.setContentsMargins(0, 0, 0, 0)
        il3.setSpacing(0)
        il3.addLayout(self.card_head("版权与使用条款", "可以随便装、随便用，但别改个名字拿去卖"))
        terms = label(APP_TERMS, 11, "normal", "#5C5C5C")
        terms.setWordWrap(True)
        terms.setContentsMargins(0, 8, 0, 0)
        il3.addWidget(terms)
        lay.addWidget(white_card(inner3, margins=(18, 16, 18, 16)))

        foot = label("这套信息也写进了 exe 的属性里：在 WeDingChatHelper.exe 上右键 → 属性 → 详细信息，"
                     "能看到作者、版本号和版权。", 10.5, "normal", PLACEHOLDER)
        foot.setWordWrap(True)
        lay.addWidget(foot)

    def page_danger(self):
        lay = self.right_lay
        lay.addWidget(label("危险操作", 11, "normal", SUB))

        # ---- 对接参数（微信/钉钉） ----
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(10)
        _tgt = target_def()["label"]
        _dlbl = label("%s对接参数" % _tgt, 12, "600", SUB)
        self._reg_target(_dlbl)
        il.addWidget(_dlbl)
        trow = QHBoxLayout()
        trow.setSpacing(10)
        trow.addWidget(label("当前对接", 12.5, "500", TEXT), 1)
        self.cur_target_lbl = label(target_def()["label"], 12.5, "600", GREEN)
        self._reg_target(self.cur_target_lbl)
        trow.addWidget(self.cur_target_lbl, 0, Qt.AlignVCenter)
        il.addLayout(trow)
        il.addLayout(self.switch_block(
            "跟随活动窗口",
            "切到哪个聊天软件就吸到哪个",
            "wx_follow_active", self.on_follow_toggle))
        tip = label("跟随开启时，前台切到微信、钉钉或飞书，助手自动贴到它旁边；"
                    "三个软件同时开着就都支持，无需手动切换。不想跟随可关掉开关，"
                    "固定对接当前目标。", 10.5, "normal", PLACEHOLDER)
        tip.setWordWrap(True)
        il.addWidget(tip)
        d = target_def()
        for title, hint, key, default in (
            ("进程名",
             "一般不用改：程序会自动认当前对接目标的进程"
             "（微信 Weixin.exe / WeChat.exe，钉钉 DingTalk.exe，飞书 Feishu.exe）",
             "wx_process", ",".join(d["procs"])),
            ("好友名节点",
             "微信/钉钉：AutomationId 含这段文字的节点；飞书：会话名容器的界面类名",
             "wx_name_node", d["name_node"]),
            ("聊天输入框节点",
             "发送时往哪个输入框贴内容，一般不用改；飞书填的是界面类名",
             "wx_input_node", d["input_node"]),
            ("发送按钮名称",
             "找名字等于这个的按钮来点发送；飞书填界面类名，找不到就改用回车",
             "wx_send_btn", d["send_btn"]),
        ):
            row = QHBoxLayout()
            row.setSpacing(10)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, 12.5, "500", TEXT))
            h = label(hint, 10, "normal", PLACEHOLDER)
            h.setWordWrap(True)
            col.addWidget(h)
            row.addLayout(col, 1)
            e = line_edit("", 32, 11.5)
            e.setFixedWidth(240)
            e.setText(store.config(key, default) or default)
            e.editingFinished.connect(lambda k=key, w=e: self.save_wx_param(k, w.text()))
            row.addWidget(e, 0, Qt.AlignVCenter)
            il.addLayout(row)
            setattr(self, "wx_" + key + "_edit", e)

        brow = QHBoxLayout()
        brow.setSpacing(10)
        auto = QPushButton("自动识别节点")
        auto.setCursor(Qt.PointingHandCursor)
        auto.setFixedHeight(34)
        auto.setStyleSheet(
            f"QPushButton {{ {qss_font(11.5, '500', TEXT)} background:#F2F4F7;"
            " border:none; border-radius:17px; padding:0 16px; }"
            "QPushButton:hover { background:#E8EBF0; }")
        auto.clicked.connect(self.autofill_wx)
        brow.addWidget(auto, 0, Qt.AlignVCenter)
        diag = QPushButton("导出诊断报告")
        diag.setCursor(Qt.PointingHandCursor)
        diag.setFixedHeight(34)
        diag.setStyleSheet(
            f"QPushButton {{ {qss_font(11.5, '500', TEXT)} background:#F2F4F7;"
            " border:none; border-radius:17px; padding:0 16px; }"
            "QPushButton:hover { background:#E8EBF0; }")
        diag.clicked.connect(self.export_diag)
        brow.addWidget(diag, 0, Qt.AlignVCenter)
        brow.addStretch(1)
        test = primary_btn("保存并测试连接", 11.5, 34)
        test.clicked.connect(self.test_wx)
        brow.addWidget(test)
        il.addLayout(brow)
        _sb = self.switch_block("双击话术直接发送",
                                "双击主界面的话术就发到%s当前聊天；只想标记不想发就关掉" % _tgt,
                                "wx_send_on", self.on_send_toggle)
        self._reg_target_lay(_sb)
        il.addLayout(_sb)
        il.addLayout(self.switch_block("一并发图片和文件",
                                       "话术带附件时，跟着文字一起发给当前好友",
                                       "wx_send_attach", self.on_send_attach_toggle))
        self.wx_status = label("还没测试", 10.5, "normal", PLACEHOLDER)
        self.wx_status.setWordWrap(True)
        il.addWidget(self.wx_status)
        lay.addWidget(white_card(inner, margins=(18, 16, 18, 16)))

        # ---- 窗口吸附（文案跟随对接目标：微信/钉钉） ----
        inner2 = QWidget()
        il2 = QVBoxLayout(inner2)
        il2.setContentsMargins(0, 0, 0, 0)
        il2.setSpacing(10)
        b = self.switch_block("吸附%s窗口" % _tgt,
                              "开启后主窗口自动贴到%s旁边，跟着%s一起移动" % (_tgt, _tgt),
                              "wx_dock", self.on_dock_toggle)
        self._reg_target_lay(b)
        il2.addLayout(b)
        srow = QHBoxLayout()
        srow.setSpacing(10)
        srow.addWidget(label("吸附位置", 12.5, "500", TEXT), 1)
        self.dock_seg = SegButton(["%s左侧" % _tgt, "%s右侧" % _tgt],
                                  0 if store.config("wx_dock_side", "left") == "left" else 1,
                                  self.on_dock_side_index, seg_w=88, height=32)
        srow.addWidget(self.dock_seg, 0, Qt.AlignVCenter)
        il2.addLayout(srow)
        il2.addLayout(self.slider_block("吸附间距", "正数留空隙，负数让两个窗口压在一起",
                                        "wx_dock_gap", store.config("wx_dock_gap", "10") or 0,
                                        -50, 50, half=False, step=2, fmt="{:+.0f} px",
                                        after=lambda v: self.owner.force_wx_refresh()))
        b = self.slider_block("跟随间隔", "多久对一次%s窗口的位置和高度，越小跟得越紧" % _tgt,
                              "wx_follow_ms", store.config("wx_follow_ms", "400") or 400,
                              100, 2000, half=False, step=50, fmt="{:.0f} ms",
                              after=lambda v: self.owner.apply_follow_interval())
        self._reg_target_lay(b)
        il2.addLayout(b)
        b = self.switch_block("高度跟随%s" % _tgt, "主窗口高度自动和%s窗口一样高" % _tgt,
                              "wx_fit_h", self.on_fit_h_toggle)
        self._reg_target_lay(b)
        il2.addLayout(b)
        b = self.switch_block("%s在前台时显示在它上面" % _tgt,
                              "把本窗口排在%s前面，但不做系统级置顶，也不抢%s输入焦点" % (_tgt, _tgt),
                              "wx_top", self.on_top_toggle)
        self._reg_target_lay(b)
        il2.addLayout(b)
        lay.addWidget(white_card(inner2, margins=(18, 16, 18, 16)))

        # ---- 清空数据 ----
        inner3 = QWidget()
        gl = QVBoxLayout(inner3)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(12)
        msg = label("清空全部数据会删除所有分类、话术、备注和已复制的附件文件，无法恢复。",
                    11.5, "normal", "#5A5A5A")
        msg.setWordWrap(True)
        gl.addWidget(msg)
        row = QHBoxLayout()
        row.addStretch(1)
        wipe = QPushButton("一键清空全部数据")
        wipe.setCursor(Qt.PointingHandCursor)
        wipe.setFixedHeight(36)
        wipe.setStyleSheet(
            f"QPushButton {{ {qss_font(12.5, '500', RED)} background:{RED_SOFT};"
            " border:none; border-radius:18px; padding:0 20px; }"
            "QPushButton:hover { background:#FADADA; }"
        )
        wipe.clicked.connect(self.clear_all)
        row.addWidget(wipe)
        gl.addLayout(row)
        lay.addWidget(white_card(inner3, margins=(18, 16, 18, 16)))

    # ---- 微信对接动作 ----
    def on_follow_toggle(self, checked):
        """跟随活动窗口（v1.5.0）：默认开；关掉后固定对接当前目标"""
        store.set_config("wx_follow_active", "1" if checked else "0")
        if checked:
            self.wx_status.setText("已开启跟随：切到微信、钉钉或飞书，助手会自动吸过去")
        else:
            self.wx_status.setText("已关闭跟随：固定对接当前目标")
        try:
            self.owner.force_wx_refresh()
        except Exception:
            pass

    def save_wx_param(self, key, val):
        val = (val or "").strip()
        if not val:
            return
        store.set_config(key, val)
        self.owner.force_wx_refresh()

    def test_wx(self):
        for key in ("wx_process", "wx_name_node", "wx_input_node", "wx_send_btn"):
            e = getattr(self, "wx_" + key + "_edit", None)
            if e is not None and e.text().strip():
                store.set_config(key, e.text().strip())
        hwnd = WeChatLink.find_hwnd()
        if not hwnd:
            self.wx_status.setText(
                "没找到%s窗口：确认%s已登录、没有最小化。"
                "进程名一般不用填，程序会自动认当前对接目标的进程"
                % (target_def()["label"], target_def()["label"]))
            return
        name = WeChatLink.current_friend(hwnd)
        root = WeChatSender.root(hwnd)
        field = WeChatSender.input_field(root) if root is not None else None
        parts = ["窗口已绑定（hwnd %d）" % hwnd,
                 "好友名：" + (name or "未读到，不影响发送")]
        if field is not None:
            try:
                cls = (field.ClassName or "") or field.ControlTypeName
            except Exception:
                cls = "已找到"
            parts.append("输入框：" + str(cls))
            parts.append("发送按钮：" + ("已找到" if WeChatSender.send_button(root) is not None
                                     else "没找到，将用回车"))
            self.set_wx_status(name, hwnd, "已连接")
        else:
            parts.append("输入框：没找到（已自动按位置兜底，仍不行请把这段截图发给作者）")
            self.set_wx_status(name, hwnd, "窗口已连接")
        self.wx_status.setText("；".join(parts))
        self.owner.force_wx_refresh()

    def autofill_wx(self):
        """把四个参数自动填成「现在这个微信版本」的真实值，填完点保存并测试即可"""
        try:
            got = WeChatSender.autodetect()
        except Exception as exc:
            self.wx_status.setText("识别失败：%s" % exc)
            return
        filled = []
        for key, attr in (("wx_process", "wx_wx_process_edit"),
                          ("wx_name_node", "wx_wx_name_node_edit"),
                          ("wx_input_node", "wx_wx_input_node_edit"),
                          ("wx_send_btn", "wx_wx_send_btn_edit")):
            val = got.get(key, "")
            e = getattr(self, attr, None)
            if e is not None and val:
                e.setText(val)
                filled.append(val)
        if not filled:
            self.wx_status.setText(
                "没扫到%s界面：先把%s窗口点出来、切到任意聊天，再点一次"
                % (target_def()["label"], target_def()["label"]))
            return
        self.wx_status.setText(
            "已按当前微信版本填好：%s　点右边「保存并测试连接」确认一下" % "、".join(filled))

    def export_diag(self):
        """把认微信的全过程写成一个文件：微信版本、窗口类名、整棵节点树都记在里面"""
        try:
            path = WeChatDiag.report()
        except Exception as exc:
            self.wx_status.setText("导出失败：%s" % exc)
            return
        self.wx_status.setText("诊断报告已生成：%s　把 诊断报告.txt 整个文件发给作者就行" % path)
        try:
            self.owner.toast("诊断报告已生成，位置见危险操作页")
        except Exception:
            pass

    def on_dock_toggle(self, checked):
        store.set_config("wx_dock", "1" if checked else "0")
        self.owner.force_wx_refresh()

    def on_dock_side_index(self, idx):
        self.on_dock_side("left" if idx == 0 else "right")

    def on_dock_side(self, side):
        store.set_config("wx_dock_side", side)
        self.owner.force_wx_refresh()

    def on_top_toggle(self, checked):
        store.set_config("wx_top", "1" if checked else "0")
        if not checked:
            self.owner.set_topmost(False)

    # ---- 运行日志 ----
    def refresh_log_path(self):
        """把当前日志路径和大小写出来；还没生成过就直说"""
        lb = getattr(self, "log_path_lbl", None)
        if lb is None:
            return
        p = log_file_path()
        try:
            sz = self.human_size(os.path.getsize(p))
            lb.setText("当前日志：%s（软件根目录）· %s" % (os.path.basename(p), sz))
        except OSError:
            lb.setText("当前日志：%s（软件根目录）· 还没有生成" % os.path.basename(p))

    def on_log_toggle(self, checked):
        set_log_enabled(checked)
        if checked:
            write_log("日志开关已打开")
        self.refresh_log_path()
        try:
            self.owner.toast("已打开助手日志" if checked else
                             "已关闭助手日志，之后不再生成新日志")
        except Exception:
            pass

    def clear_log_file(self):
        p = log_file_path()
        dlg = ConfirmDialog("清空助手日志",
                            "确定删除现有的 %s 和它的 .old 备份吗？"
                            "日志只用来排查问题，删掉不影响软件功能和数据。"
                            % os.path.basename(p))
        if dlg.exec() != QDialog.Accepted:
            return
        for q in (p, os.path.join(os.path.dirname(p), "助手日志%s.old.txt" % _inst_suffix())):
            try:
                if os.path.exists(q):
                    os.remove(q)
            except OSError:
                pass
        self.refresh_log_path()
        try:
            self.owner.toast("日志已清空")
        except Exception:
            pass

    def on_send_toggle(self, checked):
        store.set_config("wx_send_on", "1" if checked else "0")

    def on_send_attach_toggle(self, checked):
        store.set_config("wx_send_attach", "1" if checked else "0")

    def on_send_method(self, index):
        """0 自动 / 1 按钮 / 2 回车 / 3 Ctrl+回车"""
        try:
            i = int(index)
        except (TypeError, ValueError):
            i = 0
        store.set_config("wx_send_method", ("auto", "btn", "enter", "ctrl")[max(0, min(3, i))])

    def on_fit_h_toggle(self, checked):
        store.set_config("wx_fit_h", "1" if checked else "0")
        if not checked:
            self.owner.resize(500, 1200)
        self.owner.force_wx_refresh()

    def set_wx_status(self, name, hwnd, state):
        lb = getattr(self, "wx_status", None)
        if lb is None:
            return
        if hwnd:
            lb.setText(f"{state}　窗口句柄 {hwnd}　当前聊天对象「{name or '（未识别）'}」")
        else:
            lb.setText(state or "没找到%s窗口" % target_def()["label"])

    # ---------- 界面设置动作 ----------
    def on_cat_color_toggle(self, checked):
        store.set_config("cat_color_on", "1" if checked else "0")
        self.owner.apply_ui_settings()

    def on_chip_tint_toggle(self, checked):
        store.set_config("cat_chip_tint", "1" if checked else "0")
        self.owner.apply_ui_settings()

    def on_public_toggle(self, checked):
        store.set_config("show_public", "1" if checked else "0")
        self.owner.apply_ui_settings()

    def on_quick_show_toggle(self, checked):
        store.set_config("quick_show", "1" if checked else "0")
        if checked:
            self.owner.open_quick(focus=False)
        else:
            self.owner.close_quick()

    def on_script_order_toggle(self, checked):
        """新增话术落位开关（v1.3.9）：开=按时间反序插最上，关=正序排最后。
        切换时立即把现有话术按创建时间重排一次，之后拖拽仍可自定义。"""
        store.set_config("script_order_new_first", "1" if checked else "0")
        store.reorder_scripts_by_time(desc=checked)
        self.owner.apply_ui_settings()
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.reload()
            except RuntimeError:
                pass

    def on_quick_on_toggle(self, checked):
        store.set_config("quick_on", "1" if checked else "0")
        if not checked:
            self.owner.close_quick()
        else:
            # 打开总开关就立刻显示（「启动时显示」只负责下次启动，别让用户
            # 打开开关后什么都看不到，还得再点一次「现在显示它」）
            self.owner.open_quick(focus=False)

    def on_quick_close_toggle(self, checked):
        store.set_config("quick_close", "1" if checked else "0")

    def on_quick_phrases_toggle(self, checked):
        store.set_config("quick_phrases", "1" if checked else "0")
        qw = getattr(self.owner, "quick_win", None)
        if qw is not None:
            try:
                qw.apply_phrases()
            except RuntimeError:
                pass

    def open_emoji_lib(self):
        if getattr(self, "emoji_lib", None) is not None:
            try:
                self.emoji_lib.close()
            except RuntimeError:
                pass
        self.emoji_lib = EmojiPicker(None)
        self.emoji_lib.show()
        self.emoji_lib.raise_()

    def refresh_stats(self):
        st = store.stats()
        for k, v in (("分类", st["分类"]), ("话术", st["话术"]),
                     ("备注", st["备注"]), ("附件", st["附件"])):
            lab = getattr(self, "stat_labels", {}).get(k)
            if lab is None:
                continue
            try:
                lab.setText(str(v))
            except RuntimeError:      # 页面重建后旧标签已被销毁
                pass

    def clear_all(self):
        st = store.stats()
        dlg = ConfirmDialog(
            "清空全部数据",
            f"即将永久删除：{st['分类']} 个分类、{st['话术']} 条话术、{st['备注']} 条备注、"
            f"{st['附件']} 个附件文件。\n\n删除后无法恢复，确定继续吗？",
        )
        if dlg.exec() == QDialog.Accepted:
            # 清空之前先留一份完整备份，后悔了能找回来
            backup = ""
            try:
                import shutil
                stamp = datetime.now().strftime("%m%d_%H%M")
                backup = os.path.join(os.path.dirname(store.DB_PATH),
                                      f"微钉助手_备份_{stamp}.db")
                shutil.copy2(store.DB_PATH, backup)
            except OSError:
                backup = ""
            store.clear_all()
            self.build_page()
            self.owner.reload_all()


# ============================================================
# 快捷搜索窗：吸附在微信底部，打字搜话术，点一下 / 回车直接发
# ============================================================
QUICK_ROW_H = 42
QUICK_COLLAPSE_H = 92          # 只放常用短语 + 搜索框时的窗口高度
QUICK_HINT = "↑↓ 选择 · 回车发送 · 点某一行也能发"


def cfg_int(key, default, lo, hi):
    try:
        v = int(float(store.config(key, str(default)) or default))
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def quick_style():
    """快捷回复条的尺寸与配色：每次都从配置读，设置里改完立刻生效"""
    try:
        fs = float(store.config("quick_fs", "11") or 11)
    except (TypeError, ValueError):
        fs = 11.0
    fs = max(8.0, min(18.0, fs))
    return dict(
        strip_h=cfg_int("quick_strip_h", QUICK_COLLAPSE_H, 72, 170),
        expand_h=cfg_int("quick_h", 520, 200, 760),
        gap=cfg_int("quick_gap", 8, -40, 240),
        fs=fs,
        font=(store.config("quick_font", FONT) or FONT),
        fg=(store.config("quick_fg", TEXT) or TEXT),
        bg=(store.config("quick_bg", "#FFFFFF") or "#FFFFFF"),
    )


class QuickInput(QLineEdit):
    """搜索框：上下键移动选中，回车发送，Esc 清空"""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def keyPressEvent(self, event):
        k = event.key()
        if k in (Qt.Key_Down, Qt.Key_Up):
            self.owner.move_sel(1 if k == Qt.Key_Down else -1)
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.owner.send_selected()
            return
        if k == Qt.Key_Escape:
            if self.text():
                self.clear()
            else:
                # v1.4.3.2：托盘常驻后快捷条随时可收，不再限制主面板状态
                self.owner.hide()
            return
        super().keyPressEvent(event)


class QuickChip(QWidget):
    """顶部「常用短语」的一个小方块，点一下就发送"""

    def __init__(self, data, on_click):
        super().__init__()
        self.data, self.on_click = data, on_click
        self._hover = False
        self._flash_until = 0.0
        self.setCursor(Qt.PointingHandCursor)
        st = quick_style()
        self._fs, self._font, self._fg = st["fs"], st["font"], st["fg"]
        txt = self.short()
        f = qt_font(self._font, self._fs)
        self.setFixedSize(max(44, QFontMetrics(f).horizontalAdvance(txt) + 16),
                          max(24, int(round(self._fs * 2.4))))

    def short(self):
        t = (self.data.get("名称") or "").strip()
        return (t[:8] if t else "未命名")

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.on_click(self.data)

    def flash_active(self):
        return self._flash_until > time.monotonic()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        hot = self._hover or self.flash_active()
        p.fillPath(path, QColor("#F2FBF6" if hot else "#FFFFFF"))
        p.setPen(QPen(QColor(GREEN if hot else "#E6E8EC"), 1))
        p.drawPath(path)
        p.setFont(qt_font(self._font, self._fs))
        p.setPen(QColor(GREEN_DARK if hot else self._fg))
        p.drawText(self.rect(), Qt.AlignCenter, self.short())


class QuickRow(QWidget):
    """快搜窗里的一条话术：分类色条 + 正文 + 右侧分类名"""

    def __init__(self, data, index, active, on_click, sent=False):
        super().__init__()
        self.data, self.index, self.active = data, index, active
        self.on_click, self.sent = on_click, sent
        self._flash_until = 0.0
        st = quick_style()
        self._fs, self._font, self._fg = st["fs"], st["font"], st["fg"]
        self._h = QUICK_ROW_H
        self.setFixedHeight(self._h)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.on_click(self.data)

    def flash_active(self):
        return self._flash_until > time.monotonic()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 1.5, -0.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        if self.active:
            p.fillPath(path, QColor(GREEN_SOFT))
        elif self._hover:
            p.fillPath(path, QColor("#F7F8FA"))

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.data.get("颜色") or GREEN))
        p.drawRoundedRect(QRectF(7, 13, 3, self._h - 26), 1.5, 1.5)

        txt = (self.data.get("内容") or "").replace("\n", " ") or self.data.get("名称") or ""
        font = qt_font(self._font, self._fs + 0.5)
        fm = QFontMetrics(font)
        p.setFont(font)
        p.setPen(QColor("#A8A8A8" if (self.sent or self.flash_active()) else self._fg))
        p.drawText(QRectF(18, 0, self.width() - 104, self._h),
                   Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(txt, Qt.ElideRight, self.width() - 108))

        cat = self.data.get("分类") or ""
        font2 = qt_font(self._font, self._fs)
        p.setFont(font2)
        p.setPen(QColor(SUB))
        p.drawText(QRectF(self.width() - 88, 0, 78, self._h),
                   Qt.AlignVCenter | Qt.AlignRight,
                   QFontMetrics(font2).elidedText(cat, Qt.ElideRight, 76))


class QuickWindow(RoundedWindow):
    def __init__(self, owner):
        st = quick_style()
        self._st = st
        super().__init__(max(360, self._wx_width() or 500), st["strip_h"],
                         bg=st["bg"], flexible=True, min_size=(360, 46),
                         tool=not _inst_suffix())
        self.owner = owner
        self.items = []
        self.rows = {}
        self.sel = -1
        self.sent_ids = set()
        self._expanded = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # 右上角固定三个小图标：常用短语开关 + 主面板显示/隐藏 + 关闭。
        # 不跟着短语行一起隐藏，所以短语收起来之后还能点眼睛把它叫回来。
        self.corner = QWidget(self)
        self.corner.setFixedSize(76, 22)
        ccl = QHBoxLayout(self.corner)
        ccl.setContentsMargins(0, 0, 0, 0)
        ccl.setSpacing(2)
        self.phrase_btn = icon_btn(ICON_EYE_OPEN, size=22, fs=11)
        self.phrase_btn.clicked.connect(self.toggle_phrases)
        ccl.addWidget(self.phrase_btn)
        self.main_btn = icon_btn(ICON_MAIN_HIDE, size=22, fs=11)
        self.main_btn.clicked.connect(self.owner.toggle_main_hidden)
        ccl.addWidget(self.main_btn)
        self.close_btn = icon_btn(ICON_CLOSE, danger=True, size=22, fs=10)
        self.close_btn.clicked.connect(self.user_close)
        ccl.addWidget(self.close_btn)
        self.sync_main_hidden()

        # 一条横条：常用短语（点一下就发），像输入法的常用语
        self.strip_host = QWidget()
        strip_row = QHBoxLayout(self.strip_host)
        strip_row.setContentsMargins(2, 0, 80, 0)   # 右边给角标留位置
        strip_row.setSpacing(8)
        self.strip_title = label("常用短语", st["fs"], "600", SUB)
        self.strip_title.setStyleSheet(
            label_qss(st["font"], st["fs"], "600", SUB))
        strip_row.addWidget(self.strip_title)
        self.chips = {}
        self.chip_host = QWidget()
        self.chip_lay = QHBoxLayout(self.chip_host)
        self.chip_lay.setContentsMargins(0, 0, 0, 0)
        self.chip_lay.setSpacing(6)
        self.strip_sa = QScrollArea()
        self.strip_sa.setWidgetResizable(True)
        self.strip_sa.setFixedHeight(max(30, int(round(st["fs"] * 2.6))))
        self.strip_sa.setFrameShape(QFrame.NoFrame)
        self.strip_sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.strip_sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.strip_sa.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
            "QScrollArea > QWidget > QWidget { background:transparent; }")
        self.strip_sa.setWidget(self.chip_host)
        strip_row.addWidget(self.strip_sa, 1)
        root.addWidget(self.strip_host)

        self.input_row = QWidget()
        irl = QHBoxLayout(self.input_row)
        irl.setContentsMargins(0, 0, 80, 0)
        irl.setSpacing(0)
        self.input = QuickInput(self)
        self.input.setPlaceholderText("输入关键字搜话术，↑↓ 选择，回车发送")
        self.input.setFixedHeight(max(34, int(round(st["fs"] * 3))))
        self.input.setStyleSheet(
            f"QLineEdit {{ background:{INPUT_BG}; border:1px solid #E6E8EC; border-radius:10px;"
            f" padding-left:34px; {qss_font(st['fs'], 'normal', st['fg'])} }}"
            f"QLineEdit:focus {{ border:1px solid {GREEN}; background:#FFFFFF; }}")
        self.search_icon = QLabel(ICON_SEARCH, self.input)
        self.search_icon.setStyleSheet(f"color:{SUB}; {qss_font(11, 'normal', SUB)}")
        self.search_icon.setGeometry(11, 11, 18, 18)
        self.search_icon.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.input.textChanged.connect(self.refresh_list)
        irl.addWidget(self.input)
        root.addWidget(self.input_row)

        self.list_box = QWidget()
        self.list_lay = QVBoxLayout(self.list_box)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(2)
        self.list_lay.setAlignment(Qt.AlignTop)
        self.list_sa = QScrollArea()
        self.list_sa.setWidgetResizable(True)
        self.list_sa.setFrameShape(QFrame.NoFrame)
        self.list_sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_sa.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list_sa.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
            "QScrollBar:vertical { background:transparent; width:7px; margin:0; }"
            "QScrollBar::handle:vertical { background:#D8D8D8; border-radius:3px; min-height:24px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }")
        self.list_sa.setWidget(self.list_box)
        root.addWidget(self.list_sa, 1)
        self._want_h = st["strip_h"]

        self.hint = label(QUICK_HINT, 10.5, "normal", SUB)
        self.hint.setContentsMargins(4, 0, 0, 0)
        root.addWidget(self.hint)

        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(self.reset_hint)

        self.apply_phrases()          # 先按设置决定常用短语行显不显示
        self.set_expanded(False)
        self.refresh_chips()
        self.refresh_list()

    # ---------- 右上角图标 ----------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_corner()

    def _place_corner(self):
        """两个小图标钉在右上角，窗口变高变矮都跟着走；
        必须 raise_() 提上来，否则会被上面的短语行/输入框挡住点不到"""
        try:
            self.corner.move(self.width() - 10 - self.corner.width(), 8)
            self.corner.raise_()
        except Exception:
            pass

    def phrases_on(self):
        return (store.config("quick_phrases", "1") or "1") == "1"

    def apply_phrases(self):
        """按配置显示/隐藏常用短语那一行，眼睛图标同步换样子"""
        on = self.phrases_on()
        self.strip_host.setVisible(on)
        self.phrase_btn.setText(ICON_EYE_OPEN if on else ICON_EYE_CLOSED)
        self.phrase_btn.setStyleSheet(
            f"QPushButton {{ font-family:'{ICON_FONT}'; font-size:11px;"
            f" color:{GREEN if on else SUB}; border:none; border-radius:11px;"
            f" background:transparent; }}"
            f"QPushButton:hover {{ background:{NAV_BG_HOVER};"
            f" color:{GREEN_DARK if on else TEXT}; }}")
        self._place_corner()
        if self._expanded:
            self._want_h = self._want_expand(len(self.items))
            self._apply_height(self._want_h)
        else:
            self._apply_height(self._collapsed_h())

    def reload(self):
        """外部数据变了（分类改名/排序等）：短语条和搜索结果按新顺序重建（v1.3.5）"""
        self.refresh_chips()
        if self.items:
            self.refresh_list()       # 正在搜索：结果顺序跟着分类序走
        else:
            self.apply_phrases()      # 没在搜：只要重摆高度

    def toggle_phrases(self):
        store.set_config("quick_phrases", "0" if self.phrases_on() else "1")
        self.apply_phrases()
        self.show_hint("常用短语已%s" % ("显示" if self.phrases_on() else "隐藏"))
        try:
            self.owner.on_quick_phrases()
        except Exception:
            pass

    # ---------- 顶部常用短语 ----------
    def sync_main_hidden(self):
        """按主面板可见性同步右上角：隐藏时换成「唤回」图标。
        v1.4.3.2：托盘常驻后 × 不再禁用——两个窗口都收起时，
        托盘图标（单击显示，右键菜单）始终能把它们找回来"""
        hidden = not self.owner.isVisible()
        self.main_btn.setText(ICON_MAIN_SHOW if hidden else ICON_MAIN_HIDE)
        self.close_btn.setEnabled(True)

    def user_close(self):
        """用户点 × 关掉这条：设置里的「开启快捷回复」也跟着关，
        下次点微信不会再自己冒出来；想用就在设置里重新打开，
        或托盘右键菜单「显示快捷条」（v1.4.3.2 起主面板隐藏时也可关）"""
        store.set_config("quick_on", "0")
        self.hide()
        try:
            self.owner.on_quick_hidden()
        except Exception:
            pass

    def keep_above(self, hwnd):
        """本窗口排在微信上一层：不抢焦点，微信在前台也不遮住这条"""
        keep_above(self, hwnd)

    def _wx_width(self):
        """按微信窗口当前宽度取（拿不到就退默认 500）"""
        try:
            hwnd = WeChatLink.find_hwnd()
            rect = WeChatLink.rect_of(hwnd) if hwnd else None
        except Exception:
            rect = None
        if not rect:
            return 500
        try:
            ratio = QApplication.primaryScreen().devicePixelRatio() or 1.0
        except Exception:
            ratio = 1.0
        w = int((rect[2] - rect[0]) / ratio)
        scr = QApplication.primaryScreen().availableGeometry()
        return max(360, min(w, scr.width()))

    def _chip_avail(self):
        """短语行能放多宽：优先用滚动区视口的真实宽度，还没布局时按窗口估算"""
        try:
            vp = self.strip_sa.viewport()
            w = vp.width() if vp is not None else 0
        except RuntimeError:
            w = 0
        est = max(200, self.width() - 160)      # 估算：去掉标题、边距和右侧角标位置
        return min(w - 2, est) if w > 100 else est

    def refresh_chips(self):
        while self.chip_lay.count():
            it = self.chip_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.chips = {}
        favs = [x for x in store.all_scripts("") if "常用" in (x.get("分类") or "")]
        if not favs:                        # 没有可用短语时自动补几条默认的
            favs = store.ensure_favorites()
        # 字号越大方块越宽，按真实宽度逐个摆，放不下就停（以前按固定 78px
        # 估算，18px 时最后一个方块会被切掉一半——1.3.9.8 修）
        avail = self._chip_avail()
        gap = self.chip_lay.spacing()
        used = 0
        for d in favs:
            chip = QuickChip(d, self.send_item)
            need = chip.width() + (gap if self.chips else 0)
            if self.chips and used + need > avail:
                chip.deleteLater()
                break
            self.chips[d["编号"]] = chip
            self.chip_lay.addWidget(chip)
            used += need
        self.chip_lay.addStretch(1)

    # ---------- 列表 ----------
    def _chrome_h(self):
        """展开时除结果列表以外的固定高度：上下内边距 + 短语行 + 输入框 + 提示行 + 间距"""
        st = self._st
        input_h = max(34, int(round(st["fs"] * 3)))
        hint_h = max(16, int(round(st["fs"] * 1.7)))
        base = 8 + 8 + input_h + 6 + 6 + hint_h
        if self.phrases_on():
            base += self._strip_row_h() + 6
        return base

    def _strip_row_h(self):
        return max(30, int(round(self._st["fs"] * 2.6)))

    def _collapsed_h(self):
        """收起时的高度：留着短语行就是设置里那个值，砍掉短语行就只剩搜索框"""
        input_h = max(34, int(round(self._st["fs"] * 3)))
        if self.phrases_on():
            return max(self._st["strip_h"], 8 + 8 + self._strip_row_h() + 6 + input_h)
        return max(46, 8 + 8 + input_h)

    def _want_expand(self, rows):
        """按搜出来的条数算想要多高（不超过设置里的「展开最高高度」）"""
        row_h = QUICK_ROW_H + 2
        chrome = self._chrome_h()
        want = chrome + max(1, rows) * row_h
        return max(chrome + row_h, min(want, max(chrome + row_h, self._st["expand_h"])))

    def _apply_height(self, want):
        """把窗口高度和列表区高度一起摆好；列表放不下就出滚动条"""
        row_h = QUICK_ROW_H + 2
        if not self._expanded:
            self.list_sa.setFixedHeight(0)
            h = self._collapsed_h()
            if self.height() != h:
                self.resize(self.width(), h)
            return
        chrome = self._chrome_h()
        total = max(chrome + row_h, int(want))
        list_h = max(row_h, total - chrome)
        if self.list_sa.height() != list_h:
            self.list_sa.setFixedHeight(list_h)
        if self.height() != total:
            self.resize(self.width(), total)

    def _max_h_on_screen(self, wx_top, wx_bottom, gap):
        """最高不超过屏幕可用高度：展开时窗口会往里覆盖微信底部，
        所以按整块屏幕能用多高来算，别让窗口被裁到屏幕外面"""
        scr = QApplication.primaryScreen().availableGeometry()
        return max(self._collapsed_h(), int(scr.height()) - 16)

    def set_expanded(self, on):
        """没输入时只显示常用短语那一条，输入了才展开成结果列表"""
        self._expanded = on
        self.list_sa.setVisible(on)
        self.hint.setVisible(on)
        if not on:
            self._want_h = self._collapsed_h()
            self._apply_height(self._collapsed_h())

    def _scroll_to(self, i):
        """键盘选到屏幕外的行时把滚动条跟过去"""
        try:
            vp = self.list_sa.viewport().height()
            row_h = QUICK_ROW_H + 2
            y = i * row_h
            bar = self.list_sa.verticalScrollBar()
            cur = bar.value()
            if y < cur:
                bar.setValue(y)
            elif y + QUICK_ROW_H > cur + vp:
                bar.setValue(min(bar.maximum(), y + QUICK_ROW_H - vp))
        except Exception:
            pass

    def refresh_list(self):
        kw = self.input.text().strip()
        if kw and not self._expanded:
            self.set_expanded(True)
        elif not kw and self._expanded:
            self.set_expanded(False)

        items = store.all_scripts(kw) if kw else []
        self.items = items if kw else []          # 全部都给，超出部分靠滚动条看
        self.sel = 0 if self.items else -1

        while self.list_lay.count():
            it = self.list_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.rows = {}

        if kw:
            if not self.items:
                tip = label("没找到匹配的话术，换个词试试", 11.5, "normal", PLACEHOLDER)
                tip.setAlignment(Qt.AlignCenter)
                self.list_lay.addWidget(tip)
            else:
                for i, d in enumerate(self.items):
                    row = QuickRow(d, i, i == self.sel, self.send_item,
                                   sent=d["编号"] in self.sent_ids)
                    self.rows[i] = row
                    self.list_lay.addWidget(row)
        self.list_lay.invalidate()

        # 高度跟着搜出来的条数走，条数多了到上限就出滚动条
        self._want_h = self._want_expand(len(self.items))
        self._apply_height(self._want_h)
        try:
            self.list_sa.verticalScrollBar().setValue(0)
        except Exception:
            pass

    def move_sel(self, delta):
        if not self.items:
            return
        new = max(0, min(len(self.items) - 1, self.sel + delta))
        if new == self.sel:
            return
        self.sel = new
        for i, row in self.rows.items():
            row.active = (i == new)
            row.update()
        self._scroll_to(new)

    # ---------- 发送 ----------
    def send_selected(self):
        if 0 <= self.sel < len(self.items):
            self.send_item(self.items[self.sel])

    def send_item(self, data):
        sid = data["编号"]
        self.sent_ids.add(sid)
        self.owner.send_script(sid)
        if store.config("quick_close", "0") == "1":
            self.hide()
            return
        self.input.clear()          # 清空后自动回到常用列表，接着发下一条
        self.input.setFocus()

    def flash(self, sid):
        self.sent_ids.add(sid)
        for row in self.rows.values():
            if row.data["编号"] == sid:
                row._flash_until = time.monotonic() + 2.6
                row.update()
        chip = self.chips.get(sid)
        if chip is not None:
            chip._flash_until = time.monotonic() + 2.6
            chip.update()

    def flash_tick(self):
        """主窗心跳里顺手把过期的灰标刷回原色"""
        try:
            for row in self.rows.values():
                if row._flash_until and not row.flash_active():
                    row._flash_until = 0.0
                    row.update()
            for chip in self.chips.values():
                if chip._flash_until and not chip.flash_active():
                    chip._flash_until = 0.0
                    chip.update()
        except RuntimeError:
            pass

    # ---------- 提示 / 定位 ----------
    def show_hint(self, text, ok=True):
        self.hint.setText(text)
        self.hint.setStyleSheet(label_qss(self._st["font"], self._st["fs"], "600",
                                          GREEN_DARK if ok else RED))
        self._hint_timer.start(2200)

    def reset_hint(self):
        self.hint.setText(QUICK_HINT)
        self.hint.setStyleSheet(label_qss(self._st["font"], self._st["fs"], "normal", SUB))

    def dock(self, wrect, ratio):
        """贴在微信窗口底边、和微信一样宽；下面放不下就退回内侧"""
        left, top = wrect[0] / ratio, wrect[1] / ratio
        right, bottom = wrect[2] / ratio, wrect[3] / ratio
        gap = self._st["gap"]
        scr = QApplication.primaryScreen().availableGeometry()
        w = int(max(360, min(right - left, scr.width())))
        if abs(self.width() - w) > 3:       # 微信被拖宽拖窄，跟着变
            self.resize(w, self.height())
            self.refresh_chips()
        # 展开高度既要跟结果条数走，也不能超过屏幕能容下的高度
        if self._expanded:
            limit = self._max_h_on_screen(top, bottom, gap)
            self._apply_height(min(self._want_h, limit))
        else:
            self._apply_height(self._collapsed_h())
        h = self.height()
        x = int(left)
        y = int(bottom + gap)
        if y + h > scr.bottom() - 2:
            # 下方放不下：尽量往下贴（钳到屏幕底），只遮住目标窗口底边与屏幕底
            # 之间的亏空部分。不能整体缩进窗口内部——微信/钉钉的输入框和发送
            # 按钮都在底部，缩进去正好整块挡住发送按钮（实测盖过 100px）。
            y = int(min(bottom + gap, scr.bottom() - h))
        x = max(scr.left(), min(x, scr.right() - w))
        y = max(scr.top(), min(y, scr.bottom() - h))
        if abs(self.x() - x) > 1 or abs(self.y() - y) > 1:
            self.move(int(x), int(y))

    def apply_style(self):
        """设置里改了字号、字体、颜色、高度就跟着变"""
        st = quick_style()
        self._st = st
        self.set_window_bg(st["bg"])
        self.strip_title.setStyleSheet(label_qss(st["font"], st["fs"], "600", SUB))
        self.strip_sa.setFixedHeight(max(30, int(round(st["fs"] * 2.6))))
        self.input.setFixedHeight(max(34, int(round(st["fs"] * 3))))
        self.input.setStyleSheet(
            f"QLineEdit {{ background:{INPUT_BG}; border:1px solid #E6E8EC; border-radius:10px;"
            f" padding-left:34px; {qss_font(st['fs'], 'normal', st['fg'])} }}"
            f"QLineEdit:focus {{ border:1px solid {GREEN}; background:#FFFFFF; }}")
        self.hint.setStyleSheet(label_qss(st["font"], st["fs"], "normal", SUB))
        w = max(360, self.width())
        self.refresh_chips()
        self.apply_phrases()                # 字号变了，短语行高低跟着变
        self.refresh_list()                 # 行是按旧字号画的，重建一遍
        if self.width() != w:
            self.resize(w, self.height())


# ============================================================
# 主窗口 500 x 1200
# ============================================================
def send_plan(method):
    """按「发送方式」设置排出先试哪个动作：每种都留一次兜底，免得一种不灵就彻底发不出去。
    btn 点发送按钮 / enter 回车 / ctrl Ctrl+回车 / auto 自动（先按钮再回车再 Ctrl+回车）"""
    m = (method or "auto").strip()
    if m == "btn":
        return ["btn", "enter"]
    if m == "enter":
        return ["enter", "ctrl"]
    if m == "ctrl":
        return ["ctrl", "enter"]
    return ["btn", "enter", "ctrl"]


class MainWindow(RoundedWindow):
    def __init__(self):
        # v1.5.0.3：任务栏不显示主面板按钮（有托盘就够）
        super().__init__(500, 1200, min_size=(500, 620), flexible=True,
                         tool=not _inst_suffix())
        self.reply_win = None
        self.note_win = None
        self.setting_win = None
        self.quick_win = None
        self.friend_box = None
        self.public_box = None
        self.current_cat = None
        self.sent = set()
        self.cards = {}
        self._send_guard = {}
        self.cur_friend = FRIEND_NAME
        self.wx_hwnd = 0
        self._tray_quick = False      # 收进托盘前快捷条是否开着（唤回时还原）
        self._follow_pending = None   # 跟随模式：正在等待防抖切换的目标（v1.5.0）
        self._follow_since = 0.0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        drag = QWidget()
        drag.setFixedHeight(8)
        drag.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(drag)

        bar = QWidget()
        bar.setFixedHeight(66)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 6, 12, 6)
        bl.setSpacing(4)
        nav_bg = store.config("nav_bg", NAV_BG)
        nav_fg = store.config("nav_fg", NAV_FG)
        self.nav_btns = [
            NavButton(ICON_REPLY, "回复", on_click=self.open_reply, bg=nav_bg, fg=nav_fg,
                      width=112),
            NavButton(ICON_EDIT, "备注", on_click=self.open_note, bg=nav_bg, fg=nav_fg,
                      width=112),
            NavButton(ICON_SET, "设置", on_click=self.open_setting, bg=nav_bg, fg=nav_fg,
                      width=112),
            NavButton(ICON_CLOSE, "收起", danger=True, on_click=self.minimize_to_tray,
                      bg=nav_bg, fg=nav_fg, width=112),
        ]
        for b in self.nav_btns:
            bl.addWidget(b)
        root.addWidget(bar)
        root.addWidget(vline())

        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(12, 10, 12, 10)
        self.body_layout.setSpacing(8)
        self.body_scroll = scroll_area(body, 30)
        self.body_scroll.setStyleSheet(
            self.body_scroll.styleSheet() +
            "QScrollBar:vertical { background:transparent; width:6px; margin:0px; }")
        root.addWidget(self.body_scroll, 1)

        self.set_window_bg(store.config("bg_main", BG))
        self.reload_all()

        self.wx_timer = QTimer(self)
        self.wx_timer.setInterval(2500)
        self.wx_timer.timeout.connect(self.wx_tick)
        self.wx_timer.start()
        QTimer.singleShot(900, self.wx_tick)

        # 位置 / 高度跟随（间隔可在危险操作页调）
        self.dock_timer = QTimer(self)
        self.dock_timer.timeout.connect(self.dock_tick)
        self.apply_follow_interval()
        self.dock_timer.start()

        # 诊断心跳（1.3.3）：每分钟写一行到 助手日志.txt。程序要是突然消失，
        # 这份日志能说明它最后在干什么、跑了多久、内存多大——崩溃后看尾巴即可。
        self._diag = {"ticks": 0, "cost_ms": 0.0, "last": None, "slow": 0}
        self.beat_timer = QTimer(self)
        self.beat_timer.setInterval(60000)
        self.beat_timer.timeout.connect(self._beat)
        self.beat_timer.start()

        # 跟随前台窗口：微信被激活时本窗口浮到最上面（不抢焦点）
        self._topmost = False
        self.fg_timer = QTimer(self)
        self.fg_timer.setInterval(300)
        self.fg_timer.timeout.connect(self.watch_foreground)
        self.fg_timer.start()
        QTimer.singleShot(1200, self.activate_wx)

        # 灰标心跳：发出去的那条变灰 2.6 秒后由它刷回原色
        self.flash_timer = QTimer(self)
        self.flash_timer.setInterval(500)
        self.flash_timer.timeout.connect(self.flash_tick)
        self.flash_timer.start()

        # 快搜窗：设置里开着就启动时自动贴到微信底部（不抢焦点）
        if store.config("quick_show", "1") == "1" and store.config("quick_on", "1") == "1":
            QTimer.singleShot(1500, lambda: self.open_quick(focus=False))

    # ---------- 跟随活动窗口（v1.5.0）----------
    def follow_foreground(self, app):
        """前台是哪个聊天软件就跟哪个；非聊天软件（app=None）原地不动。
        候选要稳定停留 0.5 秒才切，快速 Alt+Tab 时窗口不会来回飞。"""
        if not app or app == wx_target():
            self._follow_pending = None
            return
        now = time.monotonic()
        if app != self._follow_pending:
            self._follow_pending = app
            self._follow_since = now
            return
        if now - self._follow_since < 0.5:
            return
        self._follow_pending = None
        apply_target(app)
        write_log("follow switch -> %s" % app)
        win = self.setting_win
        if win is not None:
            try:
                win.build_page()          # 设置页开着时同步目标选择与文案
            except Exception:
                pass
        self.wx_hwnd = WeChatLink.find_hwnd()
        self.force_wx_refresh()

    def follow_pick_target(self):
        """跟随兜底：当前目标没窗口（没开/收进托盘），别家哪个有窗口就切哪个。
        （前台实时跟随由 watch_foreground 负责；v1.5.0.4 起支持飞书，
        三方并存，从「二选一」改成遍历所有候选目标。）"""
        if store.config("wx_follow_active", "0") != "1":
            return False
        try:
            if WeChatLink.find_hwnd():
                return False
            other = None
            for app in TARGET_DEFS:
                if app == wx_target():
                    continue
                if WeChatLink.find_hwnd(target=app):
                    other = app
                    break
            if not other:
                return False
            apply_target(other)
            write_log("follow switch (fallback) -> %s" % other)
            win = self.setting_win
            if win is not None:
                try:
                    win.build_page()
                except Exception:
                    pass
            self.wx_hwnd = WeChatLink.find_hwnd()
            return True
        except Exception:
            return False

    # ---------- 前台跟随 ----------
    def watch_foreground(self):
        if win32gui is None:
            return
        try:
            fg = win32gui.GetForegroundWindow()
            me = int(self.winId())
        except Exception:
            return
        qw = self.quick_win
        qme = 0
        try:
            if qw is not None and qw.isVisible():
                qme = int(qw.winId())
        except Exception:
            qme = 0
        if not self.isVisible() and qme == 0:
            return                       # 两个窗口都不在（托盘里），不用跟

        # v1.5.0 跟随活动窗口：前台换到另一个聊天软件就跟过去（非聊天软件不动）
        if store.config("wx_follow_active", "0") == "1" and fg and fg != me and fg != qme:
            try:
                _, pid = win32process.GetWindowThreadProcessId(fg)
                self.follow_foreground(target_of_exe(_proc_exe(pid)))
            except Exception:
                pass

        if self.isVisible() and store.config("wx_top", "1") == "1":
            hwnd = getattr(self, "wx_hwnd", 0)
            if hwnd:
                exe = ""
                try:
                    _, pid = win32process.GetWindowThreadProcessId(fg)
                    exe = _proc_exe(pid) if pid else ""
                except Exception:
                    exe = ""
                # 点微信、点主界面、点快捷条，都让这两扇窗待在微信的上一层：
                # 不重叠的位置各自可见，谁点了也不会把另一边盖住
                if fg == me or fg == qme or exe in WeChatLink.proc_names():
                    self.raise_above(hwnd)
                    if qw is not None and qme:
                        try:
                            qw.keep_above(hwnd)
                        except Exception:
                            pass
                    return
        if fg != me and fg != qme:
            self.set_topmost(False)

    def raise_above(self, hwnd):
        """把本窗口排在微信窗口的上一层：不置顶、不抢焦点，微信在前台时也看得见"""
        keep_above(self, hwnd)

    def set_topmost(self, on):
        if getattr(self, "_topmost", False) == on or win32gui is None:
            return
        try:
            win32gui.SetWindowPos(int(self.winId()),
                                  win32con.HWND_TOPMOST if on else win32con.HWND_NOTOPMOST,
                                  0, 0, 0, 0,
                                  win32con.SWP_NOMOVE | win32con.SWP_NOSIZE
                                  | win32con.SWP_NOACTIVATE)
            self._topmost = on
        except Exception:
            pass

    def activate_wx(self, attempt=0):
        """启动时把微信提到前台，本窗口留在旁边可见，但不抢微信的输入焦点"""
        if win32gui is None:
            return
        hwnd = self.wx_hwnd or WeChatLink.find_hwnd()
        if not hwnd:
            return
        if win32gui.GetForegroundWindow() == hwnd or attempt >= 4:
            return
        if not self.force_foreground(hwnd):
            QTimer.singleShot(700, lambda: self.activate_wx(attempt + 1))

    def force_foreground(self, hwnd):
        try:
            import ctypes
            u32 = ctypes.windll.user32
            if not WeChatLink.restore_if_needed(hwnd):
                return False
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None)
            tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
            u32.AttachThreadInput(tid_me, tid_fg, True)
            u32.SetForegroundWindow(hwnd)
            u32.AttachThreadInput(tid_me, tid_fg, False)
            if u32.GetForegroundWindow() == hwnd:
                return True
            # 还是不行就模拟一次 Alt，让系统放开前台锁
            u32.keybd_event(0x12, 0, 0, 0)
            u32.keybd_event(0x12, 0, 2, 0)
            u32.SetForegroundWindow(hwnd)
            u32.SwitchToThisWindow(hwnd, True)
            return u32.GetForegroundWindow() == hwnd
        except Exception:
            return False

    # ---------- 微信对接 ----------
    def follow_wx_visibility(self):
        """目标最小化 / 点 × 收进托盘 / 被彻底隐藏时，本窗和快捷条一起跟着收
        起来；目标重新出来后再放回原位。用户自己点 × 关掉的快捷条不会因此重新
        弹出来。三种「不见」要分开待：
        最小化（窗口在但 iconic）→ 跟着收；
        收进托盘（进程活着、主窗没了或隐藏）→ 跟着收（1.3.1 新增）；
        真退出（进程没了）→ 必须留在桌面上，否则用户找不到入口。"""
        hwnd = WeChatLink.find_hwnd()
        self.wx_hwnd = hwnd
        if hwnd:
            self._seen_target = True       # 本次运行见过目标可用的样子
            self._wake_override = False    # 目标回来了：手动唤醒豁免到此为止
        if not hwnd:
            override = getattr(self, "_wake_override", False)
            alive = WeChatLink.target_alive()
            if not override and alive and getattr(self, "_seen_target", False):
                # 见过目标可用，现在进程活着但主窗收进托盘 / 停在登录页
                # （钉钉、微信点 × 关闭都是这种）：跟着收起来，和最小化同一待遇
                if self.isVisible():
                    self.hid_by_wx = True
                    self.hide()
                qw = getattr(self, "quick_win", None)
                if qw is not None and qw.isVisible():
                    qw.hid_by_wx = True
                    qw.hide()
                return
            # 目标压根没在运行（没打开、退出了、崩了），或用户刚手动唤出过：
            # 保持显示。这种时候绝不能把自己藏起来，否则就成了
            # 「进程还在、界面看不到」，用户只能去任务管理器杀
            if getattr(self, "hid_by_wx", False):
                self.hid_by_wx = False
                try:
                    self.show()
                except Exception:
                    pass
                self.sync_quickbar_main()
                qw = getattr(self, "quick_win", None)
                if qw is not None:
                    qw.hid_by_wx = False
                    if store.config("quick_on", "1") == "1":
                        try:
                            qw.show()
                        except Exception:
                            pass
            if alive:
                self.set_wx_status(self.cur_friend, 0,
                                   "%s正在托盘里运行，点开托盘图标它一出来助手就会自动贴过去"
                                   % target_def()["label"])
            else:
                self.set_wx_status(self.cur_friend, 0, "没找到%s窗口，请先打开%s" % (
                    target_def()["label"], target_def()["label"]))
            return
        shown = False
        if win32gui is not None:
            try:
                shown = bool(win32gui.IsWindowVisible(hwnd)) and not win32gui.IsIconic(hwnd)
            except Exception:
                shown = False
        if not shown:
            if self.isVisible():
                self.hid_by_wx = True
                self.hide()
            qw = getattr(self, "quick_win", None)
            if qw is not None and qw.isVisible():
                qw.hid_by_wx = True
                qw.hide()
            return
        if not getattr(self, "hid_by_wx", False):
            if not self.isVisible():
                # 主面板被用户收起（快捷条是唯一入口）：微信回来时只把快捷条放回原位，
                # 主面板保持隐藏（1.4.0.0）
                qw = getattr(self, "quick_win", None)
                if qw is not None and getattr(qw, "hid_by_wx", False):
                    qw.hid_by_wx = False
                    if store.config("quick_on", "1") == "1":
                        try:
                            qw.show()
                        except Exception:
                            pass
                        try:
                            rect = WeChatLink.rect_of(hwnd)
                            if rect:
                                ratio = self.screen().devicePixelRatio() or 1.0
                                qw.dock(rect, ratio)
                        except Exception:
                            pass
            return
        self.hid_by_wx = False
        self.show()
        self.sync_quickbar_main()
        rect = WeChatLink.rect_of(hwnd)
        if rect:
            try:
                self.dock_to_wx(rect)
            except Exception:
                pass
        try:
            self.keep_above(hwnd)
        except Exception:
            pass
        qw = getattr(self, "quick_win", None)
        if qw is not None and getattr(qw, "hid_by_wx", False):
            qw.hid_by_wx = False
            if store.config("quick_on", "1") == "1":
                qw.show()
                if rect:
                    try:
                        ratio = self.screen().devicePixelRatio() or 1.0
                    except Exception:
                        ratio = 1.0
                    try:
                        qw.dock(rect, ratio)
                    except Exception:
                        pass

    def wx_tick(self):
        t0 = time.monotonic()
        self.follow_pick_target()          # v1.5：当前目标没窗口时切另一半
        self.follow_wx_visibility()
        if not self.isVisible():
            return
        hwnd = WeChatLink.find_hwnd()
        self.wx_hwnd = hwnd
        if not hwnd:
            if WeChatLink.target_alive():
                self.set_wx_status("", 0,
                                   "%s正在托盘里运行，点开托盘图标即可" % target_def()["label"])
            else:
                self.set_wx_status("", 0, "没找到%s窗口，请先打开%s" % (
                    target_def()["label"], target_def()["label"]))
            self._diag_note((time.monotonic() - t0) * 1000, "")
            return
        editing = self.friend_box is not None and self.friend_box.hasFocus()
        name = WeChatLink.current_friend(hwnd)
        if name and name != self.cur_friend and not editing:
            self.cur_friend = name
            self.reload_all()
        self.set_wx_status(name or self.cur_friend, hwnd, "已连接" if name else "窗口已连接")
        self._diag_note((time.monotonic() - t0) * 1000, name)

    def _diag_note(self, cost_ms, name):
        """轮询耗时记账（1.3.3）：只有慢调用和好友切换才落日志，平时不刷屏"""
        d = getattr(self, "_diag", None)
        if d is None:
            return
        d["ticks"] += 1
        d["cost_ms"] += cost_ms
        if cost_ms > 800:
            d["slow"] += 1
            write_log("slow wx_tick %.0fms friend=%r hwnd=%s"
                      % (cost_ms, name or "", getattr(self, "wx_hwnd", 0)))
        if name != d.get("last"):
            d["last"] = name
            write_log("friend change -> %r hwnd=%s target=%s"
                      % (name or "", getattr(self, "wx_hwnd", 0), wx_target()))

    def _beat(self):
        """每分钟心跳（1.3.3）：内存、轮询次数与平均耗时、当前窗口与好友"""
        d = getattr(self, "_diag", None)
        if d is None:
            return
        mem = "?"
        try:
            class _PMC(ctypes.Structure):
                _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(pmc)
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(),
                                       ctypes.byref(pmc), pmc.cb)
            mem = "%.0fMB" % (pmc.WorkingSetSize / 1048576.0)
        except Exception:
            pass
        avg = (d["cost_ms"] / d["ticks"]) if d["ticks"] else 0.0
        write_log("beat mem=%s tick=%d avg=%.1fms slow=%d vis=%s friend=%r hwnd=%s"
                  % (mem, d["ticks"], avg, d["slow"], self.isVisible(),
                     getattr(self, "cur_friend", ""), getattr(self, "wx_hwnd", 0)))
        d["ticks"] = 0
        d["cost_ms"] = 0.0
        d["slow"] = 0

    def apply_follow_interval(self):
        try:
            ms = int(float(store.config("wx_follow_ms", "400") or 400))
        except ValueError:
            ms = 400
        ms = max(100, min(ms, 3000))
        self.dock_timer.setInterval(ms)

    def check_wake(self):
        """用户又点了一次图标：把藏在微信后面 / 跟着微信躲起来的主窗和快捷条叫回来"""
        try:
            p = wake_path()
            if not os.path.exists(p):
                return
            os.remove(p)
        except Exception:
            return
        self.hid_by_wx = False
        self._wake_override = True     # 用户手动唤出：目标在托盘里也别马上又把它藏回去
        try:
            self.show()
            self.raise_()
        except Exception:
            pass
        self.sync_quickbar_main()
        qw = getattr(self, "quick_win", None)
        if qw is not None and store.config("quick_on", "1") == "1":
            qw.hid_by_wx = False
            try:
                qw.show()
            except Exception:
                pass

    def dock_tick(self):
        self.check_wake()
        self.follow_wx_visibility()
        if store.config("wx_dock", "1") != "1":
            return
        if QApplication.mouseButtons() != Qt.NoButton:
            return
        hwnd = WeChatLink.find_hwnd()
        self.wx_hwnd = hwnd
        if not hwnd:
            return
        rect = WeChatLink.rect_of(hwnd)
        if rect:
            if self.isVisible():
                self.dock_to_wx(rect)      # 主面板隐藏时只贴快捷条，主面板不动
            qw = getattr(self, "quick_win", None)
            if qw is not None and qw.isVisible():
                try:
                    ratio = self.screen().devicePixelRatio() or 1.0
                except Exception:
                    ratio = 1.0
                qw.dock(rect, ratio)

    def dock_to_wx(self, rect):
        try:
            ratio = self.screen().devicePixelRatio() or 1.0
        except Exception:
            ratio = 1.0
        left, top, right = rect[0] / ratio, rect[1] / ratio, rect[2] / ratio
        side = store.config("wx_dock_side", "left")
        try:
            gap = int(float(store.config("wx_dock_gap", "10") or 10))
        except ValueError:
            gap = 10
        scr = QApplication.primaryScreen().availableGeometry()
        my_w = self.width()
        my_h = self.height()
        if store.config("wx_fit_h", "1") == "1":
            my_h = max(620, min(int((rect[3] - rect[1]) / ratio), scr.height()))
        if side == "left":
            x = left - my_w - gap
            if x < scr.left():
                x = right + gap
        else:
            x = right + gap
            if x + my_w > scr.right():
                x = left - my_w - gap
        x = max(scr.left(), min(x, scr.right() - my_w))
        y = max(scr.top(), min(int(top), scr.bottom() - my_h))
        if my_h != self.height():
            self.resize(my_w, my_h)
        if abs(self.x() - x) > 1 or abs(self.y() - y) > 1:
            self.move(int(x), int(y))

    def set_wx_status(self, name, hwnd, state):
        win = self.setting_win
        if win is not None:
            win.set_wx_status(name, hwnd, state)

    def force_wx_refresh(self):
        QTimer.singleShot(80, self.wx_tick)

    # ---------- 数据加载 ----------
    def reload_all(self):
        cats = store.categories()
        if self.current_cat not in [c[0] for c in cats]:
            self.current_cat = cats[0][0] if cats else None
        self.fill_body()

    def fill_body(self):
        bl = self.body_layout
        while bl.count():
            item = bl.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.friend_box = None
        self.public_box = None

        bl.addWidget(self.make_friend_card())
        bl.addWidget(self.make_note_card("friend"))
        if store.config("show_public", "1") == "1":
            bl.addWidget(self.make_note_card("public"))
        bl.addWidget(self.make_cat_card())
        sa = self.make_script_area()
        sa.setMinimumHeight(170)
        bl.addWidget(sa, 1)

    def apply_ui_settings(self):
        nav_bg = store.config("nav_bg", NAV_BG)
        nav_fg = store.config("nav_fg", NAV_FG)
        for b in self.nav_btns:
            b.set_bg(nav_bg)
            b.set_fg(nav_fg)
        self.set_window_bg(store.config("bg_main", BG))
        for win in (self.reply_win, self.note_win, self.setting_win):
            if win is not None:
                win.apply_style_settings()
        if self.quick_win is not None:
            self.quick_win.apply_style()
        self.fill_body()

    def make_friend_card(self):
        fam = store.config("friend_name_font", FONT) or FONT
        try:
            size = float(store.config("friend_name_size", "19") or 19)
        except ValueError:
            size = 19.0
        fg = store.config("friend_name_fg", TEXT) or TEXT
        bg = store.config("friend_card_bg", CARD) or CARD
        h = max(52, min(110, int(float(store.config("friend_card_h", "64") or 64))))

        inner = QWidget()
        inner.setFixedHeight(h - 24)
        g = QGridLayout(inner)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)

        name = label(getattr(self, "cur_friend", FRIEND_NAME), size, "600", fg)
        name.setStyleSheet(label_qss(fam, size, "600", fg))
        name.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        g.addWidget(name, 0, 0)
        return white_card(inner, margins=(14, 12, 14, 12), fixed_height=h, bg=bg)

    def make_note_card(self, key):
        title = "好友备注" if key == "friend" else "公共备注"
        hint = ("例如：称呼「宝宝」，喜欢川菜，周六下午有空" if key == "friend"
                else "所有好友都能看到，例如营业时间、取车地址")
        handle = (getattr(self, "cur_friend", FRIEND_NAME) if key == "friend"
                  else PUBLIC_HANDLE)
        text = store.note_content(handle)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label(title, 12, "700", "#5C5C5C"))
        key_size = "note_size" if key == "friend" else "public_size"
        size = max(90, min(340, int(float(store.config(key_size, "150") or 150))))
        box = note_box(hint, size)
        box.setPlainText(text)
        box.textChanged.connect(lambda t=text, h=handle, b=box: self.on_note_changed(h, b))
        # 编辑框吃掉卡片里剩下的全部高度，四周只留卡片本身的内边距
        box.setMinimumHeight(size)
        box.setMaximumHeight(16777215)
        lay.addWidget(box, 1)
        if key == "friend":
            self.friend_box = box
        else:
            self.public_box = box
        card_h = size + 36                      # 标题 24 + 间距 4 + 上下内边距 8
        return white_card(inner, margins=(10, 4, 10, 4), fixed_height=card_h)

    def on_note_changed(self, handle, box):
        store.save_note_any(handle, box.toPlainText())

    def make_cat_card(self):
        cats = store.categories()
        rows = self._chip_rows([c[1] for c in cats])

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label("分类", 12, "700", "#5C5C5C"))
        head.addStretch(1)
        head.addWidget(label(f"共 {len(cats)} 个", 10, "normal", PLACEHOLDER))
        lay.addLayout(head)

        grid = QWidget()
        flow = FlowLayout(grid, spacing=6)
        for cid, name, color in cats:
            flow.addWidget(Chip(name, cid, cid == self.current_cat, self.select_cat,
                                cat_color(color)))

        card_bg = store.config("cat_card_bg", CARD) or CARD
        if rows <= 2:
            lay.addWidget(grid)
            return white_card(inner, margins=(12, 9, 12, 10), bg=card_bg)

        sc = scroll_area(grid, 24)
        sc.setFixedHeight(70)
        lay.addWidget(sc)
        lay.addStretch(1)
        return white_card(inner, margins=(12, 9, 12, 10), fixed_height=116, bg=card_bg)

    @staticmethod
    def _chip_rows(names, avail=452):
        fm = QFontMetrics(qt_font(FONT, 11))
        used, rows = 0, 1
        for name in names:
            w = fm.horizontalAdvance(name) + 22
            if used == 0:
                used = w
            elif used + 6 + w <= avail:
                used += 6 + w
            else:
                rows += 1
                used = w
        return rows

    def make_script_area(self):
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        self.script_lay = QVBoxLayout(host)
        self.script_lay.setContentsMargins(0, 0, 0, 0)
        self.script_lay.setSpacing(8)
        self.script_scroll = scroll_area(host, 30)
        self.fill_scripts()
        return self.script_scroll

    def fill_scripts(self):
        layer = getattr(self, "tip_layer", None)
        if layer is not None:
            layer.hide_tip()
        while self.script_lay.count():
            item = self.script_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cards = {}

        if not self.current_cat:
            self.script_lay.addWidget(label("先在回复窗口新建一个分类", 11.5, "normal", PLACEHOLDER))
            self.script_lay.addStretch(1)
            return

        for r in store.scripts(self.current_cat):
            card = ScriptCard(
                r["编号"], r["内容"].replace("\n", " "), False,
                bool(store.attachment_count(r["编号"])),
                self.send_script, raw=r["内容"], on_double=self.send_script)
            self.cards[r["编号"]] = card
            self.script_lay.addWidget(card)
        self.script_lay.addStretch(1)

    def mark_sent(self, sid):
        self.flash_card(sid)

    def mark_sent_force(self, sid):
        self.flash_card(sid)
        self.remember_sent(sid)

    def flash_card(self, sid):
        """把刚发出去的那条短暂变灰，2.6 秒后自己恢复"""
        for card in list(self.cards.values()):
            if card.sid == sid:
                card.flash()
        qw = getattr(self, "quick_win", None)
        if qw is not None:
            qw.flash(sid)

    def flash_tick(self):
        """500ms 心跳：把过期的发灰标记刷回原色"""
        for card in list(self.cards.values()):
            try:
                if getattr(card, "_flash_until", 0.0) and not card.flash_active():
                    card._flash_until = 0.0
                    card.update()
            except RuntimeError:
                pass
        qw = getattr(self, "quick_win", None)
        if qw is not None:
            qw.flash_tick()

    def remember_sent(self, sid):
        """记下最近发过的话术，快搜窗没输入时优先列它们"""
        try:
            raw = store.config("quick_recent", "") or ""
            ids = [x for x in raw.split(",") if x.strip()]
            ids = [x for x in ids if x != str(sid)]
            ids.insert(0, str(sid))
            store.set_config("quick_recent", ",".join(ids[:6]))
        except Exception:
            pass

    def toast(self, text, ok=True):
        """窗口底部浮一条短提示，1.6 秒后自动消失"""
        lab = getattr(self, "_toast_lab", None)
        if lab is None:
            lab = QLabel(self)
            lab.setAlignment(Qt.AlignCenter)
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            lab.setWordWrap(False)
            self._toast_lab = lab
        color = GREEN_DARK if ok else RED
        lab.setStyleSheet(
            f"QLabel {{ background:#FFFFFF; border:1px solid {color}; border-radius:8px;"
            f" color:{color}; {qss_font(12, '600', color)} padding:6px 14px; }}")
        lab.setText(text)
        lab.adjustSize()
        wid = min(self.width() - 32, max(140, lab.width()))
        lab.setFixedWidth(wid)
        lab.adjustSize()
        lab.setGeometry((self.width() - lab.width()) // 2,
                        self.height() - 96, lab.width(), lab.height())
        lab.show()
        lab.raise_()
        QTimer.singleShot(1600, lab.hide)
        qw = getattr(self, "quick_win", None)
        if qw is not None and qw.isVisible():
            qw.show_hint(text, ok)

    def send_script(self, sid):
        """双击话术：把正文发到微信当前聊天，话术带图片/文件就一起发"""
        now = time.time()
        if now - self._send_guard.get(sid, 0) < 1.0:
            return                      # 双击时两下点击只认一次，别发两遍
        self._send_guard[sid] = now
        if store.config("wx_send_on", "1") != "1":
            self.mark_sent(sid)
            return
        if uia is None or win32clipboard is None:
            self.toast("缺 pywin32 / uiautomation，装好再发", False)
            return
        hwnd = getattr(self, "wx_hwnd", 0) or WeChatLink.find_hwnd()
        if not hwnd:
            write_log("send: 没找到窗口 target=%s" % wx_target())
            self.toast("没找到%s窗口" % target_def()["label"], False)
            return
        self.wx_hwnd = hwnd
        root = WeChatSender.root(hwnd)
        if root is None:
            write_log("send: 读不到窗口根节点 hwnd=%s" % hwnd)
            self.toast("读不到微信窗口", False)
            return
        field, draft = WeChatSender.draft(root)
        if field is None:
            # 主窗里搜不到（4.1 等版本）：把微信所有窗口翻一遍再试
            field, alt = WeChatSender.input_field_any()
            if field is not None:
                self.wx_hwnd = alt or hwnd
                root = WeChatSender.root(self.wx_hwnd) or root
                try:
                    draft = field.GetValuePattern().Value or ""
                except Exception:
                    draft = ""
        if field is None and WxGate.ensure(hwnd):
            # 微信 4.x 界面树可能没物化（Qt 空壳）：热激活后再试一遍
            root = WeChatSender.root(hwnd) or root
            field, draft = WeChatSender.draft(root)
            if field is None:
                field, alt = WeChatSender.input_field_any()
                if field is not None:
                    self.wx_hwnd = alt or hwnd
                    root = WeChatSender.root(self.wx_hwnd) or root
                    try:
                        draft = field.GetValuePattern().Value or ""
                    except Exception:
                        draft = ""
        if field is None:
            write_log("send: 没找到输入框 hwnd=%s target=%s gate=%r"
                      % (hwnd, wx_target(), WxGate.note()))
            self.toast("没找到聊天输入框：先把%s窗口点出来、切到任意聊天，再双击话术"
                       % target_def()["label"], False)
            return
        if draft.strip():
            self.toast("%s输入框里还有字，先清空再发" % target_def()["label"], False)
            return

        steps = []
        text = store.script_content(sid)
        if text.strip():
            steps.append(("text", text))
        if store.config("wx_send_attach", "1") == "1":
            files = [a["路径"] for a in store.attachments(sid)
                     if a["路径"] and os.path.exists(a["路径"])]
            if files:
                steps.append(("files", files))
        if not steps:
            self.toast("这条话术是空的", False)
            return

        self.activate_wx()
        write_log("send start target=%s hwnd=%s friend=%r steps=%d"
                  % (wx_target(), hwnd, getattr(self, "cur_friend", ""), len(steps)))
        self._run_send(root, field, steps, sid)

    def _run_send(self, root, field, steps, sid):
        """按步骤粘贴 → 发送。
        粘之前先确认微信真的在前台（不然 Ctrl+V 会粘到助手窗口，什么都发不出去）；
        发送时按钮点不动就依次退 Enter、Ctrl+Enter，直到输入框清空为止。
        1.3.9.3：正文与附件分成两段发——先发文字，确认发出后再单独发图片/文件。
        不然钉钉（Chromium 富文本）会把图片当成内联图片插进文字流里。"""
        t_steps = [s for s in steps if s[0] == "text"]
        f_steps = [s for s in steps if s[0] == "files"]
        if t_steps and f_steps:
            segs = [t_steps, f_steps]
        else:
            segs = [list(steps)]
        seg_i = {"i": 0}
        queue = list(segs[0])
        state = {"fg_tries": 0}

        def field_left():
            if wx_target() == TARGET_FEISHU:
                # 飞书读不到文字，只能看发送按钮亮没亮
                return "" if WeChatSender.field_empty(root) else "\u200b"
            try:
                return (field.GetValuePattern().Value or "").strip()
            except Exception:
                return ""

        def clean_leftover_blank(done):
            """附件用回车发送后，钉钉有时会在主输入框里留下一个换行（v1.3.9.5）。
            只在「输入框里只有空白/换行」时清掉；有正文字（可能是用户刚打的）
            绝不碰。尽量只发键盘键，焦点不在时才点一下输入框；清完回调 done。"""
            try:
                txt = field.GetValuePattern().Value or ""
            except Exception:
                done()
                return
            if not txt or txt.strip():
                done()             # 本来就干净，或里面是正经内容：不动
                return
            try:
                uia.SendKeys("{Ctrl}a", waitTime=0.1)
                uia.SendKeys("{Delete}", waitTime=0.2)
            except Exception:
                pass

            def after(tries):
                try:
                    left = field.GetValuePattern().Value or ""
                except Exception:
                    left = ""
                if not left or left.strip():
                    write_log("send: 清掉附件回车留下的空白 sid=%s" % sid)
                    done()
                    return
                if tries == 0:
                    # 键盘没清掉：可能焦点不在输入框，点一下再试最后一次
                    try:
                        WeChatSender.click_center(field)
                        field.SetFocus()
                    except Exception:
                        pass
                    try:
                        uia.SendKeys("{Ctrl}a", waitTime=0.1)
                        uia.SendKeys("{Delete}", waitTime=0.2)
                    except Exception:
                        pass
                    QTimer.singleShot(220, lambda: after(1))
                else:
                    write_log("send: 附件回车留下的空白没清掉 sid=%s" % sid)
                    done()

            QTimer.singleShot(200, lambda: after(0))

        def mark(how):
            """一段发送完成：还有下一段就接着发，全部发完才收尾提示"""
            write_log("send ok via %s sid=%s seg=%d/%d"
                      % (how, sid, seg_i["i"] + 1, len(segs)))
            seg_i["i"] += 1
            if seg_i["i"] < len(segs):
                step["i"] = 0
                step["how"] = None
                queue[:] = list(segs[seg_i["i"]])
                QTimer.singleShot(300, tick)     # 给输入框一点清空时间
                return
            self.mark_sent_force(sid)
            if how in ("发送按钮", "直接发送"):
                self.toast("已发送给 " + (getattr(self, "cur_friend", "") or "当前好友"))
            else:
                self.toast("用%s发送了，请瞄一眼%s" % (how, target_def()["label"]))

        def give_up():
            write_log("send fail: 输入框仍有内容 sid=%s method=%s"
                      % (sid, store.config("wx_send_method", "auto")))
            self.toast("没发出去：%s输入框还在，去 设置 → 常规参数 换一种发送方式试试"
                       % target_def()["label"], False)

        # 发送动作按设置里的「发送方式」自选，每种都留一次兜底
        method = (store.config("wx_send_method", "auto") or "auto").strip()
        seq = send_plan(method)
        # 附件段的动作（v1.3.9.5）：跟用户设置走——
        # 自动 / 回车 / Ctrl+回车：只用键盘补一个回车，不移动鼠标点屏幕。
        #   Ctrl+回车只对文本消息有效，附件（钉钉浮层/微信待发文件）的
        #   标准发送键就是普通回车；
        # 只有明确选了「按钮」才去点钉钉浮层的「直接发送」或主发送按钮。
        if method == "btn":
            file_acts = ["btn", "enter"]
        else:
            file_acts = ["enter", "ctrl"]
        step = {"i": 0, "how": None}
        name_of = {"btn": "发送按钮", "enter": "回车", "ctrl": "Ctrl+回车"}

        def do_action(act):
            if act == "btn":
                btn = WeChatSender.send_button(root)
                if btn is not None:
                    if wx_target() == TARGET_FEISHU:
                        # 飞书按钮是网页绘制的，没有 Invoke 模式，只能点坐标
                        if not WeChatSender.field_empty(root):
                            WeChatSender.click_center(btn)
                        return
                    try:
                        if btn.IsEnabled:
                            btn.Click()
                    except Exception:
                        pass
                return
            try:
                if act == "enter":
                    uia.SendKeys("{Enter}", waitTime=0.2)
                else:
                    uia.SendKeys("{Ctrl}{Enter}", waitTime=0.2)
            except Exception:
                pass

        def send_step():
            # 最后一道防线（v1.3.9.2）：输入框里出现 file:/// 说明附件被粘成了
            # 路径文本（钉钉/Chromium 偶发）。宁可停下，也绝不把路径发给对方。
            if looks_like_path(field_text()):
                write_log("send: 拦下路径文本，不发送 sid=%s" % sid)
                clear_field()
                self.toast("附件没粘成附件（差点把路径发出去），已拦住；请重试或手动 Ctrl+V", False)
                return
            if not field_left():
                if all(k == "files" for k, _ in segs[seg_i["i"]]):
                    # 附件段（v1.3.9.4）：文件/图片不占输入框文字，
                    # 钉钉会弹「发送给 XXX」浮层，里面有「直接发送」
                    send_files_step()
                    return
                if step["i"] == 0:
                    write_log("send: 粘贴后输入框仍为空 sid=%s" % sid)
                    self.toast("粘到%s输入框没成功，检查%s是否在前台"
                               % (target_def()["label"], target_def()["label"]), False)
                else:
                    mark(name_of[step["how"] or seq[step["i"] - 1]])
                return
            if step["i"] >= len(seq):
                give_up()
                return
            act = seq[step["i"]]
            step["i"] += 1
            step["how"] = act
            do_action(act)
            QTimer.singleShot(700, send_step)

        def files_pending():
            """还有没有没发出去的附件：钉钉浮层的「直接发送」还在，
            或主发送按钮仍然可用（微信/钉钉有待发内容时按钮才亮）"""
            try:
                if WeChatSender.file_send_button(root) is not None:
                    return True
            except Exception:
                pass
            btn = WeChatSender.send_button(root)
            if wx_target() == TARGET_FEISHU:
                return bool(btn is not None and not WeChatSender.field_empty(root))
            try:
                return bool(btn is not None and btn.IsEnabled)
            except Exception:
                return False

        def send_files_step():
            """附件段发送（v1.3.9.5）：
            1) 自动 / 回车 / Ctrl+回车：只补一个回车（附件的标准发送键），
               不移动鼠标点屏幕；Ctrl+回车只对文本消息有效；
            2) 只有发送方式选「按钮」才去点钉钉浮层的「直接发送」/主按钮；
            3) 每次动作后 1.1 秒检查附件还在不在；全试完仍未发出就提示手动。"""
            if method == "btn":
                fb = WeChatSender.file_send_button(root)
                if fb is not None:
                    clicked = False
                    try:
                        if fb.IsEnabled:
                            fb.Click()
                            clicked = True
                    except Exception:
                        clicked = False
                    if not clicked and fb.IsEnabled:
                        # 自绘/Chromium 按钮没有 Invoke 时，直接点坐标
                        clicked = WeChatSender.click_center(fb)
                    if clicked:
                        write_log("send: 点钉钉「直接发送」 sid=%s" % sid)
                        QTimer.singleShot(1100, finish_files)
                    elif step["i"] < 2:
                        # 按钮可能还在上传中、没亮：等一会儿再看
                        step["i"] += 1
                        QTimer.singleShot(700, send_files_step)
                    else:
                        write_log("send: 「直接发送」一直不可用 sid=%s" % sid)
                        self.toast("附件可能没发出去，请手动点一下「直接发送」", False)
                    return
            # 附件动作按过之后（step>0）：先清掉附件回车可能留下的换行，
            # 再判断附件到底发出去没有——不然残留的换行会让某些版本的
            # 发送按钮“亮着”，被误判成附件还没发出（v1.3.9.5）
            def after_clean():
                if not files_pending():
                    mark(name_of.get(step["how"] or "btn", "发送按钮"))
                    return
                if step["i"] < len(file_acts):
                    act = file_acts[step["i"]]
                    step["i"] += 1
                    step["how"] = act
                    do_action(act)
                    QTimer.singleShot(1100, send_step)
                    return
                write_log("send: 附件段动作全试过仍未发出 sid=%s method=%s" % (sid, method))
                self.toast("附件可能没发出去，请手动点一下发送", False)

            clean_leftover_blank(after_clean) if step["i"] > 0 else after_clean()
            return

        def finish_files(tries=0):
            """点完钉钉「直接发送」后确认浮层是否消失（大文件可能要 1~2 秒，最多等 3 轮）"""
            try:
                still = WeChatSender.file_send_button(root)
            except Exception:
                still = None
            if still is None:
                mark("直接发送")
                return
            if tries < 2:
                QTimer.singleShot(900, lambda: finish_files(tries + 1))
                return
            write_log("send: 点「直接发送」后浮层仍在 sid=%s" % sid)
            self.toast("附件可能没发出去，请手动点一下「直接发送」", False)

        # 确认微信在前台再粘贴，最多试 6 次
        def field_text():
            if wx_target() == TARGET_FEISHU:
                return ""            # 飞书读不到字，路径文本检查对它不适用
            try:
                return field.GetValuePattern().Value or ""
            except Exception:
                return ""

        def looks_like_path(txt):
            """附件粘贴失败时，输入框里会出现一串 file:/// 路径文本
            （钉钉/Chromium 偶发把 CF_HDROP 当纯文本粘）。只在出现 file:// 时
            认定，避免话术正文本身带盘符路径时被误判。"""
            return "file://" in (txt or "").lower()

        def clear_field():
            """清空输入框：全选 + 删除（粘贴前已确认过草稿为空，清的是我们自己的内容）"""
            try:
                WeChatSender.click_center(field)
                field.SetFocus()
            except Exception:
                pass
            try:
                uia.SendKeys("{Ctrl}a", waitTime=0.1)
                uia.SendKeys("{Delete}", waitTime=0.1)
            except Exception:
                pass

        def paste_files_again(payload, attempt, next_tick):
            WeChatSender.clip_files(payload)
            QTimer.singleShot(120, lambda: (
                WeChatSender.paste(),
                QTimer.singleShot(1100, lambda: check_files(payload, attempt, next_tick))))

        def repaste(payload, attempt, next_tick):
            """清空后重粘（v1.3.9.3）：正文已作为单独一条发出，附件段只需重粘文件"""
            paste_files_again(payload, attempt, next_tick)

        def check_files(payload, attempt, next_tick):
            """附件粘完后的落地检查（attempt=已粘次数，首次为 1）。
            变成 file:/// 路径文本就清空重粘，最多再试 2 次；仍不行就把文件
            留在剪贴板、提示手动 Ctrl+V，绝不发送路径文本。"""
            if not looks_like_path(field_text()):
                next_tick()
                return
            write_log("send: 附件被粘成路径文本 attempt=%d sid=%s" % (attempt, sid))
            if attempt >= 3:
                clear_field()
                WeChatSender.clip_files(payload)
                self.toast("附件没粘进聊天窗：文件已放进剪贴板，请手动 Ctrl+V 粘贴一次", False)
                return
            clear_field()
            QTimer.singleShot(200, lambda: repaste(payload, attempt + 1, next_tick))

        def paste_when_front(kind, payload, next_tick):
            hwnd = getattr(self, "wx_hwnd", 0)
            front = False
            try:
                front = bool(hwnd) and win32gui.GetForegroundWindow() == hwnd
            except Exception:
                front = False
            if not front:
                if state["fg_tries"] >= 6:
                    self.toast("%s没切到前台，先点一下%s窗口再双击话术"
                               % (target_def()["label"], target_def()["label"]), False)
                    return
                state["fg_tries"] += 1
                self.force_foreground(hwnd)
                QTimer.singleShot(320, lambda: paste_when_front(kind, payload, next_tick))
                return
            state["fg_tries"] = 0
            try:
                WeChatSender.click_center(field)
            except Exception:
                pass
            try:
                field.SetFocus()
            except Exception:
                pass
            if kind == "text":
                WeChatSender.clip_text(payload)
                delay = 380
                after = next_tick
            else:
                # 钉钉生成文件卡片比微信慢：多等一会儿，再走路径文本检查
                WeChatSender.clip_files(payload)
                delay = 1000
                after = lambda: check_files(payload, 1, next_tick)
            QTimer.singleShot(140, lambda: (WeChatSender.paste(),
                                            QTimer.singleShot(delay, after)))

        def tick():
            if not queue:
                send_step()
                return
            kind, payload = queue.pop(0)
            paste_when_front(kind, payload, tick)

        tick()

    def select_cat(self, cid):
        if self.current_cat == cid:
            return
        self.current_cat = cid
        self.fill_body()

    # ---------- 窗口 ----------
    def sync_quickbar_main(self):
        """把快捷条右上角的主面板按钮/关闭状态与主窗可见性对齐"""
        qw = getattr(self, "quick_win", None)
        if qw is not None:
            try:
                qw.sync_main_hidden()
            except RuntimeError:
                pass

    def toggle_main_hidden(self):
        """快捷条右上角中间那个按钮：显示/隐藏主面板（1.4.0.0 加入；
        v1.4.3.2 起两窗都收起也安全，托盘随时能叫回来）"""
        if self.isVisible():
            self.hide()
            write_log("main panel hidden from quickbar")
        else:
            self.show()
            self.raise_()
            write_log("main panel shown from quickbar")
            self.force_wx_refresh()      # 微信可能已经动过，马上贴回去
        self.sync_quickbar_main()
        qw = getattr(self, "quick_win", None)
        if qw is not None and qw.isVisible() and qw._expanded:
            qw.show_hint("主面板已隐藏，再点一次中间的按钮唤回" if not self.isVisible()
                         else "主面板已显示", ok=True)

    # ---------- 托盘常驻（v1.4.3）----------
    def minimize_to_tray(self, notify=True):
        """「收起」= 最小化到托盘：主面板和快捷条都藏起来，进程继续跑，
        托盘图标常驻，右键菜单可打开设置或真正退出。"""
        qw = getattr(self, "quick_win", None)
        self._tray_quick = bool(qw is not None and qw.isVisible())
        if self._tray_quick:
            try:
                qw.hide()
            except RuntimeError:
                pass
        self.hide()
        self.hid_by_wx = False          # 主动收起，不算被目标藏起来
        self._wake_override = True      # 目标还开着也别马上把我们弹回来
        write_log("minimized to tray")
        tr = getattr(self, "tray", None)
        if notify and tr is not None:
            tr.notify("已收进托盘：单击图标显示，右键可打开设置或退出。"
                      "若任务栏右下角看不到图标，点那边的 ∧ 展开可见。")

    def show_from_tray(self):
        """从托盘唤回：主面板回来，收进托盘前开着的快捷条也一并还原"""
        self.hid_by_wx = False
        self._wake_override = True
        try:
            self.show()
            self.raise_()
        except Exception:
            pass
        self.sync_quickbar_main()
        try:
            self.force_wx_refresh()
        except Exception:
            pass
        if getattr(self, "_tray_quick", False):
            try:
                self.open_quick(focus=False)
            except Exception:
                pass
        write_log("restored from tray")

    def open_settings_from_tray(self):
        self.show_from_tray()
        self.open_setting()

    def show_quick_now(self):
        """设置页「现在显示它」：总开关关着也先把开关拨开再显示（1.3.9.7 修）
        以前这里直接调 open_quick，而它一看到 quick_on=0 就只弹一句
        「快捷回复已在设置里关掉了」然后返回，按钮永远点不出来。"""
        was_off = store.config("quick_on", "1") != "1"
        if was_off:
            store.set_config("quick_on", "1")
            sw_win = self.setting_win
            if sw_win is not None:
                try:
                    sw_win.sync_quick_switch()
                except RuntimeError:
                    pass
        self.open_quick(focus=False)
        if was_off and self.quick_win is not None and self.quick_win.isVisible():
            self.toast("快捷回复已重新打开", ok=True)

    def open_quick(self, focus=True):
        if store.config("quick_on", "1") != "1":
            self.toast("快捷回复已在设置里关掉了", ok=False)
            return
        if self.quick_win is None:
            self.quick_win = QuickWindow(self)
        self.quick_win.apply_style()
        self.quick_win.show()
        self.quick_win.raise_()
        hwnd = getattr(self, "wx_hwnd", 0) or WeChatLink.find_hwnd()
        rect = WeChatLink.rect_of(hwnd) if hwnd else None
        if rect:
            try:
                ratio = self.screen().devicePixelRatio() or 1.0
            except Exception:
                ratio = 1.0
            self.quick_win.dock(rect, ratio)
        if focus:
            self.quick_win.activateWindow()
            self.quick_win.input.setFocus()

    def close_quick(self):
        if self.quick_win is not None:
            self.quick_win.hide()

    def on_quick_hidden(self):
        """快捷条被用户点 × 关掉了：设置页里那个开关也跟着摆成关闭"""
        sw_win = self.setting_win
        if sw_win is None:
            return
        try:
            sw_win.sync_quick_switch()
        except RuntimeError:
            pass

    def on_quick_phrases(self):
        """快捷条上点了眼睛图标：设置页的「显示常用短语」跟着同步"""
        sw_win = self.setting_win
        if sw_win is None:
            return
        try:
            sw_win.sync_quick_phrases()
        except RuntimeError:
            pass

    def open_reply(self):
        if self.reply_win is None:
            self.reply_win = ReplyWindow(self)
            self.reply_win.center_on_screen()
        self.reply_win.show()
        self.reply_win.raise_()
        self.reply_win.activateWindow()

    def open_note(self):
        if self.note_win is None:
            self.note_win = NoteManagerWindow(self)
            self.note_win.center_on_screen()
        self.note_win.load_notes()
        self.note_win.show()
        self.note_win.raise_()
        self.note_win.activateWindow()

    def open_setting(self):
        if self.setting_win is None:
            self.setting_win = SettingWindow(self)
            self.setting_win.center_on_screen()
        self.setting_win.refresh_stats()
        self.setting_win.show()
        self.setting_win.raise_()
        self.setting_win.activateWindow()

    def do_close(self):
        tr = getattr(self, "tray", None)
        if tr is not None:
            try:
                tr.tray.hide()
            except Exception:
                pass
        for win in (self.reply_win, self.note_win, self.setting_win, self.quick_win):
            if win is not None:
                win.close()
        QApplication.quit()


class TrayController:
    """系统托盘（v1.4.3）：常驻图标 + 右键菜单。
    单击：显示/收起切换；双击：显示；右键：显示主面板 / 打开设置 / 显示快捷条 / 退出"""
    def __init__(self, win):
        self.win = win
        ico = app_qicon()
        self.tray = QSystemTrayIcon(ico, win)
        self.tray.setToolTip("%s v%s" % (APP_NAME, APP_VERSION))
        menu = QMenu()
        self.menu = menu                       # 防回收
        act = menu.addAction("显示主面板")
        act.triggered.connect(win.show_from_tray)
        act = menu.addAction("打开设置")
        act.triggered.connect(win.open_settings_from_tray)
        act = menu.addAction("显示快捷条")
        act.triggered.connect(win.show_quick_now)
        menu.addSeparator()
        act = menu.addAction("退出%s" % APP_NAME)
        act.triggered.connect(win.do_close)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        try:
            self.tray.show()
        except Exception:
            pass

    def _on_activated(self, reason):
        try:
            if reason == QSystemTrayIcon.Trigger:          # 单击：显示/收起切换
                if self.win.isVisible():
                    self.win.minimize_to_tray(notify=False)
                else:
                    self.win.show_from_tray()
            elif reason == QSystemTrayIcon.DoubleClick:    # 双击：显示
                self.win.show_from_tray()
        except Exception:
            pass

    def notify(self, text, msec=3000):
        """托盘气泡提示（比如“已收进托盘”）"""
        try:
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Information, msec)
        except Exception:
            pass


def snap(widget, path):
    from PySide6.QtGui import QImage
    pm = widget.grab()
    img = QImage(pm.size(), QImage.Format_ARGB32)
    img.fill(QColor(BG))
    painter = QPainter(img)
    painter.drawPixmap(0, 0, pm)
    painter.end()
    img.save(path)


def hide_console():
    """双击 .py 启动时 python.exe 会带出黑色控制台窗口，这里直接把它藏掉"""
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def app_icon_path():
    """exe 同目录（或脚本目录）里的图标文件"""
    here = os.path.dirname(os.path.abspath(__file__ if not getattr(sys, "frozen", False)
                                             else sys.executable))
    for d in (here, getattr(store, "BASE", "") or ""):
        if not d:
            continue
        p = os.path.join(d, "微钉助手.ico")
        if os.path.exists(p):
            return p
    return ""


def app_qicon():
    """应用图标（窗口/托盘共用，v1.4.3.1）。
    优先用 exe 旁边的 微钉助手.ico；发布包没带 ico 文件时，从 exe 自身资源里取图标——
    不这么做的话托盘会拿到空图标，Windows 就什么都不显示。"""
    p = app_icon_path()
    if p:
        try:
            ico = QIcon(p)
            if not ico.isNull():
                return ico
        except Exception:
            pass
    try:
        from PySide6.QtWidgets import QFileIconProvider
        target = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
        ico = QFileIconProvider().icon(QFileInfo(target))
        if not ico.isNull():
            return ico
    except Exception:
        pass
    return QIcon()


def log_boot():
    """启动时写环境信息；上次若没正常退出（崩溃/强杀）也记一笔（1.3.3）"""
    try:
        p = log_file_path()
        tail = ""
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    f.seek(max(0, os.path.getsize(p) - 6000))
                    tail = f.read()
            except OSError:
                tail = ""
        if "start v" in tail and "exit normal" not in tail:
            write_log("warn 上次没有正常退出（疑似崩溃或被强制结束）")
    except Exception:
        pass
    write_log("start v%s frozen=%s base=%s db=%s target=%s"
              % (APP_VERSION, bool(getattr(sys, "frozen", False)),
                 getattr(store, "BASE", ""), getattr(store, "DB_PATH", ""), wx_target()))


def install_excepthook():
    """出异常时写日志，客户把 助手日志.txt 发过来就能定位"""
    def hook(kind, value, tb):
        import traceback
        txt = "".join(traceback.format_exception(kind, value, tb))
        write_log("未捕获异常：\n" + txt)
        try:
            sys.__excepthook__(kind, value, tb)
        except Exception:
            pass

    sys.excepthook = hook


def wake_path():
    """重复启动时留下的「把界面叫出来」记号文件（跟 exe 走）"""
    return os.path.join(_exe_base(), "助手唤醒%s.txt" % _inst_suffix())


def _lock_pid(path):
    """读 QLockFile 里记的 pid。文件格式是「pid\\n应用名\\n主机名」三行。"""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return int((fh.readline() or "").strip())
    except Exception:
        return 0


def _pid_is_this_app(pid):
    """这个 pid 现在跑的还是不是本程序。
    PID 会被系统复用，光看「进程活不活」不可靠（v1.6 实测踩到：
    残留锁里记的 pid 已被别的程序占用，QLockFile 于是一直认为还开着）。"""
    if not pid:
        return False
    try:
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = ctypes.c_ulong(32768)
            ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
                h, 0, buf, ctypes.byref(size))
            if not ok:
                return False
            return (os.path.basename(buf.value).lower()
                    == os.path.basename(sys.executable).lower())
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return False


def single_instance():
    """已经有实例在跑就不开第二个，返回 QLockFile 让调用方留着引用。
    锁跟 exe 目录走（历史双开机制 2 号用 微钉助手_2.lock，现已单实例跟随）。
    v1.6.0.0：拿到锁失败时再核对一次锁里的 pid 到底是不是本程序——
    强杀/崩溃留下的锁如果撞上 PID 复用，QLockFile 会误判成「还开着」，
    用户看到的就是双击完全没反应，自己很难查。不是本程序就删掉重来。"""
    from PySide6.QtCore import QLockFile
    path = os.path.join(_exe_base(), "微钉助手%s.lock" % _inst_suffix())
    lock = QLockFile(path)
    lock.setStaleLockTime(0)          # 崩溃留下的锁文件也算失效（按进程判断）
    if lock.tryLock(100):
        return lock
    if _pid_is_this_app(_lock_pid(path)):
        return None                   # 真是另一份在跑，交给它唤醒
    try:
        os.remove(path)
    except Exception:
        return None
    lock = QLockFile(path)
    lock.setStaleLockTime(0)
    if lock.tryLock(100):
        return lock
    return None


def main():
    hide_console()
    install_excepthook()
    lock = single_instance()
    if lock is None:
        # 已经有一份在跑：留个记号让对方把界面叫出来，别让用户以为双击没反应
        try:
            with open(wake_path(), "w", encoding="utf-8") as fh:
                fh.write("wake")
        except Exception:
            pass
        return 0
    try:
        if os.path.exists(wake_path()):
            os.remove(wake_path())
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setFont(QFont(FONT))
    store.init()          # 先开库：日志开关存在配置表里，启动日志也要听它的
    log_boot()
    app.aboutToQuit.connect(lambda: write_log("exit normal"))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("%s / %s" % (APP_AUTHOR, APP_AUTHOR2))
    # 微信最小化时主窗和快捷条会一起藏起来，这期间一个可见窗口都没有，
    # 不能因为「最后一个窗口关了」就自己退出；真正退出走的是主窗的关闭钮。
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_qicon())
    write_log("启动")

    win = MainWindow()
    screen = app.primaryScreen().availableGeometry()
    win.move(max(20, screen.center().x() - 510), max(20, screen.center().y() - 600))
    win.show()
    win.tray = TrayController(win)   # v1.4.3 托盘常驻

    if "--shot" in sys.argv:
        from PySide6.QtCore import QTimer
        target = sys.argv[sys.argv.index("--shot") + 1]
        here = "C:/Users/Administrator/Desktop/微钉助手/ui-demo/"

        def finish(path, widget):
            QTimer.singleShot(800, lambda: (snap(widget, path), app.quit()))

        def do_shot():
            if target == "reply":
                win.open_reply()
                finish(here + "r_reply.png", win.reply_win)
            elif target == "note":
                win.open_note()
                finish(here + "r_note.png", win.note_win)
            elif target == "setting":
                win.open_setting()
                finish(here + "r_setting.png", win.setting_win)
            elif target == "uisetting":
                win.open_setting()
                win.setting_win.goto(1)
                finish(here + "r_uisetting.png", win.setting_win)
            elif target == "setreply":
                win.open_setting()
                win.setting_win.goto(2)
                finish(here + "r_setreply.png", win.setting_win)
            elif target == "setnote":
                win.open_setting()
                win.setting_win.goto(3)
                finish(here + "r_setnote.png", win.setting_win)
            elif target == "setself":
                win.open_setting()
                win.setting_win.goto(4)
                finish(here + "r_setself.png", win.setting_win)
            elif target == "attach":
                win.open_setting()
                win.setting_win.goto(5)
                finish(here + "r_attach.png", win.setting_win)
            elif target == "about":
                win.open_setting()
                win.setting_win.goto(8)
                finish(here + "r_about.png", win.setting_win)
            elif target == "catdlg":
                win.open_reply()
                dlg = CategoryDialog("编辑分类", "打招呼", "#07C160")
                dlg.show()
                finish(here + "r_catdlg.png", dlg)
            elif target == "scriptdlg":
                win.open_reply()
                dlg = ScriptDialog("打招呼", dict(编号=1, 名称="问候1",
                                                内容="您好，很高兴与您沟通！", 备注="开场通用"))
                dlg.show()
                finish(here + "r_scriptdlg.png", dlg)
            else:
                finish(here + "r_main.png", win)

        QTimer.singleShot(1500, do_shot)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
