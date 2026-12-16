from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))
DEPS = Path(__file__).resolve().parent / ".deps"
if DEPS.is_dir():
    sys.path.insert(0, str(DEPS))


def main():
    parser = argparse.ArgumentParser(description="昱圭年会签到抽奖系统")
    parser.add_argument("--headless", action="store_true", help="仅启动局域网服务")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--snapshot-dir", type=Path, help="开发验证：保存控制台和大屏截图后退出")
    args = parser.parse_args()
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    data = args.data_dir or base / "data"
    data.mkdir(parents=True, exist_ok=True)
    instance_lock = None
    if sys.platform == "win32":
        import msvcrt
        instance_lock = (data / ".instance.lock").open("a+b")
        instance_lock.seek(0, 2)
        if instance_lock.tell() == 0:
            instance_lock.write(b"1")
            instance_lock.flush()
        instance_lock.seek(0)
        try:
            msvcrt.locking(instance_lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, "该数据目录已有系统正在运行，请使用已打开的控制台。演练可使用另一份程序或数据目录。", "昱圭年会签到抽奖系统", 0x40)
            instance_lock.close()
            return
    logging.basicConfig(filename=data / "昱圭年会运行日志.log", level=logging.INFO, encoding="utf-8", format="%(asctime)s %(levelname)s %(message)s")
    from backend import TITLE, create_app
    import uvicorn
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    for port in range(args.port, args.port + 20):
        try:
            sock.bind(("0.0.0.0", port))
            break
        except OSError:
            if port == args.port + 19:
                raise RuntimeError("可用端口不足，请指定其他端口")
    sock.listen(2048)
    app = create_app(data, ROOT / "web", port)
    # Log to a file explicitly; windowed executables have no stderr stream.
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_config=None, ws="none", loop="asyncio"))
    if args.headless:
        if sys.stdout:
            print(f"{TITLE}：端口 {port}，数据 {data}")
        server.run(sockets=[sock])
        return
    from PySide6.QtCore import Qt, QUrl, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-features=Translate")
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName(TITLE)
    qt.setOrganizationName("昱圭")
    icon = QIcon(str(ROOT / "app.ico"))
    qt.setWindowIcon(icon)
    app.state.screens = [{"name": s.name(), "width": s.geometry().width(), "height": s.geometry().height()} for s in qt.screens()]
    worker = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    worker.start()
    for _ in range(100):
        if server.started:
            break
        if not worker.is_alive():
            QMessageBox.critical(None, TITLE, "本机服务启动失败，请查看data文件夹中的运行日志。")
            return
        time.sleep(.05)
    if not server.started:
        QMessageBox.critical(None, TITLE, "本机服务启动超时，请重新运行。")
        return
    base_url = f"http://127.0.0.1:{port}"
    profile = QWebEngineProfile(qt)
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    profile.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.AllowAllUnknownUrlSchemes)
    windows = {}
    closing = [False]

    class Page(QWebEnginePage):
        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if url.scheme() == "yugui":
                logging.info("本机窗口指令 %s", url.toString())
                from urllib.parse import parse_qs, urlparse
                p = urlparse(url.toString())
                if p.netloc == "stage":
                    if p.path == "/close":
                        if windows.get("stage"):
                            windows["stage"].hide()
                            windows["stage"].view.page().setAudioMuted(True)
                    elif p.path == "/open":
                        show_stage(parse_qs(p.query).get("screen", ["auto"])[0])
                return False
            if is_main_frame and url.scheme() not in ("http", "about", "blob", "data"):
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        def javaScriptConsoleMessage(self, level, message, line, source):
            logging.info("前端 %s:%s %s", source, line, message)

    class Window(QMainWindow):
        def __init__(self, stage=False):
            super().__init__()
            self.is_stage = stage
            self.setWindowTitle(TITLE + (" · 展示大屏" if stage else " · 现场控制台"))
            self.setWindowIcon(icon)
            self.view = QWebEngineView(self)
            self.view.setPage(Page(profile, self.view))
            self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            if stage:
                self.view.setCursor(Qt.CursorShape.BlankCursor)
            self.setCentralWidget(self.view)

        def closeEvent(self, event):
            if closing[0]:
                event.accept()
                return
            if not self.is_stage:
                response = QMessageBox.question(self, TITLE, "退出系统将停止接收手机签到。已保存的数据不会丢失。确定退出？", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                if response != QMessageBox.StandardButton.Yes:
                    event.ignore()
                    return
                server.should_exit = True
                closing[0] = True
                for window in windows.values():
                    window.hide()
                event.accept()
                qt.exit(0)
            else:
                self.hide()
                self.view.page().setAudioMuted(True)
                event.ignore()

    def show_stage(selection="auto"):
        if "stage" not in windows:
            windows["stage"] = Window(stage=True)
            windows["stage"].view.load(QUrl(base_url + "/stage"))
        w = windows["stage"]
        w.view.page().setAudioMuted(False)
        screens = qt.screens()
        target = None
        if selection != "auto":
            try:
                target = screens[int(selection)]
            except (ValueError, IndexError):
                pass
        if target is None and len(screens) > 1:
            control_screen = windows["control"].screen()
            target = next((s for s in screens if s != control_screen), screens[-1])
        if target:
            w.showNormal()
            w.setGeometry(target.geometry())
            w.windowHandle().setScreen(target)
            w.showFullScreen()
        else:
            w.resize(1120, 680)
            w.showNormal()
        w.raise_()

    def download(item):
        target, _ = QFileDialog.getSaveFileName(windows.get("control"), "昱圭年会 · 保存文件", str(base / item.downloadFileName()))
        if not target:
            item.cancel()
            return
        item.setDownloadDirectory(str(Path(target).parent))
        item.setDownloadFileName(Path(target).name)
        item.accept()

    profile.downloadRequested.connect(download)
    control = Window()
    windows["control"] = control
    available = qt.primaryScreen().availableGeometry()
    control.resize(min(1460, available.width()-20), min(940, available.height()-55))
    control.move(available.x()+max(0,(available.width()-control.width())//2), available.y()+15)
    control.view.load(QUrl(base_url + "/control?token=" + app.state.admin_token))
    control.show()
    if len(qt.screens()) > 1:
        QTimer.singleShot(1200, show_stage)
    if args.snapshot_dir:
        args.snapshot_dir.mkdir(parents=True, exist_ok=True)
        def snapshot():
            control.grab().save(str(args.snapshot_dir / "control.png"))
            show_stage()
            def finish():
                windows["stage"].grab().save(str(args.snapshot_dir / "stage.png"))
                server.should_exit = True
                closing[0] = True
                for window in windows.values():
                    window.hide()
                qt.exit(0)
            QTimer.singleShot(2500, finish)
        QTimer.singleShot(4500, snapshot)
    try:
        qt.exec()
    finally:
        server.should_exit = True
        worker.join(timeout=3)
        # Destroy pages before their shared profile, without creating replacement
        # pages or invoking interactive closeEvent handlers during shutdown.
        import shiboken6
        for w in list(windows.values()):
            w.hide()
            w.view.stop()
            shiboken6.delete(w)
        windows.clear()
        shiboken6.delete(profile)
        qt.processEvents()
        if instance_lock:
            instance_lock.close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("启动失败")
        if sys.stderr:
            import traceback
            traceback.print_exc()
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, "程序启动失败。请查看程序旁data文件夹中的运行日志。", "昱圭年会签到抽奖系统", 0x10)
