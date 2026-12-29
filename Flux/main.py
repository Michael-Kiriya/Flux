import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from engine import FORMATS, INPUTS, Cancelled, Settings, convert

STYLE = """
QWidget {color:#eef2fa; font-size:14px}
QWidget#root {background:#10141d}
QFrame#card {background:#191f2c;border:1px solid #293247;border-radius:16px}
QFrame#drop {background:#192941;border:1px dashed #527ec0;border-radius:14px}
QLabel#brand {font-size:28px;font-weight:800}
QLabel#title {font-size:18px;font-weight:700}
QLabel#dim {color:#a1aec4;font-size:13px}
QLabel#tag {color:#6ee0be;font-size:13px}
QPushButton, QComboBox, QDoubleSpinBox {background:#252f42;border:1px solid #344057;border-radius:8px;padding:9px 12px}
QPushButton:hover, QComboBox:hover {background:#30415c}
QPushButton#primary {background:#407dfa;border:none;font-weight:600;color:white;padding:12px 18px}
QPushButton#primary:hover {background:#568fff}
QPushButton#link {background:transparent;color:#91b5ff;border:0;padding:5px}
QPushButton:disabled, QWidget:disabled {color:#8591a7}
QComboBox QAbstractItemView {background:#202839;selection-background-color:#3765ba}
QTabBar::tab {color:#a9b5cb;padding:10px 24px;border-bottom:2px solid #283143}
QTabBar::tab:selected {color:#87b4ff;border-bottom:2px solid #5997ff}
QTableWidget {background:transparent;border:none;selection-background-color:#243957;outline:none}
QHeaderView::section {background:#191f2c;color:#94a3bc;border:none;border-bottom:1px solid #30394c;padding:8px 0;font-size:12px}
QToolTip {color:white;background:#202839}
QMessageBox, QFileDialog {background:#202839}
"""


def label(text, name="dim"):
    w = QLabel(text)
    w.setObjectName(name)
    return w


def button(text, slot, name=""):
    w = QPushButton(text)
    w.setObjectName(name)
    w.clicked.connect(slot)
    w.setCursor(Qt.PointingHandCursor)
    return w


def card(parent, name="card", pad=22):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(pad, pad, pad, pad)
    layout.setSpacing(12)
    parent.addWidget(frame)
    return frame, layout


def size(path):
    n = path.stat().st_size
    return f"{n / 1e6:.2f} МБ" if n >= 1e6 else f"{n / 1e3:.1f} КБ"


class Batch(QThread):
    status = Signal(int, str, str)

    def __init__(self, paths, folder, settings):
        super().__init__()
        self.paths = paths.copy()
        self.folder = folder
        self.settings = settings
        self.stop = Event()
        self.done = 0
        self.failed = 0

    def run(self):
        for i, path in enumerate(self.paths):
            if self.stop.is_set():
                break
            self.status.emit(i, "Обработка", "")
            try:

                def progress(text, i=i):
                    self.status.emit(i, text, "")

                output = convert(path, self.folder, self.settings, self.stop, progress)
                self.status.emit(i, "✓ " + size(output), str(output))
                self.done += 1
            except Cancelled:
                self.status.emit(i, "Отменено", "")
                break
            except Exception as exc:  # noqa: BLE001 - isolate failures per file
                self.status.emit(i, "Ошибка", str(exc))
                self.failed += 1


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("Flux  •  Медиаконвертер")
        self.resize(1060, 730)
        self.setMinimumSize(960, 700)
        self.setAcceptDrops(True)
        self.paths = []
        self.busy = False
        self.folder = (
            Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))
            / "Flux"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 22, 30, 22)
        root.setSpacing(18)
        header = QHBoxLayout()
        logo = QPixmap()
        logo.loadFromData(
            b'<svg width="40" height="40" xmlns="http://www.w3.org/2000/svg"><rect width="40" height="40" rx="12" fill="#407dfa"/><path d="M9 29L19 10H32L29 16H22L20 20H27L24 25H17L15 29Z" fill="white"/></svg>'
        )
        self.setWindowIcon(QIcon(logo))
        mark = QLabel()
        mark.setPixmap(logo)
        header.addWidget(mark)
        header.addWidget(label("Flux", "brand"))
        header.addSpacing(10)
        header.addWidget(label("Медиаконвертер   /   0.1.1"))
        header.addStretch()
        header.addWidget(label("●   Локальная обработка", "tag"))
        root.addLayout(header)
        self.tabs = QTabBar()
        for name in ("Видео", "Аудио", "Изображения"):
            self.tabs.addTab(name)
        root.addWidget(self.tabs, 0, Qt.AlignLeft)
        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)
        self.left, left = card(body)
        queue = QHBoxLayout()
        self.count = label("Очередь", "title")
        queue.addWidget(self.count)
        queue.addStretch()
        queue.addWidget(button("Убрать выбранные", self.remove, "link"))
        queue.addWidget(button("Очистить", self.clear, "link"))
        left.addLayout(queue)
        _, drop = card(left, "drop", 18)
        self.hint = label("")
        drop.addWidget(label("Перетащите файлы сюда", "title"), 0, Qt.AlignCenter)
        drop.addWidget(self.hint, 0, Qt.AlignCenter)
        drop.addWidget(button("＋  Выбрать файлы", self.choose), 0, Qt.AlignCenter)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Файл", "Размер", "Результат"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 105)
        self.table.setColumnWidth(2, 120)
        self.table.cellDoubleClicked.connect(self.details)
        left.addWidget(self.table, 1)
        self.info = label("Добавьте файлы для обработки")
        left.addWidget(self.info)
        self.right, right = card(body)
        self.right.setFixedWidth(318)
        right.addWidget(label("Параметры экспорта", "title"))
        self.fields = []

        def field(name, items):
            title = label(name)
            w = QComboBox()
            w.addItems(items)
            self.fields.append((title, w))
            right.addWidget(title)
            right.addWidget(w)
            return w

        self.ext = field("Формат", [])
        self.quality = field("Качество", [])
        self.edge = field(
            "Длинная сторона",
            ["Исходная", "3840 px", "1920 px", "1280 px", "854 px", "640 px"],
        )
        self.fps = field(
            "Частота кадров", ["Исходная", "24 fps", "25 fps", "30 fps", "60 fps"]
        )
        self.limit = QDoubleSpinBox()
        self.limit.setRange(0, 100000)
        self.limit.setSuffix(" МБ")
        self.limit.setSpecialValueText("Без ограничения")
        self.limit.setSingleStep(5)
        self.limit.setToolTip(
            "Максимум для каждого ролика. 1 МБ = 1 000 000 байт. При лимите качество задаёт битрейт звука."
        )
        self.fields.append((label("Размер до, на файл"), self.limit))
        right.addWidget(self.fields[-1][0])
        right.addWidget(self.limit)
        right.addStretch()
        self.action = button("Начать обработку", self.start, "primary")
        right.addWidget(self.action)
        bottom = QHBoxLayout()
        bottom.addWidget(label("Сохранить в"))
        self.location = label("", "path")
        bottom.addWidget(self.location, 1)
        self.pick = button("Изменить", self.destination, "link")
        bottom.addWidget(self.pick)
        bottom.addWidget(button("Открыть папку", self.open_folder))
        root.addLayout(bottom)
        self.display_folder()
        self.tabs.currentChanged.connect(self.mode)
        self.ext.currentTextChanged.connect(self.adjust)
        self.mode(0)

    def display_folder(self):
        self.location.setText(
            self.fontMetrics().elidedText(str(self.folder), Qt.ElideMiddle, 480)
        )
        self.location.setToolTip(str(self.folder))

    def mode(self, m):
        self.ext.clear()
        self.ext.addItems([x.upper() for x in FORMATS[m]])
        self.hint.setText(
            (
                "MP4, MOV, MKV, AVI, WebM, M4V",
                "Аудиофайлы или видео для извлечения звука",
                "PNG, JPEG, WebP, BMP, TIFF, AVIF",
            )[m]
        )
        self.quality.clear()
        self.quality.addItems(
            ["128 кбит/с", "192 кбит/с", "256 кбит/с"]
            if m == 1
            else ["Экономное", "Сбалансированное", "Высокое"]
        )
        self.quality.setCurrentIndex(1)
        for i in range(2, 5):
            for w in self.fields[i]:
                w.setVisible(m == 0 or (m == 2 and i == 2))
        self.clear()
        self.adjust()

    def adjust(self):
        self.quality.setEnabled(
            self.ext.currentText() not in ("WAV", "FLAC", "PNG", "BMP")
        )

    def choose(self):
        types = " ".join("*." + x for x in INPUTS[self.tabs.currentIndex()])
        self.add(
            QFileDialog.getOpenFileNames(
                self, "Добавить файлы", "", f"Медиа ({types})"
            )[0]
        )

    def dragEnterEvent(self, e):
        if not self.busy and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if not self.busy:
            self.add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def add(self, names):
        skipped = 0
        for name in names:
            p = Path(name)
            if (
                not p.is_file()
                or p in self.paths
                or p.suffix.lower()[1:] not in INPUTS[self.tabs.currentIndex()]
            ):
                skipped += 1
                continue
            row = len(self.paths)
            self.paths.append(p)
            self.table.insertRow(row)
            for col, text in enumerate((p.name, size(p), "Ожидает")):
                item = QTableWidgetItem(text)
                item.setToolTip(str(p))
                self.table.setItem(row, col, item)
        self.refresh()
        if skipped:
            self.info.setText(
                f"Пропущено файлов: {skipped} (повтор или неподходящий формат)"
            )

    def refresh(self):
        self.count.setText(f"Очередь  ·  {len(self.paths)}")
        self.info.setText(
            "Смена режима очистит очередь"
            if self.paths
            else "Добавьте файлы для обработки"
        )

    def clear(self):
        self.paths.clear()
        self.table.setRowCount(0)
        self.refresh()

    def remove(self):
        for i in sorted(
            [x.row() for x in self.table.selectionModel().selectedRows()], reverse=True
        ):
            self.table.removeRow(i)
            self.paths.pop(i)
        self.refresh()

    def destination(self):
        path = QFileDialog.getExistingDirectory(
            self, "Папка экспорта", str(self.folder.parent)
        )
        if path:
            self.folder = Path(path)
            self.display_folder()

    def open_folder(self):
        try:
            self.folder.mkdir(exist_ok=True, parents=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))
        except OSError as exc:
            QMessageBox.warning(self, "Папка", str(exc))

    def status(self, row, text, detail):
        item = self.table.item(row, 2)
        item.setText(text)
        item.setToolTip(detail)
        item.setForeground(
            Qt.GlobalColor.white
            if not detail
            else QColor("#ff9090" if text == "Ошибка" else "#6ee0be")
        )

    def details(self, row, col):
        item = self.table.item(row, 2)
        if item.text() == "Ошибка":
            QMessageBox.warning(self, "Ошибка обработки", item.toolTip())

    def lock(self, busy):
        self.busy = busy
        for w in (self.tabs, self.left, self.pick, *[x[1] for x in self.fields]):
            w.setEnabled(not busy)
        self.action.setText("Остановить" if busy else "Начать обработку")
        if not busy:
            self.adjust()

    def start(self):
        if self.busy:
            self.worker.stop.set()
            self.action.setText("Остановка…")
            return
        if not self.paths:
            self.choose()
            return
        settings = Settings(
            self.tabs.currentIndex(),
            self.ext.currentText().lower(),
            self.quality.currentIndex(),
            [0, 3840, 1920, 1280, 854, 640][self.edge.currentIndex()],
            self.limit.value(),
            [0, 24, 25, 30, 60][self.fps.currentIndex()],
        )
        for row in range(len(self.paths)):
            self.status(row, "Ожидает", "")
        self.lock(True)
        self.info.setText("Идёт обработка…")
        self.worker = Batch(self.paths, self.folder, settings)
        self.worker.status.connect(self.status)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def finished(self):
        self.lock(False)
        text = f"Готово: {self.worker.done} из {len(self.paths)}"
        if self.worker.failed:
            text += f"   ·   Ошибок: {self.worker.failed}. Дважды нажмите на строку для подробностей."
        self.info.setText(text)

    def closeEvent(self, event):
        if self.busy:
            self.worker.stop.set()
            self.info.setText("Остановка… Закройте окно после завершения.")
            event.ignore()
        else:
            event.accept()


def application():
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI" if sys.platform == "win32" else "Inter"))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    return app


if __name__ == "__main__":
    app = application()
    window = Window()
    window.show()
    sys.exit(app.exec())
