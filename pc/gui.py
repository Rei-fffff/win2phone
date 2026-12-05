"""Win2Phone 控制台 — 一个 PyQt 窗口，打开即启动主机。

没有网页、没有第二个终端：这个窗口本身就是控制面板，日志也直接回流到
窗口下方的文本框。进程内的 App 对象同时管主机生命周期和 adb 端口映射。

    pythonw gui.py       # start.bat 用这个，无控制台窗口
    python  gui.py       # 排错时用
"""
from __future__ import annotations

import sys
import threading

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QApplication, QButtonGroup, QGroupBox, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

# 单实例锁的名字。第二份启动时不去抢 19010，而是把已有窗口叫到前台。
INSTANCE_KEY = "win2phone-console-v1"

# app.py installs the stdout tee (log ring buffer + app.log) at import time,
# and exposes the App class that owns the host and the adb watchdog.
from app import App, LOG, adb_path, print_displays  # noqa: E402
from config import SCALE_LABEL, parse_args  # noqa: E402

STYLE = """
QWidget { background:#f5f7fa; color:#263238;
          font-family:'Microsoft YaHei UI','Segoe UI'; font-size:13px; }
QLabel#title { font-size:19px; font-weight:600; }
QLabel#pill  { border-radius:11px; padding:3px 10px; background:#eceff1; color:#546e7a; }
QLabel#pill_ok { border-radius:11px; padding:3px 10px; background:#e6f4ea; color:#1d7a3c; }
QLabel#pill_wait { border-radius:11px; padding:3px 10px; background:#fff4e5; color:#a15c00; }
QLabel#pill_bad { border-radius:11px; padding:3px 10px; background:#fdecea; color:#b3261e; }
QGroupBox { background:#ffffff; border:1px solid #e1e7ee; border-radius:9px;
            margin-top:11px; padding:10px 12px 12px 12px; }
QGroupBox::title { subcontrol-origin:margin; left:11px; padding:0 5px; color:#607d8b; }
QPushButton { background:#ffffff; border:1px solid #cfd8e3; border-radius:7px;
              padding:7px 12px; min-height:24px; }
QPushButton:hover { border-color:#1976d2; }
QPushButton:pressed { background:#e8f1fb; }
QPushButton:checked { background:#1976d2; color:#ffffff; border-color:#1976d2; }
QPushButton:disabled { color:#b0bec5; border-color:#eceff1; }
QPushButton#danger:hover { border-color:#c62828; color:#c62828; }
QPlainTextEdit { background:#111923; color:#c9d6e2; border-radius:7px;
                 font-family:Consolas,'Courier New'; font-size:11px; }
QLabel#kv_key { color:#90a4ae; }
QLabel#banner { background:#fdecea; color:#b3261e; border:1px solid #f3c9c5;
                border-radius:7px; padding:8px 10px; }
"""


class MainWindow(QWidget):
    def __init__(self, cfg) -> None:
        super().__init__()
        self.app = App(cfg)
        self.cfg = cfg
        self.log_seq = 0
        self.stop_event = threading.Event()
        self._retries = 0
        self.setWindowTitle("Win2Phone 控制台")
        self.setMinimumWidth(460)
        self.setStyleSheet(STYLE)
        self._build_ui()
        self._wire()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(600)

        self.watchdog = threading.Thread(
            target=self.app.watchdog, args=(self.stop_event,),
            daemon=True, name="w2p-adb")
        self.watchdog.start()

        # 打开窗口即启动主机；失败也留在窗口里，日志和状态都看得见。
        ok, err = self.app.start_host()
        if not ok:
            print(f"[error] 主机启动失败：{err}")
            self._show_error(err)
            self.refresh()
            # 上一个实例可能正在退出，端口还没释放。隔一会儿重试两次，
            # 免得用户看到窗口却什么都没在跑。
            QTimer.singleShot(1500, self._retry_start)
            return
        self.refresh()

    def _retry_start(self) -> None:
        if self._retries >= 3:
            return
        self._retries += 1
        ok, err = self.app.start_host()
        if ok:
            self._show_error(None)
            self._log_line("[app] 主机已就绪")
        elif self._retries < 3:
            QTimer.singleShot(1500, self._retry_start)
        else:
            self._show_error(err)
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)

        head = QHBoxLayout()
        t = QLabel("Win2Phone")
        t.setObjectName("title")
        head.addWidget(t)
        self.pill = QLabel("启动中…")
        self.pill.setObjectName("pill")
        head.addWidget(self.pill)
        head.addStretch(1)
        root.addLayout(head)

        # 主机起不来时在这里显示原因，不要只写进日志里等用户去翻。
        self.banner = QLabel()
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.banner.hide()
        root.addWidget(self.banner)

        # ---- status -------------------------------------------------------
        st = QGroupBox("状态")
        g = QVBoxLayout(st)
        self.labels: dict[str, QLabel] = {}
        for key, text in (("phone", "手机"), ("vdd", "虚拟屏"),
                          ("res", "分辨率"), ("codec", "编码"),
                          ("capture", "采集"), ("usb", "USB")):
            row = QHBoxLayout()
            k = QLabel(text)
            k.setObjectName("kv_key")
            k.setFixedWidth(52)
            v = QLabel("—")
            v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(k)
            row.addWidget(v, 1)
            g.addLayout(row)
            self.labels[key] = v
        root.addWidget(st)

        # ---- placement ----------------------------------------------------
        side_box = QGroupBox("① 摆放位置（鼠标从哪条边穿过去）")
        sg = QVBoxLayout(side_box)
        self.side_group = QButtonGroup(self)
        self.side_group.setExclusive(True)
        top_row = QHBoxLayout()
        top_row.addStretch(1)
        top_row.addWidget(self._check_btn("上", "top", 72))
        top_row.addStretch(1)
        sg.addLayout(top_row)
        mid = QHBoxLayout()
        mid.addWidget(self._check_btn("左", "left", 72))
        center = QLabel("主屏")
        center.setAlignment(Qt.AlignCenter)
        center.setStyleSheet("color:#90a4ae;border:1px dashed #b0bec5;"
                             "border-radius:7px;padding:9px;")
        mid.addWidget(center, 1)
        mid.addWidget(self._check_btn("右", "right", 72))
        sg.addLayout(mid)
        bot = QHBoxLayout()
        bot.addStretch(1)
        bot.addWidget(self._check_btn("下", "bottom", 72))
        bot.addStretch(1)
        sg.addLayout(bot)
        root.addWidget(side_box)

        # ---- orientation + scale -----------------------------------------
        orient = QGroupBox("② 屏幕方向")
        og = QHBoxLayout(orient)
        self.orient_group = QButtonGroup(self)
        for label, value in (("横屏", "landscape"), ("竖屏", "portrait")):
            og.addWidget(self._check_btn(label, value))
        root.addWidget(orient)

        scale = QGroupBox("③ 分辨率 / 字号（比例固定，不拉伸）")
        sc = QHBoxLayout(scale)
        self.scale_group = QButtonGroup(self)
        for pct in ("100", "75", "67", "50"):
            b = self._check_btn(SCALE_LABEL[pct], pct)
            self.scale_group.addButton(b)
            sc.addWidget(b)
        root.addWidget(scale)

        # ---- USB ----------------------------------------------------------
        usb = QGroupBox("④ USB 端口映射")
        ug = QHBoxLayout(usb)
        self.usb_hint = QLabel("—")
        self.usb_hint.setWordWrap(True)
        ug.addWidget(self.usb_hint, 1)
        fix = QPushButton("重建映射")
        fix.clicked.connect(self._on_adb_fix)
        ug.addWidget(fix)
        root.addWidget(usb)

        # ---- log ----------------------------------------------------------
        log = QGroupBox("⑤ 日志")
        lg = QVBoxLayout(log)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(1200)
        lg.addWidget(self.log)
        root.addWidget(log, 1)

        # ---- footer -------------------------------------------------------
        foot = QHBoxLayout()
        restart = QPushButton("重启主机")
        restart.clicked.connect(self._on_restart)
        quit_btn = QPushButton("退出")
        quit_btn.setObjectName("danger")
        quit_btn.clicked.connect(self.close)
        foot.addWidget(restart)
        foot.addStretch(1)
        foot.addWidget(quit_btn)
        root.addLayout(foot)

        self.resize(500, 860)

    def _check_btn(self, label: str, value: str, width: int = 0) -> QPushButton:
        b = QPushButton(label)
        b.setCheckable(True)
        b.setProperty("value", value)
        if width:
            b.setFixedWidth(width)
        return b

    # ----------------------------------------------------------------- wire
    def _wire(self) -> None:
        self.side_group.buttonClicked.connect(
            lambda b: self._cmd("side", b.property("value")))
        self.orient_group.buttonClicked.connect(
            lambda b: self._cmd("orientation", b.property("value")))
        self.scale_group.buttonClicked.connect(
            lambda b: self._cmd("scale", b.property("value")))

    def _cmd(self, kind: str, value: str) -> None:
        h = self.app.host
        if h is None or h.hub is None:
            self._log_line("[error] 主机未运行")
            return
        try:
            if kind == "side":
                h.hub.set_side(value)
            elif kind == "orientation":
                h.hub.set_orientation(value)
            elif kind == "scale":
                h.hub.set_scale(value)
        except Exception as exc:
            self._log_line(f"[error] {exc}")
        self.refresh()

    def _on_adb_fix(self) -> None:
        res = self.app.refresh_adb(repair=True)
        self.usb_hint.setText(res.get("message", "—"))
        self._log_line(f"[adb] {res.get('message')}")

    def _on_restart(self) -> None:
        ok, err = self.app.start_host(detach_first=True)
        if ok:
            self._show_error(None)
            self._log_line("[app] 主机已重启")
        else:
            self._show_error(err)
            self._log_line(f"[error] {err}")
        self.refresh()

    # -------------------------------------------------------------- refresh
    def refresh(self) -> None:
        p = self.app.payload()
        host = p.get("host") or {}
        disp = p.get("display") or {}
        adb = p.get("adb") or {}

        if p.get("error"):
            self.pill.setText("主机未运行")
            self.pill.setObjectName("pill_bad")
        elif host.get("video_clients", 0) > 0:
            self.pill.setText("手机已连接")
            self.pill.setObjectName("pill_ok")
        elif host.get("running"):
            self.pill.setText("等待手机连接")
            self.pill.setObjectName("pill_wait")
        else:
            self.pill.setText("主机未运行")
            self.pill.setObjectName("pill_bad")
        self.pill.setStyleSheet("")   # force objectName style re-apply

        self.labels["phone"].setText(
            "已连接" if host.get("video_clients", 0) else "未连接")
        alive = bool(host.get("running"))
        if not alive:
            for key in ("vdd", "res", "codec"):
                self.labels[key].setText("—")
        else:
            self.labels["vdd"].setText(host.get("vdd") or "—")
            self.labels["res"].setText(
                f"{disp.get('width', '?')}×{disp.get('height', '?')}  "
                f"@ ({disp.get('left', '?')},{disp.get('top', '?')})")
            self.labels["codec"].setText(
                f"{host.get('codec', '?')} / {host.get('fps', '?')} fps / "
                f"{host.get('bitrate', '?')}")
        cap = host.get("capture_backend") or ""
        if cap:
            self.labels["capture"].setText(
                cap + (f"（{host['capture_note']}）" if host.get("capture_note") else ""))
        else:
            self.labels["capture"].setText("待手机连接后选定")
        self.labels["usb"].setText(adb.get("message") or "—")
        self.usb_hint.setText(adb.get("message") or "—")

        self._check(self.side_group, disp.get("side"))
        self._check(self.orient_group, disp.get("orientation"))
        self._check(self.scale_group, disp.get("scale"))

        lines, total = LOG.since(self.log_seq)
        if lines:
            self.log_seq = total
            self.log.appendPlainText("\n".join(lines))

    def _check(self, group: QButtonGroup, value: str | None) -> None:
        if not value:
            return
        for b in group.buttons():
            if b.property("value") == value and not b.isChecked():
                b.setChecked(True)
                return

    def _log_line(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _show_error(self, msg: str | None) -> None:
        if msg:
            self.banner.setText(
                f"主机启动失败：{msg.rstrip('。')}。\n"
                "若提示端口被占用，说明已有 Win2Phone 在跑，先关掉它；"
                "改好后点「重启主机」即可，不必关窗口。")
            self.banner.show()
        else:
            self.banner.hide()

    def closeEvent(self, ev) -> None:       # noqa: N802
        self.stop_event.set()
        self.app.stop_host()
        ev.accept()


def _probe_instance(app: QApplication) -> QLocalServer | None:
    """已有实例在跑就把它叫到前台并返回 None；否则占住锁并返回 server。

    这比在 start.bat 里匹配窗口标题可靠：不管从哪个入口启动，都只有一份
    主机在跑，也就不会出现第二份抢不到 19010 后卡在错误窗口里的情况。
    """
    probe = QLocalSocket()
    probe.connectToServer(INSTANCE_KEY)
    if probe.waitForConnected(300):
        probe.write(b"show")
        probe.flush()
        probe.waitForBytesWritten(300)
        hwnd = ""
        if probe.waitForReadyRead(500):
            hwnd = bytes(probe.readAll()).decode("ascii", "ignore").strip()
        probe.disconnectFromServer()
        # 刚被用户启动的这一份才有前台权限，所以由它来置前已有窗口。
        if hwnd.isdigit():
            _force_foreground(int(hwnd))
        return None
    QLocalServer.removeServer(INSTANCE_KEY)   # 清掉上次异常退出的残骸
    srv = QLocalServer(app)
    srv.listen(INSTANCE_KEY)
    return srv


def _force_foreground(hwnd: int) -> None:
    """把已有窗口叫到前台。

    后台进程默认没有前台权限，而刚被用户双击起来的这一份通常有，所以由
    第二份进程来做。仍失败时逐级降级，最后至少让任务栏闪一下。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes as wt

        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        u.ShowWindow(hwnd, 9)                     # SW_RESTORE
        u.SetForegroundWindow(hwnd)
        if u.GetForegroundWindow() == hwnd:
            return

        # 前台锁：临时挂到当前前台窗口的输入队列上，借它的权限置前
        fg = u.GetForegroundWindow()
        t_fg = u.GetWindowThreadProcessId(fg, None) if fg else 0
        t_me = k.GetCurrentThreadId()
        if t_fg and t_fg != t_me:
            u.AttachThreadInput(t_me, t_fg, True)
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.AttachThreadInput(t_me, t_fg, False)
        if u.GetForegroundWindow() == hwnd:
            return

        u.SwitchToThisWindow(hwnd, True)
        if u.GetForegroundWindow() == hwnd:
            return

        # 实在拿不到前台就闪任务栏，别让用户以为双击没反应
        class FLASH(ctypes.Structure):
            _fields_ = [("cbSize", wt.UINT), ("hwnd", wt.HWND),
                        ("dwFlags", wt.DWORD), ("uCount", wt.UINT),
                        ("dwTimeout", wt.DWORD)]

        info = FLASH(ctypes.sizeof(FLASH), hwnd, 0xF, 3, 0)  # ALL|TIMERNOFG
        u.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass


def _raise_existing(srv: QLocalServer, win: QWidget) -> None:
    while srv.hasPendingConnections():
        conn = srv.nextPendingConnection()
        conn.waitForReadyRead(200)
        conn.readAll()
        if win.isMinimized():
            win.setWindowState(win.windowState() & ~Qt.WindowMinimized)
        win.show()
        win.raise_()
        win.activateWindow()
        try:
            conn.write(str(int(win.winId())).encode("ascii"))
            conn.flush()
            conn.waitForBytesWritten(300)
        except Exception:
            pass
        conn.disconnectFromServer()
        conn.deleteLater()


def main() -> int:
    cfg = parse_args()
    if cfg.list_only:
        print_displays()
        return 0

    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 9))

    guard = _probe_instance(app)
    if guard is None:          # 已有窗口在跑，刚才已经把它调到前台
        return 0

    w = MainWindow(cfg)
    guard.newConnection.connect(lambda: _raise_existing(guard, w))
    w.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
