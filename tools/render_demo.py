"""Render both READMEs from a synthetic hand, without starting live capture."""
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import app
from engine import analyze


class Preview(app.Window):
    def setWindowTitle(self, _):
        super().setWindowTitle("RiichiDesk static preview")


def render():
    app.QApplication.setAttribute(app.Qt.AA_DisableHighDpiScaling, True)
    qt = app.QApplication(["render-demo"])
    qt.setStyle("Fusion")
    qt.setStyleSheet(app.CSS)
    hand = app.demo()
    report = analyze(hand)
    for lang in ("zh", "en"):
        app.set_language(lang)
        with patch.object(app.Reader, "start"), patch.object(app.Writer, "put"):
            window = Preview(cpu=True, folder=ROOT / "assets")
            window.setAttribute(app.Qt.WA_DontShowOnScreen)
            window.timer.stop()
            window.watch.stop()
            window.resize(1050, 952)
            window.src = "示例"
            window.on_result(window.tag, "", hand, report, "离线")
            window.ensurePolished()
            image = window.grab()
            path = ROOT / "assets" / ("demo-" + lang + ".png")
            if not image.save(str(path)):
                raise OSError(path)
            print(path.name, image.width(), image.height())
            window.reader.finish()
            window.deleteLater()


if __name__ == "__main__":
    render()
