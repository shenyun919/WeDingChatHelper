# -*- coding: utf-8 -*-
"""微钉助手 · 数据层（读写 微钉助手.db）"""
import glob
import os
import shutil
import sqlite3
import sys
from datetime import datetime

DB_NAME = "微钉助手.db"      # 客户看到的数据库文件名
DB_NAME_OLD = "演示.db"      # 很早以前的旧名，遇到就自动改过来
DB_NAME_OLD2 = "微信助手.db"  # 1.2.x 及以前的旧名（软件原名），同样自动改过来，数据不丢
LOCAL_CFG_NAME = "本机设置.json"  # v1.4.1：跟着 exe 走的实例私有设置（双开时两个实例各一份）

# 双开共享数据时必须「每个实例一份」的键：对接目标、对接参数、发送行为、
# 快捷条开关。其余（外观、分类颜色等）仍存共享库，两边保持一致。
LOCAL_KEYS = {
    "wx_target", "wx_process", "wx_name_node", "wx_input_node", "wx_send_btn",
    "wx_send_method", "wx_send_on", "wx_send_attach",
    "quick_on", "quick_show", "quick_close", "quick_phrases",
}


def _instance_suffix():
    """双开实例后缀（v1.4.2）：2 号 exe（文件名以 2 结尾）用 "_2"，
    1 号保持原样。锁/日志/唤醒/本机设置都按这个后缀区分，
    两个 exe 放在同一目录也能各开各的、互不顶掉。"""
    if getattr(sys, "frozen", False):
        stem = os.path.splitext(os.path.basename(sys.executable))[0]
        if stem.endswith("2"):
            return "_2"
    return ""


def _local_cfg_path():
    return os.path.join(_app_dir(), "本机设置%s.json" % _instance_suffix())


def read_instance_cfg(suffix=""):
    """读指定实例的本机设置（"" = 1 号，"_2" = 2 号）；不存在/损坏都当空表，绝不抛。
    utf-8-sig：兼容记事本另存为「UTF-8 带 BOM」的文件，读无 BOM 的也正常。"""
    path = os.path.join(_app_dir(), "本机设置%s.json" % suffix)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            import json
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _load_local():
    """当前实例的本机设置（1 号读 本机设置.json，2 号读 本机设置_2.json）"""
    return read_instance_cfg(_instance_suffix())


def _save_local(d):
    try:
        import json
        with open(_local_cfg_path(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def data_dir():
    """当前数据目录（设置页显示用）：共享时是共享目录，否则就是软件目录"""
    return BASE


def _app_dir():
    """程序所在目录：打包成 exe 后是 exe 所在目录，开发时是脚本所在目录"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _pick(db, *olds):
    """有新的就用新的；只有旧的就把旧的改成新名；改不动（被占用）就先继续用旧的。
    olds 按顺序试：先 微信助手.db（老版本名字），再 演示.db（更早）。"""
    if os.path.exists(db):
        return db
    for old in olds:
        if os.path.exists(old):
            try:
                os.rename(old, db)
                return db
            except OSError:
                return old
    return db


def _writable(d):
    """这个目录能不能真的写进去（装在 Program Files 时常常不行）"""
    try:
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, ".wtest")
        with open(p, "w", encoding="utf-8") as f:
            f.write("x")
        os.remove(p)
        return True
    except OSError:
        return False


def _user_dir():
    """用户目录：软件目录写不进去时把数据放这里。
    老版本（微信助手）在这里留过数据的，继续用老目录，数据不丢。"""
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    for name in ("微钉助手", "微信助手"):
        d = os.path.join(root, name)
        if os.path.isdir(d) and any(f.endswith(".db") for f in os.listdir(d)):
            os.makedirs(d, exist_ok=True)
            return d
    base = os.path.join(root, "微钉助手")
    os.makedirs(base, exist_ok=True)
    return base


def _locate():
    """发布版把 微钉助手.db、附件 放在软件同目录；开发版仍在上级 e代码 目录。
    软件目录只能读（比如丢进 Program Files）时，自动把数据搬到用户目录再用。
    v1.4.1：本机设置.json 里写了 data_dir 就用共享数据目录（双开共用一份话术库）。"""
    shared = (_load_local().get("data_dir") or "").strip()
    if shared and os.path.isdir(shared):
        os.makedirs(shared, exist_ok=True)
        if _writable(shared):
            return shared, os.path.join(shared, DB_NAME), os.path.join(shared, "附件")
    here = _app_dir()
    exe_db = _pick(os.path.join(here, DB_NAME),
                   os.path.join(here, DB_NAME_OLD2),
                   os.path.join(here, DB_NAME_OLD))
    if os.path.exists(exe_db):
        if _writable(here):
            return here, exe_db, os.path.join(here, "附件")
        base = _user_dir()
        db = os.path.join(base, DB_NAME)
        if not os.path.exists(db):
            try:
                shutil.copy2(exe_db, db)
            except OSError:
                pass
        att = os.path.join(base, "附件")
        src = os.path.join(here, "附件")
        if os.path.isdir(src) and not os.path.isdir(att):
            try:
                shutil.copytree(src, att)
            except OSError:
                pass
        return base, db, att
    root = os.path.dirname(here)
    dev_dir = os.path.join(root, "e代码")
    if not os.path.isdir(dev_dir):
        # 既没有同目录的库、也没有开发用的 e代码 目录：就在自己身边建一份
        if _writable(here):
            return here, os.path.join(here, DB_NAME), os.path.join(here, "附件")
        base = _user_dir()
        return base, os.path.join(base, DB_NAME), os.path.join(base, "附件")
    dev_db = _pick(os.path.join(dev_dir, DB_NAME),
                   os.path.join(dev_dir, DB_NAME_OLD2),
                   os.path.join(dev_dir, DB_NAME_OLD))
    return root, dev_db, os.path.join(here, "附件")


BASE, DB_PATH, ATTACH_DIR = _locate()

TYPE_FRIEND = 0
TYPE_PUBLIC = 1
PUBLIC_HANDLE = "公共备注"

# 分类默认配色（按顺序分配给现有分类）
PALETTE = [
    "#07C160", "#4A90D9", "#E5A02C", "#5F7D95", "#E5484D",
    "#2CB1A6", "#E07A5F", "#93A54D", "#A0756B", "#6B7FD7",
    "#FF8A3D", "#3BA272", "#D2649A", "#16A5C9", "#C9A227",
    "#6E8471", "#9B7BC4", "#E2654C", "#2E86AB", "#7A6A5D",
]

# 界面设置默认值
CONFIG_DEFAULTS = {
    "nav_bg": "#F5F6F8",     # 顶部按钮背景色
    "nav_fg": "#3D3D3D",     # 顶部按钮文字/图标色
    "note_size": "150",      # 备注框高度（像素）
    "public_size": "150",    # 公共备注区高度（像素，单独可调）
    "note_font_size": "12.5",  # 备注区字号
    "note_font": "Microsoft YaHei UI",  # 备注区字体
    "note_fg": "#1A1A1A",    # 备注区文字色
    "note_bg": "#F7F8FA",    # 备注区背景色
    "show_public": "1",      # 是否显示公共备注区
    "cat_color_on": "1",     # 分类是否用颜色区分
    "cat_card_bg": "#FFFFFF",  # 分类卡片的底色
    "head_reply": "#E4F5EC",  # 回复窗标题栏底色
    "head_note": "#FBEEDA",   # 备注窗标题栏底色
    "head_set": "#E7F0FB",    # 设置窗标题栏底色
    "script_size": "12",      # 主界面话术字号
    "script_font": "Microsoft YaHei UI",  # 主界面话术字体
    "script_fg": "#1A1A1A",   # 主界面话术文字色
    "script_bg": "#FFFFFF",   # 主界面话术卡片底色
    "script_order_new_first": "1",  # 新增话术落位：1=按时间反序插最上（最新在上），0=正序排最后
    "reply_cat_size": "14",   # 回复窗左侧分类字号
    "reply_cat_fg": "#1A1A1A",  # 回复窗分类文字色（未选中时）
    "reply_script_size": "12.5",  # 回复窗右侧话术正文的字号
    "reply_name_size": "11.5",    # 回复窗话术名称（问候1/问候2）的字号
    "reply_script_fg": "#1A1A1A",  # 回复窗话术正文色
    # 窗口背景色
    "bg_main": "#F4F5F7",
    "bg_reply": "#F4F5F7",
    "bg_note": "#F4F5F7",
    "bg_set": "#F4F5F7",
    # 回复窗：分类 / 话术的字体与底色
    "reply_cat_font": "Microsoft YaHei UI",
    "reply_cat_bg": "transparent",
    "reply_script_font": "Microsoft YaHei UI",
    "reply_script_bg": "#FFFFFF",
    # 备注窗口：列表正文
    "note_list_size": "12.5",
    "note_list_font": "Microsoft YaHei UI",
    "note_list_fg": "#1A1A1A",
    "note_list_bg": "#FFFFFF",
    # 备注窗口：表头
    "note_head_size": "11",
    "note_head_fg": "#8C8C8C",
    "note_head_bg": "#FFFFFF",
    # 备注窗口：窗口宽度（只影响「备注内容」这一列的可用宽度）
    "note_win_w": "1120",
    # 回复窗口：窗口宽度（左栏分类固定 120，其余都给话术）
    "reply_win_w": "820",
    # 设置窗口：正文
    "set_font_size": "12",    # 12 为基准，等于默认大小
    "set_font": "Microsoft YaHei UI",
    "set_fg": "",             # 留空表示沿用各控件原本的颜色
    # 主界面：好友卡
    "friend_name_size": "19",
    "friend_name_font": "Microsoft YaHei UI",
    "friend_name_fg": "#1A1A1A",
    "friend_card_bg": "#FFFFFF",
    "friend_card_h": "64",
    # 微信对接（高级参数，改错了就算获取不到，不影响其它功能）
    "wx_process": "Weixin.exe",          # 多个用英文逗号分隔
    "wx_name_node": "current_chat_name_label",  # 好友名节点的 AutomationId 片段
    "wx_dock": "1",                      # 窗口吸附开关
    "wx_dock_side": "left",              # left / right
    "wx_dock_gap": "10",                 # 窗口吸附间距（可为负）；默认留 10px，目标窗口的投影不会压到助手上
    "wx_top": "1",                       # 微信在前台时本窗口置顶显示
    "wx_follow_ms": "400",               # 吸附跟随间隔（毫秒）
    "wx_fit_h": "1",                     # 主窗口高度跟随微信窗口
    "wx_follow_active": "1",            # 跟随活动窗口（v1.5.0 起默认开）：微信/钉钉切到哪个就吸到哪个，不喜欢可关
    # 发送（双击话术直接发到微信当前聊天）
    "wx_send_on": "1",                   # 双击话术就发送
    "wx_send_attach": "1",               # 顺带把该话术的图片/文件一起发
    "wx_send_method": "auto",            # 发送方式：auto 自己挑 / btn 按钮 / enter 回车 / ctrl Ctrl+回车
    "wx_input_node": "chat_input_field",  # 聊天输入框的 AutomationId
    "wx_send_btn": "发送",               # 发送按钮的名字
    # 运行日志（1.3.9.6）：1 = 写 助手日志.txt，0 = 完全不再生成日志
    "log_on": "1",
    # 主界面分类胶囊
    "cat_chip_size": "11",
    "cat_chip_font": "Microsoft YaHei UI",
    "cat_chip_fg": "",                   # 空 = 跟随分类自身颜色
    "cat_chip_tint": "1",                # 1 = 底色用分类色淡染
    "cat_chip_bg": "#F4F5F7",            # 不跟随时统一底色
    # 快捷搜索窗（吸附在微信底部）
    "quick_on": "1",                     # 1 = 启用快捷回复（总开关）
    "quick_show": "1",                   # 1 = 启动就显示
    "quick_h": "520",                    # 展开最高高度
    "quick_w": "500",                    # 窗口宽度
    "quick_close": "0",                  # 1 = 发完一条就自动收起
    "quick_gap": "8",                    # 与微信窗口的间距
    "quick_recent": "",                  # 最近发送过的话术编号，逗号分隔
    "quick_strip_h": "92",               # 收起时的高度（只放常用短语 + 搜索框）
    "quick_phrases": "1",                # 1 = 显示常用短语那一行（右上角眼睛图标可切换）
    "quick_fs": "11",                    # 快捷回复条字号
    "quick_font": "Microsoft YaHei UI",  # 快捷回复条字体
    "quick_fg": "#1A1A1A",               # 快捷回复条文字颜色
    "quick_bg": "#FFFFFF",               # 快捷回复条背景颜色
}


def _conn():
    # timeout=8：双开共享库时两个进程同时写，忙就等几秒再试，别直接报错
    c = sqlite3.connect(DB_PATH, timeout=8)
    c.row_factory = sqlite3.Row
    return c


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def init():
    os.makedirs(ATTACH_DIR, exist_ok=True)
    con = _conn()
    with con:
        # 全新环境（库里还没有表）时先按结构建出来，否则第一次运行就崩
        con.execute(
            """CREATE TABLE IF NOT EXISTS [分类表](
                [编号] INTEGER PRIMARY KEY AUTOINCREMENT,
                [分类名称] TEXT NOT NULL,
                [排序号] INTEGER DEFAULT 0,
                [颜色] TEXT
            )"""
        )
        con.execute(
            """CREATE TABLE IF NOT EXISTS [分类数据表](
                [编号] INTEGER PRIMARY KEY AUTOINCREMENT,
                [所属分类编号] INTEGER NOT NULL,
                [名称] TEXT,
                [内容] TEXT,
                [备注] TEXT,
                [排序号] INTEGER DEFAULT 0,
                FOREIGN KEY([所属分类编号]) REFERENCES [分类表]([编号]) ON DELETE CASCADE
            )"""
        )
        con.execute(
            """CREATE TABLE IF NOT EXISTS [备注表](
                [编号] INTEGER PRIMARY KEY AUTOINCREMENT,
                [备注类型] INTEGER NOT NULL DEFAULT 0,
                [好友标识] TEXT,
                [备注内容] TEXT,
                [创建时间] TEXT,
                [修改时间] TEXT
            )"""
        )
        con.execute(
            """CREATE TABLE IF NOT EXISTS [附件表](
                [编号] INTEGER PRIMARY KEY AUTOINCREMENT,
                [话术编号] INTEGER NOT NULL,
                [类型] TEXT NOT NULL,
                [路径] TEXT NOT NULL,
                [文件名] TEXT
            )"""
        )
        cols = [r[1] for r in con.execute("PRAGMA table_info('分类表')")]
        if "颜色" not in cols:
            con.execute("ALTER TABLE [分类表] ADD COLUMN [颜色] TEXT")
        # 话术也能手动排序（v1.3.8）：老库补一列，并按分类内原有编号顺序
        # 回填 0..n-1，升级后看到的话术先后跟升级前一模一样
        scols = [r[1] for r in con.execute("PRAGMA table_info('分类数据表')")]
        if "排序号" not in scols:
            con.execute("ALTER TABLE [分类数据表] ADD COLUMN [排序号] INTEGER DEFAULT 0")
            rows = con.execute(
                "SELECT [编号], [所属分类编号] FROM [分类数据表] "
                "ORDER BY [所属分类编号], [编号]").fetchall()
            seq_of = {}
            for row in rows:
                cid = row["所属分类编号"]
                seq_of[cid] = seq_of.get(cid, -1) + 1
                con.execute("UPDATE [分类数据表] SET [排序号] = ? WHERE [编号] = ?",
                            (seq_of[cid], row["编号"]))
        rows = con.execute(
            "SELECT [编号] FROM [分类表] WHERE [颜色] IS NULL OR [颜色] = '' "
            "ORDER BY [排序号], [编号]"
        ).fetchall()
        for i, row in enumerate(rows):
            con.execute("UPDATE [分类表] SET [颜色] = ? WHERE [编号] = ?",
                        (PALETTE[i % len(PALETTE)], row["编号"]))
        # 界面设置表。实例私有的键（双开时各记各的）不往库里写默认值，
        # 那些键存在 exe 旁的 本机设置.json 里
        con.execute("CREATE TABLE IF NOT EXISTS [配置表]([键] TEXT PRIMARY KEY, [值] TEXT)")
        for key, val in CONFIG_DEFAULTS.items():
            if key in LOCAL_KEYS:
                continue
            if not con.execute("SELECT 1 FROM [配置表] WHERE [键] = ?", (key,)).fetchone():
                con.execute("INSERT INTO [配置表]([键], [值]) VALUES (?, ?)", (key, val))
    con.close()


# ---------------- 界面设置 ----------------
def config(key, default=None):
    if key in LOCAL_KEYS:                 # 实例私有的键：读 本机设置.json，不进共享库
        d = _load_local()
        v = d.get(key)
        if v is not None and str(v) != "":
            return str(v)
        # 升级兼容（v1.4.1 前这类键存在库里）：本地还没有时沿用库里的旧值，
        # 用户一改动就写进本地 json，从此只认本地这份
        con = _conn()
        row = con.execute("SELECT [值] FROM [配置表] WHERE [键] = ?", (key,)).fetchone()
        con.close()
        if row and row["值"] is not None and str(row["值"]) != "":
            return row["值"]
        return CONFIG_DEFAULTS.get(key, default)
    con = _conn()
    row = con.execute("SELECT [值] FROM [配置表] WHERE [键] = ?", (key,)).fetchone()
    con.close()
    if row and row["值"] is not None:
        return row["值"]
    return CONFIG_DEFAULTS.get(key, default)


def set_config(key, value):
    if key in LOCAL_KEYS:                 # 实例私有的键：写本机设置.json
        d = _load_local()
        d[key] = str(value)
        return _save_local(d)
    con = _conn()
    with con:
        con.execute("INSERT OR REPLACE INTO [配置表]([键], [值]) VALUES (?, ?)",
                    (key, str(value)))
    con.close()


def shared_data_dir():
    """是否在用共享数据目录：在则返回路径，不在则返回空串"""
    return ((_load_local().get("data_dir") or "").strip()
            if os.path.isdir((_load_local().get("data_dir") or "").strip()) else "")


def set_data_dir(path, copy_current=True):
    """改用共享数据目录（设置→危险操作里按钮调用，重启后生效）。
    copy_current=True 时把当前库和附件先复制过去；目标已有库就不覆盖（返回 exists）。
    返回 ok / exists / error:原因"""
    path = (path or "").strip()
    if not path or not os.path.isdir(path):
        return "error:目录不存在"
    try:
        os.makedirs(path, exist_ok=True)
        dst_db = os.path.join(path, DB_NAME)
        had_db = os.path.exists(dst_db)
        if copy_current and os.path.exists(DB_PATH) and not had_db:
            shutil.copy2(DB_PATH, dst_db)
        if copy_current and os.path.isdir(ATTACH_DIR) and not os.path.isdir(
                os.path.join(path, "附件")):
            shutil.copytree(ATTACH_DIR, os.path.join(path, "附件"))
        d = _load_local()
        d["data_dir"] = path
        if not _save_local(d):
            return "error:本机设置.json 写不进去"
        return "exists" if had_db else "ok"
    except Exception as ex:
        return "error:%s" % ex


def clear_data_dir():
    """取消共享：数据回到本目录，重启后生效"""
    d = _load_local()
    if "data_dir" in d:
        d.pop("data_dir", None)
        _save_local(d)
    return True


def write_instance_cfg(suffix, data):
    """把 data 合并进指定实例的本机设置（"" = 1 号，"_2" = 2 号），
    保留未提到的键。双开打开时给 2 号写对接目标用。"""
    old = read_instance_cfg(suffix)
    old.update(data or {})
    try:
        import json
        path = os.path.join(_app_dir(), "本机设置%s.json" % suffix)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


# ---------------- 分类 ----------------
def categories():
    con = _conn()
    rows = con.execute(
        "SELECT [编号], [分类名称], [颜色], [排序号] FROM [分类表] ORDER BY [排序号], [编号]"
    ).fetchall()
    con.close()
    return [(r["编号"], r["分类名称"], r["颜色"] or PALETTE[0]) for r in rows]


def color_of(cid):
    con = _conn()
    row = con.execute("SELECT [颜色] FROM [分类表] WHERE [编号] = ?", (cid,)).fetchone()
    con.close()
    return (row["颜色"] if row and row["颜色"] else PALETTE[0])


def add_category(name, color=None):
    con = _conn()
    with con:
        seq = con.execute("SELECT IFNULL(MAX([排序号]), 0) + 1 FROM [分类表]").fetchone()[0]
        if not color:
            n = con.execute("SELECT COUNT(*) FROM [分类表]").fetchone()[0]
            color = PALETTE[n % len(PALETTE)]
        cur = con.execute(
            "INSERT INTO [分类表]([分类名称], [颜色], [排序号]) VALUES (?, ?, ?)",
            (name, color, seq),
        )
    con.close()
    return cur.lastrowid


def rename_category(cid, name, color=None):
    con = _conn()
    with con:
        if color:
            con.execute("UPDATE [分类表] SET [分类名称] = ?, [颜色] = ? WHERE [编号] = ?",
                        (name, color, cid))
        else:
            con.execute("UPDATE [分类表] SET [分类名称] = ? WHERE [编号] = ?", (name, cid))
    con.close()


def delete_category(cid):
    con = _conn()
    with con:
        ids = [r[0] for r in con.execute(
            "SELECT [编号] FROM [分类数据表] WHERE [所属分类编号] = ?", (cid,))]
        for sid in ids:
            con.execute("DELETE FROM [附件表] WHERE [话术编号] = ?", (sid,))
        con.execute("DELETE FROM [分类数据表] WHERE [所属分类编号] = ?", (cid,))
        con.execute("DELETE FROM [分类表] WHERE [编号] = ?", (cid,))
    con.close()


def reorder_category(cid, seq):
    """把分类挪到第 seq 个位置（0 起）：先腾位置再落座，其他分类依次顺移。
    seq 越界自动钳到 [0, 分类数-1]；写完排序号是连续的 0..n-1，
    主界面分类卡片、快捷条、跨分类列表全都跟着这个顺序走。
    seq=None 时仅返回当前顺序（拖拽预览用），不改库。"""
    con = _conn()
    with con:
        cats = con.execute(
            "SELECT [编号] FROM [分类表] ORDER BY [排序号], [编号]").fetchall()
        ids = [r["编号"] for r in cats]
        if cid not in ids:
            con.close()
            return False
        if seq is None:
            con.close()
            return ids
        ids.remove(cid)
        seq = max(0, min(seq, len(ids)))
        ids.insert(seq, cid)
        for i, c in enumerate(ids):
            con.execute("UPDATE [分类表] SET [排序号] = ? WHERE [编号] = ?", (i, c))
    con.close()
    return True


def scripts_count(cid):
    con = _conn()
    n = con.execute("SELECT COUNT(*) FROM [分类数据表] WHERE [所属分类编号] = ?", (cid,)).fetchone()[0]
    con.close()
    return n


# ---------------- 话术 ----------------
def scripts(cid):
    con = _conn()
    rows = con.execute(
        "SELECT [编号], [名称], [内容], [备注] FROM [分类数据表] "
        "WHERE [所属分类编号] = ? ORDER BY [排序号], [编号]", (cid,)
    ).fetchall()
    con.close()
    return [dict(编号=r["编号"], 名称=r["名称"] or "", 内容=r["内容"] or "", 备注=r["备注"] or "")
            for r in rows]


def script_content(sid):
    """按编号取一条话术正文（发送时用）"""
    con = _conn()
    row = con.execute("SELECT [内容] FROM [分类数据表] WHERE [编号] = ?", (sid,)).fetchone()
    con.close()
    return (row["内容"] or "") if row else ""


def all_scripts(keyword=""):
    """跨分类列出话术；keyword 非空时按正文/名称/分类名做包含匹配"""
    con = _conn()
    rows = con.execute(
        "SELECT s.[编号] AS sid, s.[名称] AS sname, s.[内容] AS scontent, "
        "       c.[编号] AS cid, c.[分类名称] AS cname, c.[颜色] AS ccolor, c.[排序号] AS seq "
        "FROM [分类数据表] s LEFT JOIN [分类表] c ON c.[编号] = s.[所属分类编号] "
        "ORDER BY c.[排序号], s.[排序号], s.[编号]"
    ).fetchall()
    con.close()
    kw = (keyword or "").strip().lower()
    out = []
    for r in rows:
        d = dict(编号=r["sid"], 名称=r["sname"] or "", 内容=r["scontent"] or "",
                 cid=r["cid"], 分类=r["cname"] or "", 颜色=r["ccolor"] or PALETTE[0])
        if not kw or kw in d["内容"].lower() or kw in d["名称"].lower() \
                or kw in d["分类"].lower():
            out.append(d)
    return out


def add_script(cid, name, content, note=""):
    """新增话术（v1.3.9）：落在哪里由设置 script_order_new_first 决定——
    1（默认，按时间反序）：插到本分类最上面，最新加入的马上就能看到；
    0（按时间正序）：追加到本分类最后。
    插入顶部时其余话术排序号 +1 顺移，手动拖过的相对顺序保持不变。"""
    new_first = (config("script_order_new_first", "1") or "1") == "1"
    con = _conn()
    with con:
        if new_first:
            con.execute(
                "UPDATE [分类数据表] SET [排序号] = [排序号] + 1 WHERE [所属分类编号] = ?",
                (cid,))
            seq = 0
        else:
            seq = con.execute(
                "SELECT IFNULL(MAX([排序号]), -1) + 1 FROM [分类数据表] WHERE [所属分类编号] = ?",
                (cid,)).fetchone()[0]
        cur = con.execute(
            "INSERT INTO [分类数据表]([所属分类编号], [名称], [内容], [备注], [排序号]) "
            "VALUES (?, ?, ?, ?, ?)",
            (cid, name, content, note, seq),
        )
    con.close()
    return cur.lastrowid


def _reorder_in_category(con, cid, desc):
    """把某个分类里的话术按创建时间（编号）重编号 0..n-1"""
    rows = con.execute(
        "SELECT [编号] FROM [分类数据表] WHERE [所属分类编号] = ? "
        "ORDER BY [编号] " + ("DESC" if desc else "ASC"), (cid,)).fetchall()
    for i, r in enumerate(rows):
        con.execute("UPDATE [分类数据表] SET [排序号] = ? WHERE [编号] = ?",
                    (i, r["编号"]))


def reorder_category_scripts(cid, desc=True):
    """只重排一个分类（默认短语初始化后校正顺序用）"""
    con = _conn()
    with con:
        _reorder_in_category(con, cid, desc)
    con.close()


def reorder_scripts_by_time(desc=True):
    """把全库话术按创建时间各归各位（v1.3.9）：切换「新话术排最上/最下」
    开关时调用一次。desc=True 最新在上（反序），False 最早在上（正序）；
    只重写排序号，之后用户仍可拖动自定义先后。"""
    con = _conn()
    with con:
        cids = [r["编号"] for r in con.execute("SELECT [编号] FROM [分类表]").fetchall()]
        for cid in cids:
            _reorder_in_category(con, cid, desc)
    con.close()


def reorder_script(sid, seq):
    """把话术挪到所属分类内的第 seq 个位置（0 起）：规则和 reorder_category
    一模一样——先腾位置再落座，同分类其他话术依次顺移；写完这一类的排序号
    是连续的 0..n-1，主界面话术列表、快捷条、跨分类搜索都跟着走。
    seq 越界自动钳到 [0, 本分类话术数-1]；seq=None 时只返回当前顺序。"""
    con = _conn()
    row = con.execute(
        "SELECT [所属分类编号] FROM [分类数据表] WHERE [编号] = ?", (sid,)).fetchone()
    if not row:
        con.close()
        return False
    cid = row["所属分类编号"]
    rows = con.execute(
        "SELECT [编号] FROM [分类数据表] WHERE [所属分类编号] = ? "
        "ORDER BY [排序号], [编号]", (cid,)).fetchall()
    ids = [r["编号"] for r in rows]
    if sid not in ids:
        con.close()
        return False
    if seq is None:
        con.close()
        return ids
    ids.remove(sid)
    seq = max(0, min(seq, len(ids)))
    ids.insert(seq, sid)
    with con:
        for i, s in enumerate(ids):
            con.execute("UPDATE [分类数据表] SET [排序号] = ? WHERE [编号] = ?", (i, s))
    con.close()
    return True


def update_script(sid, name, content, note=""):
    con = _conn()
    with con:
        con.execute(
            "UPDATE [分类数据表] SET [名称] = ?, [内容] = ?, [备注] = ? WHERE [编号] = ?",
            (name, content, note, sid),
        )
    con.close()


def delete_script(sid):
    con = _conn()
    with con:
        con.execute("DELETE FROM [附件表] WHERE [话术编号] = ?", (sid,))
        con.execute("DELETE FROM [分类数据表] WHERE [编号] = ?", (sid,))
    con.close()


# ---------------- 常用短语（快捷回复条顶上那一排） ----------------
FAV_CAT = "★ 常用回复"
FAV_DEFAULTS = [
    ("在的您说", "在的，您说，我看到就回您。"),
    ("稍等我确认", "稍等一下，我帮您确认下，马上回您。"),
    ("收到马上安排", "收到！马上给您安排，有进展我第一时间告诉您。"),
    ("价格发您", "价格我整理好发您，您先看车型和档期，有合适的咱再细聊。"),
    ("晚点再联系", "行，那我晚点再联系您，您先忙。"),
    ("谢谢信任", "谢谢您的信任，有任何问题随时找我，我都在。"),
]


def ensure_favorites():
    """快捷回复条没有可用话术时，自动建一个「常用回复」分类并补几条默认短语"""
    pool = [s for s in all_scripts("") if "常用" in (s["分类"] or "")]
    if pool:
        return pool
    cid = None
    for c in categories():
        if "常用" in (c[1] or ""):
            cid = c[0]
            break
    if cid is None:
        cid = add_category(FAV_CAT, "#07C160")
    for name, content in FAV_DEFAULTS:
        add_script(cid, name, content)
    # 默认短语是一整套初始数据，按定义顺序显示；不然反序模式下会被插成倒的
    reorder_category_scripts(cid, desc=False)
    return [s for s in all_scripts("") if "常用" in (s["分类"] or "")]


# ---------------- 附件 ----------------
def _abs_path(p):
    """库里存的是绝对路径；换电脑或搬动文件夹后用附件目录里的同名文件兜底"""
    if not p:
        return p
    if os.path.exists(p):
        return p
    cand = os.path.join(ATTACH_DIR, os.path.basename(p))
    return cand if os.path.exists(cand) else p


def attachments(sid):
    con = _conn()
    rows = con.execute(
        "SELECT [编号], [类型], [路径], [文件名] FROM [附件表] WHERE [话术编号] = ? ORDER BY [编号]",
        (sid,),
    ).fetchall()
    con.close()
    return [dict(编号=r["编号"], 类型=r["类型"], 路径=_abs_path(r["路径"]), 文件名=r["文件名"] or "")
            for r in rows]


def add_attachment(sid, src_path):
    """图片/文件都复制进附件目录，库里只存副本路径"""
    os.makedirs(ATTACH_DIR, exist_ok=True)
    name = os.path.basename(src_path)
    stem, ext = os.path.splitext(name)
    dst = os.path.join(ATTACH_DIR, f"{sid}_{int(datetime.now().timestamp()*1000)}_{name}")
    if len(dst) > 250:
        dst = os.path.join(ATTACH_DIR, f"{sid}_{int(datetime.now().timestamp()*1000)}{ext}")
    shutil.copy2(src_path, dst)
    kind = "图片" if ext.lower() in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp") else "文件"
    con = _conn()
    with con:
        cur = con.execute(
            "INSERT INTO [附件表]([话术编号], [类型], [路径], [文件名]) VALUES (?, ?, ?, ?)",
            (sid, kind, dst, name),
        )
    con.close()
    return cur.lastrowid


def delete_attachment(aid, remove_file=True):
    con = _conn()
    with con:
        row = con.execute("SELECT [路径] FROM [附件表] WHERE [编号] = ?", (aid,)).fetchone()
        con.execute("DELETE FROM [附件表] WHERE [编号] = ?", (aid,))
    con.close()
    if remove_file and row and os.path.exists(row["路径"]):
        try:
            os.remove(row["路径"])
        except OSError:
            pass


def attachment_count(sid):
    con = _conn()
    rows = con.execute(
        "SELECT [类型], COUNT(*) AS n FROM [附件表] WHERE [话术编号] = ? GROUP BY [类型]", (sid,)
    ).fetchall()
    con.close()
    return {r["类型"]: r["n"] for r in rows}


def attachment_index():
    """附件目录里的文件 -> 它属于哪条话术，便于附件目录页显示用途"""
    con = _conn()
    rows = con.execute(
        "SELECT a.[路径], a.[类型], a.[文件名], a.[话术编号], s.[名称], s.[内容] "
        "FROM [附件表] a LEFT JOIN [分类数据表] s ON a.[话术编号] = s.[编号]"
    ).fetchall()
    con.close()
    out = {}
    for r in rows:
        key = os.path.basename(r["路径"] or "")
        label = r["名称"] or ((r["内容"] or "").replace("\n", " ")[:18]) or "（未命名话术）"
        out[key] = dict(类型=r["类型"] or "", 文件名=r["文件名"] or key,
                        话术编号=r["话术编号"], 话术=label)
    return out


# ---------------- 备注 ----------------
# 公共备注永远排第一（搜索时也保留在顶部）
PIN_ORDER = "CASE WHEN [好友标识] = '公共备注' OR [备注类型] = 1 THEN 0 ELSE 1 END"


def notes(keyword=""):
    con = _conn()
    if keyword:
        rows = con.execute(
            "SELECT * FROM [备注表] WHERE ([好友标识] LIKE ? OR [备注内容] LIKE ?) "
            "OR [好友标识] = ? "
            "ORDER BY " + PIN_ORDER + ", [修改时间] DESC, [编号] DESC",
            (f"%{keyword}%", f"%{keyword}%", PUBLIC_HANDLE),
        ).fetchall()
    else:
        rows = con.execute(
            "SELECT * FROM [备注表] ORDER BY " + PIN_ORDER + ", [修改时间] DESC, [编号] DESC"
        ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def add_note(handle, content, ntype=TYPE_FRIEND):
    con = _conn()
    with con:
        cur = con.execute(
            "INSERT INTO [备注表]([备注类型], [好友标识], [备注内容], [创建时间], [修改时间]) "
            "VALUES (?, ?, ?, ?, ?)",
            (ntype, handle, content, _now(), _now()),
        )
    con.close()
    return cur.lastrowid


def update_note(nid, handle, content):
    con = _conn()
    with con:
        con.execute(
            "UPDATE [备注表] SET [好友标识] = ?, [备注内容] = ?, [修改时间] = ? WHERE [编号] = ?",
            (handle, content, _now(), nid),
        )
    con.close()


def delete_note(nid):
    con = _conn()
    with con:
        con.execute("DELETE FROM [备注表] WHERE [编号] = ?", (nid,))
    con.close()


def get_note(handle, ntype):
    con = _conn()
    row = con.execute(
        "SELECT * FROM [备注表] WHERE [好友标识] = ? AND [备注类型] = ? ORDER BY [编号] DESC LIMIT 1",
        (handle, ntype),
    ).fetchone()
    con.close()
    return dict(row) if row else None


def save_note(handle, content, ntype):
    """有就更新，没有就新增"""
    row = get_note(handle, ntype)
    if row:
        update_note(row["编号"], handle, content)
        return row["编号"]
    return add_note(handle, content, ntype)


def note_content(handle):
    """不管类型，按昵称取最新一条备注内容"""
    con = _conn()
    row = con.execute(
        "SELECT [备注内容] FROM [备注表] WHERE [好友标识] = ? ORDER BY [编号] DESC LIMIT 1",
        (handle,),
    ).fetchone()
    con.close()
    return row["备注内容"] if row else ""


def save_note_any(handle, content):
    """按昵称保存：已存在就更新原记录（保留原类型），否则新建为好友备注"""
    con = _conn()
    row = con.execute(
        "SELECT [编号] FROM [备注表] WHERE [好友标识] = ? ORDER BY [编号] DESC LIMIT 1",
        (handle,),
    ).fetchone()
    if row:
        with con:
            con.execute(
                "UPDATE [备注表] SET [备注内容] = ?, [修改时间] = ? WHERE [编号] = ?",
                (content, _now(), row["编号"]),
            )
        con.close()
        return row["编号"]
    con.close()
    return add_note(handle, content, TYPE_FRIEND)


# ---------------- 统计 / 清空 ----------------
def stats():
    con = _conn()
    c1 = con.execute("SELECT COUNT(*) FROM [分类表]").fetchone()[0]
    c2 = con.execute("SELECT COUNT(*) FROM [分类数据表]").fetchone()[0]
    c3 = con.execute("SELECT COUNT(*) FROM [备注表]").fetchone()[0]
    c4 = con.execute("SELECT COUNT(*) FROM [附件表]").fetchone()[0]
    con.close()
    return dict(分类=c1, 话术=c2, 备注=c3, 附件=c4)


def clear_all(keep_categories=False):
    """一键清空数据；附件文件一并删除"""
    con = _conn()
    with con:
        con.execute("DELETE FROM [附件表]")
        con.execute("DELETE FROM [分类数据表]")
        if not keep_categories:
            con.execute("DELETE FROM [分类表]")
        con.execute("DELETE FROM [备注表]")
    con.close()
    for f in os.listdir(ATTACH_DIR):
        p = os.path.join(ATTACH_DIR, f)
        if os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass
