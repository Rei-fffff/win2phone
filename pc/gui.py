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
from PyQt5.QtWidgets import (
    QApplication, QButtonGroup, QGroupBox, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

# app.py installs the stdout tee (log ring buffer + app.log) at import time,
# and exposes the App class that owns the host and the adb watchdog.
from app import App, LOG, adb_path          # noqa: E402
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
"""


class MainWindow(QWidget):
    def __init__(self, cfg) -> None:
        super().__init__()
        self.app = App(cfg)
        self.cfg = cfg
        self.log_seq = 0
        self.stop_event = threading.Event()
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
        for label, value in (("横屏 ▭", "landscape"), ("竖屏 ▯", "portrait")):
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
        self._log_line("[app] 主机已重启" if ok else f"[error] {err}")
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

    def closeEvent(self, ev) -> None:       # noqa: N802
        self.stop_event.set()
        self.app.stop_host()
        ev.accept()


def main() -> int:
    cfg = parse_args()
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 9))
    w = MainWindow(cfg)
    w.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
