"""Offline native-message test for a red dragon that accepts only click four."""
import sys
import time
from pathlib import Path
from autoplay import retry_point

from PyQt5 import sip
from table_link import send_local
from table_window import QApplication, QWebEngineProfile, Qt, Table, C, W


SIZE = (1641, 860)
POINTS = tuple(retry_point((1177,796),n,SIZE[1]) for n in range(4))
HTML = """<!doctype html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>ready</title>
<button id="tile" style="position:absolute;left:1141px;top:739px;width:72px;height:114px;
                         color:red;font-size:44px">中</button>
<script>
const tile = document.getElementById("tile");
let count = 0;
tile.addEventListener("click", e => {
  count++;
  if (count === 4) tile.hidden = true;
  document.title = [tile.hidden ? "discarded" : "held", count, e.clientX, e.clientY].join(",");
});
</script>"""


class LocalFixture(Table):
    def setWindowTitle(self, _):
        # Never register the real table's window title, even during page load.
        super().setWindowTitle("Offline retry fixture")

    def accepts(self):
        return self.url().scheme() == 'data' and self.page().profile().isOffTheRecord()


def verify():
    QApplication.setAttribute(Qt.AA_DisableHighDpiScaling, True)
    app = QApplication([sys.argv[0]])
    profile = QWebEngineProfile(app)
    table = LocalFixture(profile)
    table.setAttribute(Qt.WA_DontShowOnScreen, True)
    table.setAttribute(Qt.WA_ShowWithoutActivating, True)
    table.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
    table.move(-4800, -4600)
    table.resize(*SIZE)

    def wait_until(check, seconds=2.):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if check():
                return
            time.sleep(.01)
        raise AssertionError(f'Offscreen fixture timeout at {table.title()!r}')

    try:
        table.show()
        table.setHtml(HTML)
        wait_until(lambda: table.title() == 'ready' and table.focusProxy() is not None, 10.)
        assert table.accepts() and table.testAttribute(Qt.WA_DontShowOnScreen)
        # Obtain the handle only from our newly created local widget.
        hwnd = int(table.winId())
        rect = W.RECT()
        assert C.windll.user32.GetClientRect(W.HWND(hwnd), C.byref(rect))
        size = (rect.right, rect.bottom)
        assert size == SIZE, size
        assert not send_local(hwnd, POINTS[0], (size[0]-1, size[1]))
        assert not send_local(hwnd, POINTS[0], (size[0], size[1]-1))
        assert not send_local(hwnd, (size[0], 796), size)
        for n, (x, y) in enumerate(POINTS, 1):
            assert send_local(hwnd, (x, y), size), (n, x, y)
            # ACK means the press was accepted. Verify release and the actual
            # DOM click coordinates before allowing another attempt.
            state = 'held' if n < 4 else 'discarded'
            expected = f'{state},{n},{x},{y}'
            wait_until(lambda: not table.busy and table.title() == expected)
        print('OK: 1641x860 local red dragon, 4 verified clicks, discarded only on click 4')
    finally:
        table.close()
        sip.delete(table)
        sip.delete(profile)


if __name__ == '__main__':
    verify()
