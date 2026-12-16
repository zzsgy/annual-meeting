"""Exercise the app's own web-to-native window commands without OS input injection."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / ".deps")]
from PySide6 import QtWidgets
from PySide6.QtCore import QTimer

report = {}
out = ROOT / "qa-output"
OriginalApplication = QtWidgets.QApplication


class TestApplication(OriginalApplication):
    def exec(self):
        def start():
            controls = [w for w in self.topLevelWidgets() if hasattr(w, "is_stage") and not w.is_stage]
            if len(controls) != 1:
                raise RuntimeError("控制台窗口不唯一")
            control = controls[0]
            control.view.page().runJavaScript("document.querySelector('#close-stage').click()")

            def check_closed():
                stages = [w for w in self.topLevelWidgets() if getattr(w, "is_stage", False)]
                report["close_command_hides_stage"] = all(not w.isVisible() for w in stages)
                control.view.page().runJavaScript("document.querySelector('#open-stage').click()")

                def check_opened():
                    stages = [w for w in self.topLevelWidgets() if getattr(w, "is_stage", False)]
                    report["open_command_shows_stage"] = len(stages) == 1 and stages[0].isVisible()
                    report["display_count"] = len(self.screens())
                    report["stage_fullscreen"] = bool(stages and stages[0].isFullScreen())
                    report["separate_screen"] = bool(stages and stages[0].screen() != control.screen())
                    report["stage_cursor_hidden"] = bool(stages and int(stages[0].view.cursor().shape().value) == 10)
                    (out / "native-flow-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                    self.exit(0)
                QTimer.singleShot(900, check_opened)
            QTimer.singleShot(700, check_closed)
        QTimer.singleShot(4000, start)
        return super().exec()


QtWidgets.QApplication = TestApplication
import main
sys.argv = ["main.py", "--data-dir", str(out / "native-flow-data")]
main.main()
assert report.get("close_command_hides_stage") and report.get("open_command_shows_stage"), report
print(json.dumps(report, ensure_ascii=False))
