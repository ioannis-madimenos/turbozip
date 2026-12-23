#!/usr/bin/env python3
"""TurboZip desktop app. Needs PySide6 (pip install -r requirements.txt) and
turbozip.py in the same folder. Run either file to start it."""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import time
from collections import deque

from PySide6.QtCore import (QAbstractTableModel, QBuffer, QByteArray, QEasingCurve,
                            QItemSelectionModel, QModelIndex, QObject,
                            QRectF, QSettings, QSize, QStandardPaths, QStorageInfo,
                            Qt, QTimer, QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QImageReader, QKeySequence,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap,
                           QShortcut)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup,
                               QCheckBox, QDialog, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QTableView,
                               QToolButton, QVBoxLayout, QWidget)

import turbozip as tz

# --------------------------------------------------------------------------
# Look
# --------------------------------------------------------------------------
LIGHT = dict(bg="#EFF1EE", card="#FFFFFF", raised="#F6F7F5", line="#D9DDD7",
             ink="#18201C", soft="#5B665F", accent="#F2B51D", accent_hi="#FFC637",
             on_accent="#231A00", select="#FCEFC9", link="#7A5600",
             good="#1F7A4D", bad="#B3372B", track="#DDE1DB")
DARK = dict(bg="#141816", card="#1D2320", raised="#262D29", line="#343D38",
            ink="#EDF1EE", soft="#9DA9A2", accent="#F2B51D", accent_hi="#FFCB4A",
            on_accent="#231A00", select="#43391B", link="#F5C750",
            good="#62C793", bad="#F08A7C", track="#38423C")
theme = dict(LIGHT)

STYLE = """
* {{ color: {ink}; font-size: 14px; }}
QMainWindow, #root, QDialog, QMessageBox {{ background: {bg}; }}
QToolTip {{ background: {card}; color: {ink}; border: 1px solid {line}; padding: 4px; }}
#card {{ background: {card}; border: 1px solid {line}; border-radius: 12px; }}
#wordmark {{ font-size: 18px; font-weight: 700; }}
#title {{ font-size: 21px; font-weight: 650; }}
#heading {{ font-weight: 600; }}
#soft {{ color: {soft}; }}
#small {{ color: {soft}; font-size: 13px; }}
#good {{ color: {good}; font-weight: 600; }}
#bad {{ color: {bad}; font-weight: 600; }}
QPushButton {{ background: {card}; border: 1px solid {line}; border-radius: 8px;
    padding: 0 14px; min-height: 34px; }}
QPushButton:hover {{ background: {raised}; }}
QPushButton:pressed {{ background: {track}; }}
QPushButton:focus, QToolButton:focus {{ border: 2px solid {accent}; }}
QPushButton:disabled {{ color: {soft}; background: {raised}; }}
#primary {{ background: {accent}; border: 1px solid {accent}; color: {on_accent};
    font-weight: 650; min-height: 42px; }}
#primary:hover {{ background: {accent_hi}; }}
#primary:focus {{ border: 2px solid {ink}; }}
#primary:disabled {{ background: {track}; border-color: {track}; color: {soft}; }}
#segments {{ background: {track}; border-radius: 10px; }}
#segment {{ background: transparent; border: 2px solid transparent; border-radius: 8px;
    min-height: 28px; padding: 0 12px; }}
#segment:hover {{ background: {raised}; }}
#segment:checked {{ background: {card}; font-weight: 600; }}
#segment:focus {{ border: 2px solid {accent}; }}
QToolButton {{ background: transparent; border: 2px solid transparent;
    border-radius: 8px; padding: 5px; }}
QToolButton:hover {{ background: {raised}; }}
#crumb {{ background: transparent; border: 2px solid transparent; padding: 0 5px;
    min-height: 24px; color: {link}; }}
#crumb:hover {{ background: {raised}; }}
#crumb:disabled {{ color: {ink}; font-weight: 600; }}
QLineEdit {{ background: {raised}; border: 1px solid {line}; border-radius: 8px;
    padding: 0 10px; min-height: 34px; selection-background-color: {accent};
    selection-color: {on_accent}; }}
QLineEdit:focus {{ border: 2px solid {accent}; padding: 0 9px; }}
#tip {{ background: {select}; border-radius: 10px; }}
QScrollArea, #plain {{ background: transparent; border: none; }}
#more {{ background: transparent; border: 2px solid transparent; text-align: left;
    padding: 0; color: {link}; font-weight: 600; }}
#more:hover {{ background: {raised}; }}
#more:focus {{ border: 2px solid {accent}; }}
QPlainTextEdit {{ background: {card}; border: 1px solid {line}; border-radius: 8px;
    padding: 6px; selection-background-color: {accent}; selection-color: {on_accent}; }}
QListWidget, QTableView {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 8px; }}
QListWidget::item:selected {{ background: {select}; }}
#side::item {{ padding: 0 6px; }}
QTableView {{ selection-background-color: {select}; selection-color: {ink}; }}
QTableView::item {{ border: none; padding: 0 8px; }}
QTableView::item:selected {{ background: {select}; color: {ink}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; border: none; color: {soft};
    border-bottom: 1px solid {line}; padding: 7px 8px; font-size: 13px; }}
QHeaderView::up-arrow, QHeaderView::down-arrow {{ image: none; width: 0; height: 0; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {track}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {soft}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page,
QScrollBar::sub-page {{ background: none; height: 0; width: 0; }}
"""

ICONS = {
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M13.5 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.500z M13.500 3v5.500H19"/>',
    "archive": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M12 3v2m0 2v2m0 2v2"/><rect x="10.200" y="14.500" width="3.600" height="3.600" rx="1"/>',
    "eye": '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="2.800"/>',
    "down": '<path d="M6 9.500l6 6 6-6"/>',
    "right": '<path d="M9.500 6l6 6-6 6"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "left": '<path d="M14.500 6l-6 6 6 6"/>',
    "edit": '<path d="M4 20l1-4.500L16 4.500l3.500 3.500L8.500 19z"/>',
    "home": '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4.500v-6h-5v6H5a1 1 0 0 1-1-1z"/>',
    "drive": '<rect x="3" y="7" width="18" height="10" rx="2"/><path d="M16.500 12h.6M6.500 12h5"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M15.500 15.500L20 20"/>',
    "system": '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="COLOR"/>',
    "light": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2m0 14v2M3 12h2m14 0h2M5.600 5.600L7 7m10 10l1.400 1.400M18.400 5.600L17 7M7 17l-1.400 1.400"/>',
    "dark": '<path d="M20 14.500A8.500 8.500 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z"/>',
}


def pixmap(name, color, size):
    ratio = QApplication.primaryScreen().devicePixelRatio()
    image = QPixmap(round(size * ratio), round(size * ratio))
    image.fill(Qt.transparent)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.700" stroke-linecap="round" '
           f'stroke-linejoin="round">{ICONS[name].replace("COLOR", color)}</svg>')
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(name, color=None, size=20):
    return QIcon(pixmap(name, color or theme["soft"], size))


def app_icon():
    result = QIcon()
    for size in (16, 32, 48, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 64, size / 64)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F2B51D"))
        p.drawRoundedRect(QRectF(4, 4, 56, 56), 14, 14)
        p.setBrush(QColor("#231A00"))
        for i in range(4):                    # interlocking zipper teeth
            p.drawRoundedRect(QRectF(22 if i % 2 else 31, 12 + i * 7, 11, 4), 1.5, 1.5)
        p.drawRoundedRect(QRectF(25, 41, 14, 14), 4, 4)
        p.setBrush(QColor("#F2B51D"))
        p.drawRoundedRect(QRectF(30, 46, 4, 5), 1.5, 1.5)
        p.end()
        result.addPixmap(image)
    return result


def label(text="", name="", wrap=False):
    made = QLabel(text)
    made.setTextFormat(Qt.PlainText)          # file names are never markup
    made.setObjectName(name)
    made.setWordWrap(wrap)
    return made


def button(text, action, name="", tip=""):
    made = QPushButton(text)
    made.setObjectName(name)
    made.setFocusPolicy(Qt.TabFocus)          # outline for keyboard use only
    made.setCursor(Qt.PointingHandCursor)
    made.setToolTip(tip)
    made.clicked.connect(lambda: action())
    return made


def card():
    made = QFrame()
    made.setObjectName("card")
    return made


def plural(count, word):
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def duration(seconds):
    if seconds < 10:
        return f"{seconds:.1f} s"
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{int(seconds // 60)} min {int(seconds % 60)} s"
    return f"{int(seconds // 3600)} h {int(seconds % 3600 // 60)} min"


def free_name(path, extension=""):
    """`path` with a number added if something is already there."""
    candidate, number = path + extension, 2
    while os.path.lexists(candidate):
        candidate, number = f"{path} ({number}){extension}", number + 1
    return candidate


class PathLabel(QLabel):
    """One line that shortens long paths in the middle."""

    def __init__(self, name="small"):
        super().__init__()
        self.full = ""
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def show_path(self, text):
        self.full = text
        self.setToolTip(text)
        self.fit()

    def fit(self):
        self.setText(self.fontMetrics().elidedText(self.full, Qt.ElideMiddle,
                                                   max(self.width() - 2, 20)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Choice(QPushButton):
    """One line of a tall list of choices, with a note at the right."""

    def __init__(self, name):
        super().__init__()
        self.name, self.note = name, ""
        self.setAccessibleName(name)

    def show_note(self, note):
        self.note = note
        self.setAccessibleDescription(note)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)             # the background; the text comes here
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, live = self.isChecked(), self.isEnabled()
        ring = QRectF(12, self.height() / 2 - 7, 14, 14)
        p.setPen(QPen(QColor(theme["link" if on and live else "soft"]), 1.6))
        p.drawEllipse(ring)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme["link" if live else "soft"]))
            p.drawEllipse(ring.adjusted(3.5, 3.5, -3.5, -3.5))
        p.setPen(QColor(theme["ink" if live else "soft"]))
        p.drawText(self.rect().adjusted(36, 0, -12, 0), Qt.AlignVCenter, self.name)
        p.setPen(QColor(theme["ink" if on and live else "soft"]))
        p.drawText(self.rect().adjusted(36, 0, -12, 0),
                   Qt.AlignVCenter | Qt.AlignRight, self.note)


class Segments(QFrame):
    """A row of choices where exactly one is active."""
    changed = Signal(int)

    def __init__(self, names, tips=(), tall=False):
        super().__init__()
        self.setObjectName("segments")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        row = QVBoxLayout(self) if tall else QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, name in enumerate(names):
            made = Choice(name) if tall else QPushButton(name)
            made.setObjectName("segment")
            made.setCheckable(True)
            made.setFocusPolicy(Qt.TabFocus)
            made.setCursor(Qt.PointingHandCursor)
            if tips:
                made.setToolTip(tips[i])
            self.group.addButton(made, i)
            row.addWidget(made, 1)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(lambda i, on: on and self.changed.emit(i))

    def value(self):
        return self.group.checkedId()

    def choose(self, index):
        self.group.button(index).setChecked(True)


class Switch(QCheckBox):
    """A check box drawn as an on/off switch."""

    def __init__(self, text):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 52, 30)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, middle = self.isChecked(), self.height() / 2
        if not self.isEnabled():
            p.setOpacity(0.5)
        body = QRectF(1.5, middle - 10, 36, 20)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme["ink"]), 2))
        else:
            p.setPen(QPen(QColor(theme["accent" if on else "soft"]), 1))
        p.setBrush(QColor(theme["accent" if on else "raised"]))
        p.drawRoundedRect(body, 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme["on_accent" if on else "soft"]))
        p.drawEllipse(QRectF(body.right() - 17 if on else body.left() + 3,
                             middle - 7, 14, 14))
        p.setPen(QColor(theme["ink"]))
        p.drawText(self.rect().adjusted(48, 0, 0, 0), Qt.AlignVCenter, self.text())


class PasswordField(QLineEdit):
    """Hides what is typed, with an eye button to show it."""

    def __init__(self, hint):
        super().__init__()
        self.setPlaceholderText(hint)
        self.setAccessibleName("Password")
        self.setEchoMode(QLineEdit.Password)
        self.eye = self.addAction(QIcon(), QLineEdit.TrailingPosition)
        self.eye.setToolTip("Show or hide the password")
        self.eye.triggered.connect(lambda: self.setEchoMode(
            QLineEdit.Normal if self.echoMode() == QLineEdit.Password
            else QLineEdit.Password))


class SizeBar(QWidget):
    """Progress while working; afterwards, the archive's share of the original."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self.value = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.show_value)

    def show_value(self, value):
        self.value = value
        self.update()

    def set(self, value):
        self.motion.stop()
        self.show_value(value)

    def glide(self, value):
        self.motion.stop()
        self.motion.setDuration(650)
        self.motion.setStartValue(float(self.value))
        self.motion.setEndValue(float(value))
        self.motion.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(area, 6, 6)
        p.setClipPath(shape)
        p.fillRect(area, QColor(theme["track"]))
        if self.value > 0:
            area.setWidth(max(area.width() * min(self.value, 1), 4))
            p.fillRect(area, QColor(theme["accent"]))


# --------------------------------------------------------------------------
# Background work
# --------------------------------------------------------------------------
class Task(QObject):
    """Runs one function in a thread; its signals arrive in the window's thread."""
    progress = Signal(object)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, function):
        super().__init__()
        self.function, self.cancel, self.last = function, threading.Event(), 0.0
        self.error = None
        self.thread_ = threading.Thread(target=self.work, daemon=True)

    def start(self):
        self.thread_.start()
        return self

    def report(self, *values):
        now = time.monotonic()
        if now - self.last > 0.04 or values[0] == values[1]:
            self.last = now
            self.progress.emit(values)

    def work(self):
        try:
            signal, value = self.done, (self.function(self),)
        except tz.Cancelled:
            signal, value = self.cancelled, ()
        except Exception as error:            # shown to the user
            self.error = error
            signal, value = self.failed, (str(error) or repr(error),)
        try:
            signal.emit(*value)
        except RuntimeError:
            pass                              # the window has been closed


class Row:
    __slots__ = ("name", "path", "folder", "size", "packed", "date", "count",
                 "info")

    def __init__(self, name, path, folder, size=0, packed=0, date=None,
                 info=None):
        self.name, self.path, self.folder = name, path, folder
        self.size, self.packed, self.date, self.count = size, packed, date, 0
        self.info = info


class Listing:
    """An archive's contents, arranged by folder."""

    def __init__(self, path):
        infos = tz.read_directory(path)
        self.locked = any(i.flag_bits & 1 for i in infos)
        self.path, self.top = path, ""
        self.root = Row("", "", True)
        self.rows, self.children, self.files = {"": self.root}, {"": []}, []
        for info in infos:
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name.endswith("/"):
                self.folder(name.rstrip("/") + "/").date = info.date_time
                continue
            parent = self.folder(name.rpartition("/")[0] + "/" if "/" in name else "")
            row = Row(name.rpartition("/")[2], name, False, info.file_size,
                      info.compress_size, info.date_time, info)
            self.children[parent.path].append(row)
            self.files.append(row)
            while True:
                parent.size += row.size
                parent.packed += row.packed
                parent.count += 1
                if parent is self.root:
                    break
                parent = self.rows[self.above(parent.path)]
        first = self.children[""]
        if len(first) == 1 and first[0].folder:
            try:                              # the one folder that holds everything
                self.top = "".join(tz.safe_parts(first[0].path))
            except tz.TurboZipError:
                pass

    @staticmethod
    def above(path):
        head = path.rstrip("/").rpartition("/")[0] if path.strip("/") else ""
        return head + "/" if head else ""

    def folder(self, path):
        found = self.rows.get(path)
        if found:
            return found
        missing = []
        while path not in self.rows:
            missing.append(path)
            path = self.above(path)
        for path in reversed(missing):
            row = Row(path.rstrip("/").rpartition("/")[2] or "/", path, True)
            self.rows[path], self.children[path] = row, []
            self.children[self.above(path)].append(row)
        return self.rows[path]


class ArchiveModel(QAbstractTableModel):
    HEADERS = ("Name", "Size", "Packed", "Modified")

    def __init__(self):
        super().__init__()
        self.rows, self.flat, self.column, self.order = [], False, 0, Qt.AscendingOrder

    def show_rows(self, rows, flat=False):
        self.beginResetModel()
        self.rows, self.flat = list(rows), flat
        self.arrange()
        self.endResetModel()

    def name_key(self, row):
        return row.name.casefold()

    def arrange(self):
        keys = (self.name_key, lambda r: r.size, lambda r: r.packed,
                lambda r: r.date or ())
        self.rows.sort(key=keys[0])
        self.rows.sort(key=keys[self.column], reverse=self.order == Qt.DescendingOrder)
        self.rows.sort(key=lambda r: not r.folder)

    def sort(self, column, order=Qt.AscendingOrder):
        self.column, self.order = column, order
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        picked = [(self.rows[i.row()], i.column()) for i in old]
        self.arrange()
        places = {id(row): i for i, row in enumerate(self.rows)} if old else {}
        self.changePersistentIndexList(
            old, [self.index(places[id(r)], c) for r, c in picked])
        self.layoutChanged.emit()
        self.headerDataChanged.emit(Qt.Horizontal, 0, 3)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 4

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                arrow = " \u2191" if self.order == Qt.AscendingOrder else " \u2193"
                return self.HEADERS[section] + (arrow if section == self.column else "")
            if role == Qt.TextAlignmentRole:
                return int((Qt.AlignRight if section in (1, 2) else Qt.AlignLeft)
                           | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        row, column = self.rows[index.row()], index.column()
        if role == Qt.DisplayRole:
            if column == 0:
                return row.path if self.flat else row.name
            if column in (1, 2):
                return tz.human(row.packed if column == 2 else row.size)
            return "{:04}-{:02}-{:02} {:02}:{:02}".format(*row.date) if row.date else ""
        if role == Qt.DecorationRole and column == 0:
            return self.folder_icon if row.folder else self.file_icon
        if role == Qt.TextAlignmentRole and column in (1, 2):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole and column:
            return QColor(theme["soft"])
        if role == Qt.ToolTipRole and column == 0:
            return row.path
        return None


def file_table(model, enter, up):
    """The table for the contents of a folder or an archive."""
    table = QTableView()
    table.setModel(model)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.ElideMiddle)
    table.setTabKeyNavigation(False)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(34)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setSectionResizeMode(0, QHeaderView.Stretch)
    for i, width in ((1, 105), (2, 105), (3, 160)):
        header.setSectionResizeMode(i, QHeaderView.Fixed)
        header.resizeSection(i, width)
    header.setSortIndicator(0, Qt.AscendingOrder)
    table.setSortingEnabled(True)
    table.doubleClicked.connect(enter)
    for keys, action in ((Qt.Key_Return, lambda: enter(table.currentIndex())),
                         (Qt.Key_Enter, lambda: enter(table.currentIndex())),
                         (Qt.Key_Backspace, up)):
        shortcut = QShortcut(QKeySequence(keys), table)
        shortcut.setContext(Qt.WidgetShortcut)
        shortcut.activated.connect(action)
    return table


def clear_row(layout):
    while layout.count():
        old = layout.takeAt(0).widget()
        if old:
            old.hide()                        # deletion itself happens later
            old.deleteLater()


def fill_crumbs(layout, steps, go):
    """Show the way to a folder; every step but the last can be clicked."""
    clear_row(layout)
    if len(steps) > 5:
        steps = steps[:1] + [("...", steps[-4][1])] + steps[-3:]
    for i, (name, target) in enumerate(steps):
        if i:
            layout.addWidget(label("/", "small"))
        short = name if len(name) < 32 else name[:30] + "..."
        step = button(short.replace("&", "&&"), lambda t=target: go(t), "crumb")
        step.setAutoDefault(False)
        step.setEnabled(i < len(steps) - 1)
        layout.addWidget(step)
    layout.addStretch()


# --------------------------------------------------------------------------
# Choosing files and folders
# --------------------------------------------------------------------------
def is_hidden(entry):
    if entry.name.startswith("."):
        return True
    try:
        return os.name == "nt" and bool(
            entry.stat(follow_symlinks=False).st_file_attributes & 2)
    except OSError:
        return False


def disk_row(entry):
    """A table row for something on the disk."""
    folder, size, date = False, 0, None
    try:
        folder = entry.is_dir()
        info = entry.stat()
        size = 0 if folder else info.st_size
        date = tuple(time.localtime(info.st_mtime)[:5])
    except (OSError, ValueError, OverflowError):
        pass                                  # such as a broken link
    return Row(entry.name, entry.path, folder, size, 0, date)


def fits(row, kind):
    return (row.folder or kind == "items"
            or kind == "archive" and row.name.lower().endswith(".zip"))


def search_folder(task, top, words, kind, hidden, limit=1000, seconds=8):
    """Find names below a folder, nearest first. Returns (rows, whether all)."""
    rows, waiting, end = [], deque([top]), time.monotonic() + seconds
    while waiting:
        try:
            with os.scandir(waiting.popleft()) as listing:
                for entry in listing:
                    tz.check_cancel(task.cancel)
                    if not hidden and is_hidden(entry):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        waiting.append(entry.path)
                    name = entry.name.casefold()
                    if all(w in name for w in words):
                        row = disk_row(entry)
                        if fits(row, kind):
                            rows.append(row)
                    if len(rows) >= limit or time.monotonic() > end:
                        return rows, False
        except OSError:
            continue                          # not allowed to look there
    return rows, True


def find_places(recent):
    """Return [(heading, [(name, path, icon, hint)])] for the side list."""
    named, seen = [], set()
    home = os.path.expanduser("~")
    where = QStandardPaths.StandardLocation
    for name, path in [("Home", home)] + [
            (name, QStandardPaths.writableLocation(place)) for name, place in (
                ("Desktop", where.DesktopLocation), ("Documents", where.DocumentsLocation),
                ("Downloads", where.DownloadLocation), ("Pictures", where.PicturesLocation),
                ("Music", where.MusicLocation), ("Videos", where.MoviesLocation))]:
        path = os.path.normpath(path) if path else ""
        if path and path not in seen and os.path.isdir(path):
            seen.add(path)
            named.append((name, path, "home" if name == "Home" else "folder", path))
    drives = []
    for drive in QStorageInfo.mountedVolumes():
        path = os.path.normpath(drive.rootPath())
        if path == "/":
            name = "This computer"
        elif os.name == "nt" or path.startswith(("/media/", "/run/media/", "/mnt/",
                                                 "/Volumes/")):
            name = drive.displayName()
            if os.name == "nt" and path not in name:
                name = f"{name} ({path[:2]})"
        else:
            continue                          # belongs to the system
        if drive.isReady() and path not in seen:
            seen.add(path)
            drives.append((name, path, "drive", f"{path}\n{tz.human(drive.bytesAvailable())}"
                           f" free of {tz.human(drive.bytesTotal())}"))
    latest = [(os.path.basename(p), p, "folder", p) for p in recent
              if p not in seen and os.path.isdir(p)]
    return [("Places", named), ("Recent", latest[:5]), ("Drives", drives)]


class DiskModel(ArchiveModel):
    """Files on the disk, in the same table as the contents of an archive."""
    base = ""

    def name_key(self, row):                  # photo 2 comes before photo 10
        return [int(part) if part.isdecimal() else part
                for part in re.split(r"(\d+)", row.name.casefold())]

    def data(self, index, role=Qt.DisplayRole):
        row = self.rows[index.row()]
        if role == Qt.DisplayRole and index.column() == 0 and self.flat:
            return os.path.relpath(row.path, self.base)
        if role == Qt.DisplayRole and index.column() == 1 and row.folder:
            return ""
        if role == Qt.DecorationRole and index.column() == 0 and not row.folder \
                and row.name.lower().endswith(".zip"):
            return self.archive_icon
        return super().data(index, role)


class Picker(QDialog):
    """Chooses files and folders together, one archive, or one folder.

    kind is "items", "archive" or "folder"; verb is the word on the main button.
    """

    def __init__(self, window, kind, title, verb, start):
        super().__init__(window)
        self.kind, self.verb, self.settings = kind, verb, window.settings
        self.chosen, self.here, self.rows, self.others = [], "", [], 0
        self.problem = ""
        self.back, self.forward = [], []
        self.loading = self.searching = self.finding = None
        self.setWindowTitle(title)
        space = self.screen().availableGeometry()
        self.setMinimumSize(700, 440)
        size = self.settings.value("picker_size")
        size = size if isinstance(size, QSize) else QSize(900, 600)
        self.resize(min(size.width(), space.width()),
                    min(size.height(), space.height() - 40))
        page = QVBoxLayout(self)
        page.setContentsMargins(16, 14, 16, 16)
        page.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(4)
        self.back_button = self.tool("left", "Back (Alt+Left)", self.go_back)
        self.forward_button = self.tool("right", "Forward (Alt+Right)", self.go_forward)
        self.up_button = self.tool("up", "Up one folder (Backspace)", self.up)
        for made in (self.back_button, self.forward_button, self.up_button):
            top.addWidget(made)
        self.place = QStackedWidget()
        self.place.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        crumbs = QWidget()
        self.crumbs = QHBoxLayout(crumbs)
        self.crumbs.setContentsMargins(4, 0, 0, 0)
        self.crumbs.setSpacing(0)
        self.typed = QLineEdit()
        self.typed.setAccessibleName("Path")
        self.typed.setPlaceholderText("Type or paste a path, then press Enter")
        self.typed.returnPressed.connect(self.go_typed)
        self.place.addWidget(crumbs)
        self.place.addWidget(self.typed)
        top.addWidget(self.place, 1)
        top.addWidget(self.tool("edit", "Type a path (Ctrl+L)", self.type_path))
        top.addSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search here and below")
        self.search.setAccessibleName("Search this folder and the folders in it")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(220)
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.wait = QTimer(self, singleShot=True, interval=200)
        self.wait.timeout.connect(self.show_rows)
        self.search.textChanged.connect(lambda _: self.wait.start())
        self.search.returnPressed.connect(self.first_result)
        top.addWidget(self.search)
        page.addLayout(top)

        middle = QHBoxLayout()
        middle.setSpacing(12)
        self.side = QListWidget()
        self.side.setObjectName("side")
        self.side.setFixedWidth(180)
        self.side.setIconSize(QSize(18, 18))
        self.side.setTextElideMode(Qt.ElideMiddle)
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side.setAccessibleName("Places")
        self.side.itemClicked.connect(self.go_side)
        self.side.itemActivated.connect(self.go_side)
        middle.addWidget(self.side)
        frame = card()
        inside = QVBoxLayout(frame)
        inside.setContentsMargins(8, 4, 8, 8)
        self.model = DiskModel()
        self.model.folder_icon = icon("folder", theme["link"])
        self.model.file_icon = icon("file")
        self.model.archive_icon = icon("archive", theme["link"])
        self.table = file_table(self.model, self.enter, self.up)
        self.table.setAccessibleName("Files and folders")
        self.table.setColumnHidden(2, True)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(3, 150)
        if kind != "items":
            self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        if kind == "folder":
            self.table.setColumnHidden(1, True)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self.refresh())
        self.nothing = label("", "soft", True)
        self.nothing.setAlignment(Qt.AlignCenter)
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.nothing)
        inside.addWidget(self.content)
        middle.addWidget(frame, 1)
        page.addLayout(middle, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.hidden = Switch("Hidden files")
        self.hidden.setToolTip("Show hidden files and folders (Ctrl+H)")
        self.hidden.setChecked(self.settings.value("show_hidden", "false")
                               in ("true", True))
        self.hidden.toggled.connect(lambda _: self.reload())
        bottom.addWidget(self.hidden)
        self.note = PathLabel()
        bottom.addSpacing(8)
        bottom.addWidget(self.note, 1)
        if kind == "items":
            self.every = button("Select all", self.select_all, "", "Ctrl+A")
            bottom.addWidget(self.every)
        if kind == "folder":
            bottom.addWidget(button("New folder", self.make_folder, "", "Ctrl+Shift+N"))
        bottom.addWidget(button("Cancel", lambda: self.done(0)))
        self.go = button(verb, self.finish, "primary", "Ctrl+Return")
        self.go.setMinimumWidth(150)
        bottom.addWidget(self.go)
        page.addLayout(bottom)
        for made in self.findChildren(QPushButton):
            made.setAutoDefault(False)        # Enter belongs to the list and the fields

        for keys, action in (("Alt+Left", self.go_back), ("Alt+Right", self.go_forward),
                             ("Alt+Up", self.up), ("Ctrl+L", self.type_path),
                             ("Ctrl+F", self.search.setFocus), ("F5", self.reload),
                             ("Ctrl+H", self.hidden.toggle),
                             ("Ctrl+Return", self.finish), ("Ctrl+Enter", self.finish),
                             ("Ctrl+Shift+N", self.make_folder)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)
        self.show_places()
        while start and not os.path.isdir(start) and os.path.dirname(start) != start:
            start = os.path.dirname(start)    # it may have been removed since
        self.go_to(start or os.path.expanduser("~"))
        self.table.setFocus()

    @staticmethod
    def ask(window, kind, title, verb, start=""):
        """Show the window and return the chosen paths, [] when cancelled."""
        picker = Picker(window, kind, title, verb,
                        start or str(window.settings.value("folder") or ""))
        chosen = picker.chosen if picker.exec() else []
        picker.deleteLater()
        return chosen

    def tool(self, picture, tip, action):
        made = QToolButton()
        made.setIcon(icon(picture))
        made.setIconSize(QSize(20, 20))
        made.setToolTip(tip)
        made.setAccessibleName(tip.partition(" (")[0])
        made.setFocusPolicy(Qt.TabFocus)
        made.clicked.connect(lambda: action())
        return made

    # The side list
    def show_places(self):
        saved = self.settings.value("folders") or []
        saved = [saved] if isinstance(saved, str) else list(saved)
        task = self.finding = Task(lambda _: find_places(saved))

        def finish(groups):
            if self.finding is not task:
                return
            self.finding = None
            for heading, places in groups:
                if places:
                    item = QListWidgetItem(heading, self.side)
                    item.setFlags(Qt.NoItemFlags)
                    item.setForeground(QColor(theme["soft"]))
                    item.setSizeHint(QSize(0, 30))
                for name, path, picture, hint in places:
                    item = QListWidgetItem(icon(picture, theme["link"]), name, self.side)
                    item.setData(Qt.UserRole, path)
                    item.setToolTip(hint)
                    item.setSizeHint(QSize(0, 34))
            self.mark_place()

        task.done.connect(finish)
        task.start()

    def go_side(self, item):
        if item.data(Qt.UserRole):
            self.go_to(item.data(Qt.UserRole))

    def mark_place(self):
        self.side.clearSelection()
        for i in range(self.side.count()):
            if self.side.item(i).data(Qt.UserRole) == self.here:
                self.side.item(i).setSelected(True)

    # Moving around
    def go_to(self, path, select=(), history=None):
        """Open a folder. The window keeps working if that takes long."""
        path, hidden, kind = os.path.abspath(path), self.hidden.isChecked(), self.kind
        self.stop_search()

        def look(_):
            rows, others = [], 0
            with os.scandir(path) as listing:
                for entry in listing:
                    if hidden or not is_hidden(entry):
                        row = disk_row(entry)
                        if fits(row, kind):
                            rows.append(row)
                        else:
                            others += 1
            return rows, others

        task = self.loading = Task(look)
        self.note.show_path("Opening...")

        def arrive(rows, others, problem=""):
            if self.loading is not task:      # another folder was asked for since
                return
            self.loading = None
            if history is None and self.here and self.here != path:
                self.back.append(self.here)
                self.forward.clear()
            elif history is not None:
                history()
            self.here, self.rows, self.others, self.problem = path, rows, others, problem
            self.place.setCurrentIndex(0)
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
            self.wait.stop()
            home, steps = os.path.expanduser("~"), []
            step = path
            while step != home and os.path.dirname(step) != step:
                steps.append((os.path.basename(step), step))
                step = os.path.dirname(step)
            steps.append(("Home" if step == home else
                          "This computer" if step == "/" else step, step))
            fill_crumbs(self.crumbs, steps[::-1], self.go_to)
            self.back_button.setEnabled(bool(self.back))
            self.forward_button.setEnabled(bool(self.forward))
            self.up_button.setEnabled(os.path.dirname(path) != path)
            self.mark_place()
            self.show_rows(select)

        def fail(message):
            error = task.error
            arrive([], 0, "You do not have permission to open this folder."
                   if isinstance(error, PermissionError) else
                   "This folder no longer exists." if isinstance(error, FileNotFoundError)
                   else f"This folder cannot be opened: "
                        f"{getattr(error, 'strerror', None) or message}")

        task.done.connect(lambda found: arrive(*found))
        task.failed.connect(fail)
        task.start()

    def go_back(self):
        if self.back:
            def moved():
                self.forward.append(self.here)
                self.back.pop()
            self.go_to(self.back[-1], [self.here], moved)

    def go_forward(self):
        if self.forward:
            def moved():
                self.back.append(self.here)
                self.forward.pop()
            self.go_to(self.forward[-1], (), moved)

    def up(self):
        if self.here and os.path.dirname(self.here) != self.here:
            self.go_to(os.path.dirname(self.here), [self.here])

    def reload(self):
        if self.here:
            self.go_to(self.here, [r.path for r in self.selected()])

    def type_path(self):
        self.typed.setText(self.here)
        self.place.setCurrentIndex(1)
        self.typed.setFocus()
        self.typed.selectAll()

    def go_typed(self):
        path = os.path.expanduser(self.typed.text().strip().strip('"'))
        path = os.path.normpath(os.path.join(self.here, path))
        if os.path.isdir(path):
            self.go_to(path)
            self.table.setFocus()
        elif os.path.isfile(path) and self.kind != "folder":
            self.accept_paths([path])
        else:
            self.note.show_path("Nothing was found at that path.")

    def enter(self, index):
        if not index.isValid():
            return
        row = self.model.rows[index.row()]
        if row.folder:
            self.go_to(row.path)
        else:
            self.accept_paths([row.path])

    # Listing and searching
    def stop_search(self):
        if self.searching:
            self.searching.cancel.set()
            self.searching = None

    def show_rows(self, select=()):
        """Show this folder, or what matches: first from here, then from below."""
        self.stop_search()
        words = self.search.text().casefold().split()
        rows = [r for r in self.rows if all(w in r.name.casefold() for w in words)]
        if words and not self.problem:
            top, kind, hidden = self.here, self.kind, self.hidden.isChecked()
            task = self.searching = Task(
                lambda task: search_folder(task, top, words, kind, hidden))

            def finish(found):
                if self.searching is task:
                    self.searching = None
                    kept = [r.path for r in self.selected()]
                    self.fill(found[0], True, kept, bool(kept))
                    if not found[1]:
                        self.note.show_path(f"Showing the first {len(found[0]):,} matches. "
                                            "Type more to narrow it down.")

            task.done.connect(finish)
            task.start()
        self.fill(rows, bool(words), select)

    def fill(self, rows, flat, select=(), stay=False):
        place = self.table.verticalScrollBar().value()
        self.model.base = self.here
        self.model.show_rows(rows, flat)
        select, model = set(select), self.table.selectionModel()
        first = None
        if select:
            for i, row in enumerate(self.model.rows):
                if row.path in select:
                    index = self.model.index(i, 0)
                    first = first or index
                    model.select(index, QItemSelectionModel.Select
                                 | QItemSelectionModel.Rows)
        if first:
            model.setCurrentIndex(first, QItemSelectionModel.NoUpdate)
            self.table.scrollTo(first)
        else:
            self.table.scrollToTop()
        if stay:
            self.table.verticalScrollBar().setValue(place)
        self.nothing.setText(
            self.problem or ("Searching..." if self.searching else "Nothing matches.")
            if self.problem or flat else
            "There are no folders in here." if self.kind == "folder" else
            "There are no folders or .zip files in here." if self.kind == "archive" else
            "This folder is empty.")
        self.content.setCurrentIndex(0 if rows else 1)
        self.refresh()

    def first_result(self):
        if self.wait.isActive():              # Enter came before the pause ended
            self.wait.stop()
            self.show_rows()
        self.table.setFocus()
        if self.model.rows and not self.selected():
            self.table.selectRow(0)

    def select_all(self):
        self.table.selectAll()
        self.table.setFocus()

    def selected(self):
        return [self.model.rows[i.row()] for i in
                self.table.selectionModel().selectedRows()]

    def target(self):
        """The folder that would be chosen in "folder" mode."""
        picked = self.selected()
        return picked[0].path if picked else self.here

    def refresh(self):
        picked = self.selected()
        rows = picked or self.model.rows
        folders = sum(r.folder for r in rows)
        files = len(rows) - folders + (0 if picked else
                                       self.others if self.kind == "folder" else 0)
        parts = ([plural(folders, "folder")] if folders else []) + (
            [plural(files, "file")] if files else [])
        text = " and ".join(parts)
        size = sum(r.size for r in picked)
        if picked:
            text += (f" selected, {tz.human(size)}" if size and not folders
                     else " selected")
        elif self.searching:
            text = "Searching the folders below..."
        ready = not self.problem
        if self.kind == "items":
            self.go.setText(f"{self.verb} {plural(len(picked), 'item')}" if picked
                            else self.verb if self.model.flat
                            else f"{self.verb} this folder")
            self.go.setEnabled(ready and bool(picked or not self.model.flat))
            self.every.setEnabled(bool(self.model.rows))
        elif self.kind == "archive":
            ready = len(picked) == 1
            if ready:
                self.go.setText("Open folder" if picked[0].folder else self.verb)
            self.go.setEnabled(ready)
        else:
            target = self.target()
            if ready and not os.access(target, os.W_OK):
                ready, text = False, "You do not have permission to save there."
            name = os.path.basename(target) or target
            name = name if len(name) < 24 else name[:21] + "..."
            self.go.setText(f"{self.verb} \u201c{name}\u201d".replace("&", "&&"))
            self.go.setEnabled(ready)
        self.note.show_path(text)

    def make_folder(self):
        if self.kind != "folder" or self.problem:
            return
        name, sure = QInputDialog.getText(self, "New folder", "Name of the new folder:")
        name = name.strip()
        if not sure or not name:
            return
        path = os.path.join(self.here, name)
        try:
            if os.path.basename(path) != name or name in (".", ".."):
                raise OSError(0, "that name cannot be used")
            os.mkdir(path)
        except OSError as error:
            self.note.show_path(f"The folder was not created: "
                                f"{error.strerror or error}.")
            return
        self.go_to(path)

    # Leaving
    def finish(self):
        if not self.go.isEnabled() or self.loading:
            return
        picked = self.selected()
        if self.kind == "archive" and picked[0].folder:
            self.go_to(picked[0].path)
        elif self.kind == "folder":
            self.accept_paths([self.target()])
        else:
            self.accept_paths([r.path for r in picked] or [self.here])

    def accept_paths(self, paths):
        self.chosen = paths
        saved = self.settings.value("folders") or []
        saved = [saved] if isinstance(saved, str) else list(saved)
        folder = paths[0] if self.kind == "folder" else self.here
        self.settings.setValue("folder", self.here)
        self.settings.setValue("folders", [folder] + [p for p in saved if p != folder][:9])
        self.accept()

    def reject(self):                         # Escape first leaves a field
        if self.place.currentIndex():
            self.place.setCurrentIndex(0)
            self.table.setFocus()
        elif self.search.text():
            self.search.clear()
        else:
            super().reject()

    def closeEvent(self, event):              # the window's own close button
        self.done(0)
        event.accept()

    def done(self, result):
        self.stop_search()
        self.loading = self.finding = None    # late answers are ignored
        self.wait.stop()
        self.settings.setValue("picker_size", self.size())
        self.settings.setValue("show_hidden", self.hidden.isChecked())
        super().done(result)


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
class EmptyState(QWidget):
    """What a page shows before anything has been added."""

    def __init__(self, picture, title, text, actions):
        super().__init__()
        self.picture = picture
        column = QVBoxLayout(self)
        column.setSpacing(8)
        column.addStretch()
        self.image = QLabel(alignment=Qt.AlignCenter)
        column.addWidget(self.image)
        for text_, name in ((title, "title"), (text, "soft")):
            line = label(text_, name, True)
            line.setAlignment(Qt.AlignCenter)
            column.addWidget(line)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        for made in actions:
            row.addWidget(made)
        row.addStretch()
        column.addSpacing(10)
        column.addLayout(row)
        column.addStretch()

    def repaint_icons(self):
        self.image.setPixmap(pixmap(self.picture, theme["accent"], 60))


class Tip(QFrame):
    """A suggestion with one button that follows it and one that refuses it."""

    def __init__(self):
        super().__init__()
        self.setObjectName("tip")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(8)
        self.text = label("", "", True)
        row.addWidget(self.text, 1)
        self.yes = button("Leave out", lambda: self.accept())
        self.no = button("Keep", lambda: self.refuse())
        row.addWidget(self.yes)
        row.addWidget(self.no)
        self.hide()

    def offer(self, text, accept, refuse):
        self.text.setText(text)
        self.accept, self.refuse = accept, refuse
        self.show()


class SourceRow(QWidget):
    def __init__(self, path, remove):
        super().__init__()
        self.path, self.is_folder = path, os.path.isdir(path)
        self.files = self.size = self.counter = None
        self.found, self.clutter = [], {}
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 6, 6)
        row.setSpacing(10)
        self.image = QLabel()
        row.addWidget(self.image)
        text = QVBoxLayout()
        text.setSpacing(0)
        name = PathLabel("heading")
        name.show_path(os.path.basename(path) or path)
        where = PathLabel()
        where.show_path(os.path.dirname(path))
        text.addWidget(name)
        text.addWidget(where)
        row.addLayout(text, 1)
        self.detail = label("Counting...", "small")
        self.detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.detail)
        self.remove = QToolButton()
        self.remove.setToolTip("Remove from the list")
        self.remove.setAccessibleName(f"Remove {os.path.basename(path)}")
        self.remove.clicked.connect(lambda: remove(self))
        row.addWidget(self.remove)
        self.repaint_icons()

    def repaint_icons(self):
        self.image.setPixmap(pixmap("folder" if self.is_folder else "file",
                                    theme["link"], 24))
        self.remove.setIcon(icon("close"))


class CompressPage(QWidget):
    LEVELS = (1, 6, 9, tz.SMALLEST, 0)
    NAMES = ("Fast", "Balanced", "Small", "Smallest", "No compression")
    HINTS = ("Quickest, for a larger archive. Opens everywhere.",
             "Best for most uses. Opens everywhere.",
             "Slower than Balanced, to save a little more. Opens everywhere.",
             "Much slower, and often far smaller. Opens in TurboZip and 7-Zip, but "
             "not in Windows Explorer and other basic tools.",
             "Packs files together without shrinking them. Opens everywhere.")

    def __init__(self, window):
        super().__init__()
        self.window_, self.counting, self.custom_name = window, set(), ""
        self.recount = QTimer(self, singleShot=True, interval=350)
        self.recount.timeout.connect(self.count_all)
        self.folder = os.path.expanduser("~")
        page = QHBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(14)

        left = card()
        column = QVBoxLayout(left)
        column.setContentsMargins(14, 12, 14, 12)
        self.stack = QStackedWidget()
        column.addWidget(self.stack)
        self.empty = EmptyState(
            "folder", "Drop files or folders here",
            "They will be packed together into one .zip.",
            [button("Choose files and folders", self.pick, "primary", "Ctrl+O")])
        self.stack.addWidget(self.empty)
        filled = QWidget()
        inside = QVBoxLayout(filled)
        inside.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.total = label("", "heading", True)
        top.addWidget(self.total, 1)
        self.clear_button = button("Clear", self.clear)
        top.addWidget(button("Add more", self.pick, "", "Ctrl+O"))
        top.addWidget(self.clear_button)
        inside.addLayout(top)
        self.tip, self.keep = Tip(), set()
        inside.addWidget(self.tip)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setAccessibleName("Items to compress")
        inside.addWidget(self.list)
        self.stack.addWidget(filled)
        page.addWidget(left, 1)
        remove = QShortcut(QKeySequence.Delete, self.list)
        remove.setContext(Qt.WidgetShortcut)
        remove.activated.connect(lambda: self.remove(
            *[self.list.itemWidget(i) for i in self.list.selectedItems()]))

        right = card()
        right.setFixedWidth(336)
        outer = QVBoxLayout(right)
        outer.setContentsMargins(0, 8, 0, 18)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setObjectName("plain")
        self.scroll.setFocusPolicy(Qt.NoFocus)
        inner = self.options = QWidget()
        inner.setObjectName("plain")
        self.scroll.setWidget(inner)
        outer.addWidget(self.scroll, 1)
        column = QVBoxLayout(inner)
        column.setContentsMargins(18, 8, 18, 4)
        column.setSpacing(8)
        column.addWidget(label("Archive name", "heading"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Archive.zip")
        self.name.setAccessibleName("Archive name")
        self.name.textEdited.connect(self.name_edited)
        self.name.returnPressed.connect(self.start)
        column.addWidget(self.name)
        row = QHBoxLayout()
        self.where = PathLabel()
        row.addWidget(self.where, 1)
        row.addWidget(button("Change", self.pick_output, "", "Choose where to save"))
        column.addLayout(row)
        self.inside = Switch("Leave out the top folder")
        self.inside.toggled.connect(lambda _: self.refresh())
        column.addWidget(self.inside)
        self.inside_hint = label("", "small", True)
        column.addWidget(self.inside_hint)
        column.addSpacing(12)
        column.addWidget(label("Compression", "heading"))
        self.level = Segments(self.NAMES, self.HINTS, tall=True)
        self.level.group.button(3).setEnabled(bool(tz.lzma))
        self.level.changed.connect(
            lambda i: (self.hint.setText(self.HINTS[i]), self.show_guesses()))
        column.addWidget(self.level)
        self.hint = label(self.HINTS[0], "small", True)
        column.addWidget(self.hint)
        self.guess = label("", "small", True)
        column.addWidget(self.guess)
        self.guess_key = self.guess_task = None
        self.guesses, self.last_made = {}, None
        column.addSpacing(4)
        self.verify = Switch("Check the archive afterwards")
        self.verify.setToolTip("Reads everything back and compares checksums")
        column.addWidget(self.verify)
        self.more = button("", self.toggle_more, "more")
        column.addWidget(self.more)
        column.addWidget(self.build_more())
        column.addStretch()
        self.go = button("Compress", self.start, "primary", "Ctrl+Return")
        outer.addSpacing(10)
        row = QHBoxLayout()
        row.setContentsMargins(18, 0, 18, 0)
        row.addWidget(self.go)
        outer.addLayout(row)
        page.addWidget(right)
        self.refresh()

    CORES = (1, 0.5, 0)                       # shares of the processor; 0 is one core

    def build_more(self):
        self.extra = QWidget()
        self.extra.setObjectName("plain")
        column = QVBoxLayout(self.extra)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        column.addWidget(label("Password", "heading"))
        self.password = PasswordField("No password")
        column.addWidget(self.password)
        ready = tz.passwords_available()
        self.password.setEnabled(ready)
        column.addWidget(label(
            "Strong AES-256. Opens in 7-Zip, WinRAR and TurboZip, but not in "
            "Windows Explorer. File names stay visible." if ready else
            "To use passwords, install the package \u201ccryptography\u201d and "
            "start TurboZip again.", "small", True))
        column.addSpacing(6)
        column.addWidget(label("Leave out", "heading"))
        self.junk = Switch("Junk and cache files")
        self.junk.setToolTip("Leaves out: " + ", ".join(tz.JUNK))
        self.no_hidden = Switch("Hidden files")
        self.exclude = QLineEdit()
        self.exclude.setPlaceholderText("Also: *.log, node_modules")
        self.exclude.setAccessibleName("Names to leave out, separated by commas")
        self.exclude.setToolTip("Names to leave out, separated by commas. "
                                "* stands for any text.")
        for made in (self.junk, self.no_hidden, self.exclude):
            column.addWidget(made)
        column.addSpacing(6)
        column.addWidget(label("Processor use", "heading"))
        self.cores = Segments(("Full speed", "Half", "One core"),
                              ("Fastest", "Leaves room for other programs",
                               "Slowest, for working in the background"))
        column.addWidget(self.cores)
        self.machine = label("", "small", True)
        self.machine.setToolTip("Found automatically. On a hard disk, files are read "
                                "one at a time, because that is faster there.")
        column.addWidget(self.machine)
        self.cores.changed.connect(lambda _: self.show_machine())
        column.addSpacing(6)
        column.addWidget(label("Result", "heading"))
        self.separate = Switch("A separate .zip for each item")
        self.open_after = Switch("Open the folder when done")
        column.addWidget(self.separate)
        column.addWidget(self.open_after)
        column.addSpacing(6)
        column.addWidget(button("Reset these options", self.reset_more))
        self.extra.hide()
        for signal in (self.junk.toggled, self.no_hidden.toggled,
                       self.exclude.textChanged):
            signal.connect(lambda _: self.recount.start())
        for signal in (self.password.textChanged, self.exclude.textChanged,
                       self.junk.toggled, self.no_hidden.toggled, self.cores.changed,
                       self.separate.toggled, self.open_after.toggled):
            signal.connect(lambda _: self.refresh())
        return self.extra

    def toggle_more(self):
        self.extra.setVisible(self.extra.isHidden())
        self.show_more_title()
        self.show_machine()
        if not self.extra.isHidden():         # bring the new part into view
            QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(
                self.more.y() - 8))

    def show_machine(self):
        slow = tz.is_hard_disk(self.folder)
        disk = "" if slow is None else ", hard disk" if slow else ", SSD"
        self.machine.setText(f"This computer: {plural(tz.cpu_count(), 'core')}{disk}. "
                             f"Now using up to {self.workers()}.")

    def look_ahead(self):
        """Estimate the archive size and point out clutter, once files are counted."""
        rows, level = self.rows(), self.LEVELS[self.level.value()]
        if not rows or any(r.files is None for r in rows):
            self.stop_guessing()
            self.guess_key = None
            self.show_guesses()
            self.tip.hide()
            return
        key = tuple(id(r.counter) for r in rows)
        if key == self.guess_key:
            return
        self.stop_guessing()
        self.guess_key = key
        self.show_guesses()
        self.show_tip()
        files = [f for r in rows for f in r.found]
        order = [level] + [n for n in self.LEVELS if n not in (level, tz.SMALLEST)]
        if tz.lzma and level != tz.SMALLEST:
            order.append(tz.SMALLEST)         # takes the longest

        def look(task):
            for each in order:
                task.progress.emit((each, tz.estimate(files, each, cancel=task.cancel)))

        task = self.guess_task = Task(look)

        def arrive(found):
            if self.guess_task is task:
                self.guesses[found[0]] = found[1]
                self.show_guesses()

        task.progress.connect(arrive)
        task.start()

    def stop_guessing(self):
        if self.guess_task:
            self.guess_task.cancel.set()
        self.guess_task, self.guesses = None, {}

    @property
    def expected(self):
        """The estimated size with the chosen setting, or None if not known yet."""
        return self.guesses.get(self.LEVELS[self.level.value()])

    def show_guesses(self):
        size = sum(r.size or 0 for r in self.rows())
        for i, level in enumerate(self.LEVELS):
            guess = self.guesses.get(level) if size else None
            self.level.group.button(i).show_note(
                f"about {tz.human(guess)}" if guess else "")
        best = min((g for n, g in self.guesses.items() if n), default=0)
        self.guess.setText(
            "These files are already compressed, such as photos, videos or archives. "
            "Every setting gives about the same size."
            if size > 1 << 20 and len(self.guesses) > 1 and best > 0.97 * size else "")
        self.guess.setVisible(bool(self.guess.text()))

    def show_tip(self):
        clutter = {}
        for row in self.rows():
            for name, (files, size) in row.clutter.items():
                if name not in self.keep:
                    old = clutter.get(name, (0, 0))
                    clutter[name] = old[0] + files, old[1] + size
        files, size = (sum(c[k] for c in clutter.values()) for k in (0, 1))
        if files < 100 and size < 1 << 20:
            self.tip.hide()
            return
        names = sorted(clutter)

        def leave_out():
            self.exclude.setText(", ".join(self.patterns() + names))

        def keep():
            self.keep.update(names)
            self.tip.hide()

        self.tip.offer(f"{', '.join(names)}: {plural(files, 'file')}, {tz.human(size)} "
                       "that developer tools can create again.", leave_out, keep)

    def show_more_title(self):
        active = sum((bool(self.password.text()), self.junk.isChecked(),
                      self.no_hidden.isChecked(), bool(self.patterns()),
                      self.cores.value() > 0, self.separate.isChecked(),
                      self.open_after.isChecked()))
        self.more.setText("More options" + (f" ({active} on)" if active else ""))
        self.more.setIcon(icon("right" if self.extra.isHidden() else "down",
                               theme["link"]))

    def reset_more(self):
        self.password.clear()
        self.exclude.clear()
        self.cores.choose(0)
        for made in (self.junk, self.no_hidden, self.separate, self.open_after):
            made.setChecked(False)

    def patterns(self):
        return [p.strip() for p in re.split("[,;]", self.exclude.text()) if p.strip()]

    def filters(self):
        junk = list(tz.JUNK) if self.junk.isChecked() else []
        return dict(exclude=self.patterns() + junk,
                    hidden=not self.no_hidden.isChecked())

    def workers(self):
        return tz.best_workers(self.CORES[self.cores.value()])

    def count_all(self):
        for row in self.rows():
            self.count(row)
        self.refresh()

    def rows(self):
        return [self.list.itemWidget(self.list.item(i)) for i in range(self.list.count())]

    def repaint_icons(self):
        self.empty.repaint_icons()
        self.password.eye.setIcon(icon("eye"))
        self.show_more_title()
        for row in self.rows():
            row.repaint_icons()

    def add(self, paths):
        known = {os.path.normcase(r.path) for r in self.rows()}
        for path in paths:
            path = os.path.abspath(path)
            if not os.path.exists(path) or os.path.normcase(path) in known:
                continue
            known.add(os.path.normcase(path))
            if not self.list.count():
                self.folder = os.path.dirname(path)
            row = SourceRow(path, self.remove)
            item = QListWidgetItem(self.list)
            item.setSizeHint(QSize(0, 56))
            self.list.setItemWidget(item, row)
            self.count(row)
        self.refresh()

    def count(self, row):
        path, filters = row.path, self.filters()

        def look(_):
            files = tz.scan([path], **filters)[0]
            return files, tz.find_clutter(files)

        task = row.counter = Task(look)
        row.files = None

        def finish(found=None):
            self.counting.discard(task)
            if row not in self.rows() or row.counter is not task:
                return                        # removed, or counted again since
            row.found, row.clutter = found or ([], {})
            row.files = len(row.found)
            row.size = sum(f.size for f in row.found)
            row.detail.setText(
                "Cannot be read" if not found else tz.human(row.size)
                + (f"\n{plural(row.files, 'file')}" if row.is_folder else ""))
            self.refresh()

        task.done.connect(finish)
        task.failed.connect(lambda _: finish())
        self.counting.add(task)
        task.start()

    def remove(self, *rows):
        for i in reversed(range(self.list.count())):
            if self.list.itemWidget(self.list.item(i)) in rows:
                self.list.takeItem(i)
        self.refresh()

    def clear(self):
        self.list.clear()
        self.custom_name = ""
        self.refresh()

    def name_edited(self, text):
        self.custom_name = text               # what was typed, or "" for automatic
        self.refresh()

    def refresh(self):
        rows = self.rows()
        self.stack.setCurrentIndex(1 if rows else 0)
        ready = all(r.files is not None for r in rows)
        self.total.setText(
            f"{plural(sum(r.files for r in rows), 'file')}, "
            f"{tz.human(sum(r.size for r in rows))}" if ready else "Counting files...")
        if not self.custom_name:
            self.name.setText(self.suggest(rows))
        self.name.setEnabled(not self.separate.isChecked())
        if self.separate.isChecked():
            self.name.setText("Named after each item")
        elif self.custom_name:
            self.name.setText(self.custom_name)
        self.where.show_path(self.folder)
        folders = [os.path.basename(r.path) for r in rows if r.is_folder]
        self.inside.setVisible(bool(folders))
        self.inside_hint.setVisible(bool(folders) and self.inside.isChecked())
        if folders:
            name = f"\u201c{folders[0]}\u201d" if len(folders) == 1 else "each folder"
            self.inside_hint.setText(f"Only what is inside {name} goes in the archive.")
            self.inside.setToolTip(f"On: only what is inside {name} goes in the archive.\n"
                                   f"Off: the archive contains {name} with everything "
                                   "in it.")
        self.show_more_title()
        self.look_ahead()
        busy = self.window_.busy()
        self.options.setEnabled(not busy)     # a running job keeps its settings
        self.options.setToolTip("These can be changed when the job is done."
                                if busy else "")
        self.go.setEnabled(bool(rows) and not busy)
        again = self.last_made and self.last_made == self.guess_key
        self.go.setText("Compress again" if again else "Compress")

    def suggest(self, rows):
        if not rows:
            return ""
        base = os.path.basename(rows[0].path)
        if len(rows) > 1:
            base = os.path.basename(os.path.dirname(rows[0].path)) or "Archive"
        elif not rows[0].is_folder:
            base = os.path.splitext(base)[0]
        return os.path.basename(free_name(os.path.join(self.folder, base or "Archive"),
                                          ".zip"))

    def pick(self):
        self.add(Picker.ask(self.window_, "items", "Add files and folders", "Add"))

    def pick_output(self):
        for folder in Picker.ask(self.window_, "folder", "Save the archive in",
                                 "Save in", self.folder):
            self.folder = folder
            self.refresh()

    def start(self):
        rows = self.rows()
        if not rows or self.window_.busy():
            return
        separate, folder = self.separate.isChecked(), self.folder
        if separate:                          # (sources, output or None to choose)
            title, plans = plural(len(rows), "archive"), [([r.path], None) for r in rows]
        else:
            title = self.name.text().strip() or "Archive"
            if not title.lower().endswith(".zip"):
                title += ".zip"
            if re.search(r'[/\\]' if os.name != "nt" else r'[<>:"/\\|?*]', title):
                self.window_.job.show_problem("The archive name contains a character "
                                              "that is not allowed in file names.")
                return
            output = os.path.join(folder, title)
            if os.path.exists(output) and not self.window_.confirm(
                    f"Replace \u201c{title}\u201d?",
                    "A file with this name already exists in that folder.", "Replace"):
                return
            plans = [([r.path for r in rows], output)]
        try:
            free = shutil.disk_usage(folder).free
        except OSError:
            free = None
        if free is not None and self.expected and self.expected > free and not \
                self.window_.confirm(
                    "There may not be enough space",
                    f"The archive needs about {tz.human(self.expected)}, and "
                    f"{tz.human(free)} is free in that folder.", "Try anyway"):
            return
        level, workers = self.LEVELS[self.level.value()], self.workers()
        self.used, making = self.NAMES[self.level.value()], self.guess_key
        password, filters = self.password.text() or None, self.filters()
        filters["inside"] = self.inside.isChecked()
        verify = self.verify.isChecked()
        all_size, all_files = (sum(getattr(r, name) or 0 for r in rows)
                               for name in ("size", "files"))

        def work(task):
            results, size, files = [], 0, 0
            for paths, output in plans:
                report = task.report
                if output is None:            # a new name, so nothing is replaced
                    base = os.path.basename(paths[0])
                    if not os.path.isdir(paths[0]):
                        base = os.path.splitext(base)[0]
                    output = free_name(os.path.join(folder, base or "Archive"), ".zip")

                    def report(done, _, count, __, size=size, files=files):
                        task.report(min(size + done, all_size), all_size,
                                    min(files + count, all_files), all_files)
                results.append(tz.compress(paths, output, level, workers, not separate,
                                           report, task.cancel, password, **filters))
                size, files = size + results[-1].size, files + results[-1].files
            checked = verify
            if verify:
                task.progress.emit("Checking the archive" + ("s" if separate else ""))
                try:
                    for result in results:
                        tz.extract(result.path, None, workers, False, task.report,
                                   task.cancel, None, password)
                except tz.Cancelled:
                    checked = False           # the finished archives are kept
            return results, checked, bool(password), making

        self.window_.job.run("Compressing", title, work, self.finished,
                             "Archives already finished were kept." if separate
                             else "Nothing was changed.")

    def finished(self, outcome):
        results, checked, locked, self.last_made = outcome
        result, many = results[0], len(results) > 1
        if many:
            result = tz.Result(
                result.path, *(sum(getattr(r, name) for r in results)
                               for name in ("files", "size", "packed", "seconds")),
                [item for r in results for item in r.skipped])
        job = self.window_.job
        share = result.packed / result.size if result.size else 1
        if not result.size:
            words = plural(result.files, "file")
        else:
            saved = 1 - share
            words = (f"{tz.human(result.size)} \u2192 {tz.human(result.packed)}"
                     + (f", {saved:.0%} smaller" if saved >= 0.005 else ""))
        words = f"{self.used}: {words[:1].lower() + words[1:]}"
        words += f". {plural(result.files, 'file')} in {duration(result.seconds)}"
        if checked:
            words += ", checked and intact"
        if locked:
            words += ". Password protected"
        job.show_done(f"{len(results)} archives are ready" if many
                      else f"{os.path.basename(result.path)} is ready", words + ".",
                      share, result.path, result.skipped, None if many else
                      lambda: self.window_.open_archive(result.path))
        if self.open_after.isChecked():
            job.reveal()
        self.custom_name = ""
        self.refresh()


class ArchivePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.listing, self.here, self.loading = window, None, "", None
        self.destination, self.password, self.peek = "", None, None
        self.parent_folder = ""
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        frame = card()
        page.addWidget(frame)
        column = QVBoxLayout(frame)
        column.setContentsMargins(14, 12, 14, 14)
        self.stack = QStackedWidget()
        column.addWidget(self.stack)
        self.empty = EmptyState("archive", "Drop a .zip here to look inside",
                                "Browse it, search it, and extract all or part of it.",
                                [button("Open archive", self.pick)])
        self.recent = QVBoxLayout()
        self.recent.setSpacing(0)
        self.empty.layout().insertLayout(self.empty.layout().count() - 1, self.recent)
        self.stack.addWidget(self.empty)

        view = QWidget()
        inside = QVBoxLayout(view)
        inside.setContentsMargins(4, 0, 4, 0)
        inside.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.title = PathLabel("title")
        self.stats = label("", "small")
        words.addWidget(self.title)
        words.addWidget(self.stats)
        top.addLayout(words, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search this archive")
        self.search.setAccessibleName("Search this archive")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(230)
        self.glass = self.search.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.wait = QTimer(self, singleShot=True, interval=150)
        self.search.textChanged.connect(lambda _: self.wait.start())
        self.wait.timeout.connect(self.show_rows)
        top.addWidget(self.search)
        top.addWidget(button("Open another", self.pick))
        inside.addLayout(top)
        self.crumbs = QHBoxLayout()
        self.crumbs.setSpacing(0)
        inside.addLayout(self.crumbs)

        self.model = ArchiveModel()
        self.table = file_table(self.model, self.enter, self.up)
        self.table.setAccessibleName("Archive contents")
        self.table.selectionModel().selectionChanged.connect(lambda *_: self.refresh())
        self.nothing = label("", "soft")
        self.nothing.setAlignment(Qt.AlignCenter)
        self.content = QStackedWidget()
        self.content.addWidget(self.table)
        self.content.addWidget(self.nothing)
        inside.addWidget(self.content, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addWidget(label("Extract to", "heading"))
        self.where = PathLabel()
        bottom.addWidget(self.where, 1)
        bottom.addWidget(button("Change", self.pick_destination))
        self.wrap = Switch("New folder")
        self.wrap.setChecked(True)
        self.wrap.setToolTip("On: everything goes in a new folder of its own.\n"
                             "Off: it goes straight into the chosen folder. Files "
                             "already there are never replaced.")
        self.wrap.toggled.connect(lambda _: self.aim())
        bottom.addWidget(self.wrap)
        self.view_button = button("Preview", self.preview, "",
                                  "Look at the selected file without extracting it")
        bottom.addWidget(self.view_button)
        self.test = button("Test", self.start_test, "",
                           "Check that every file in the archive is intact")
        bottom.addWidget(self.test)
        self.go = button("Extract all", self.start, "primary", "Ctrl+Return")
        self.go.setMinimumWidth(160)
        bottom.addWidget(self.go)
        inside.addLayout(bottom)
        self.stack.addWidget(view)
        self.repaint_icons()

    def repaint_icons(self):
        self.empty.repaint_icons()
        self.glass.setIcon(icon("search"))
        self.model.folder_icon = icon("folder", theme["link"])
        self.model.file_icon = icon("file")
        self.table.viewport().update()

    def pick(self):
        for path in Picker.ask(self.window_, "archive", "Open an archive", "Open archive",
                               os.path.dirname(self.listing.path) if self.listing else ""):
            self.window_.open_archive(path)

    def load(self, path):
        path = os.path.abspath(path)
        task = self.loading = Task(lambda _: Listing(path))

        def finish(listing):
            if self.loading is task:          # not replaced by a newer request
                self.loading, self.listing, self.password = None, listing, None
                self.window_.remember(path)
                self.aim(os.path.dirname(path))
                self.title.show_path(os.path.basename(path))
                root = listing.root
                self.stats.setText(f"{plural(root.count, 'file')}, "
                                   f"{tz.human(root.size)} unpacked, "
                                   f"{tz.human(root.packed)} packed"
                                   + (", password protected" if listing.locked else ""))
                self.search.clear()
                self.wait.stop()
                self.stack.setCurrentIndex(1)
                self.go_to("")

        def fail(message):
            if self.loading is task:
                self.loading = None
                self.window_.remember(path, False)
                self.show_recent()
                self.window_.job.show_problem(f"{os.path.basename(path)}: {message}")

        task.done.connect(finish)
        task.failed.connect(fail)
        task.start()

    def go_to(self, folder):
        self.here = folder
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.show_rows()

    def up(self):
        if self.here and not self.search.text():
            left = self.here
            self.go_to(self.listing.above(self.here))
            for i, row in enumerate(self.model.rows):
                if row.path == left:
                    self.table.selectionModel().setCurrentIndex(
                        self.model.index(i, 0),
                        QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)

    def enter(self, index):
        if not index.isValid():
            return
        if self.model.rows[index.row()].folder:
            self.go_to(self.model.rows[index.row()].path)
        else:
            self.preview()

    def show_rows(self):
        if not self.listing:
            return
        words = self.search.text().casefold().split()
        if words:
            rows = [r for r in self.listing.files
                    if all(w in r.path.casefold() for w in words)]
        else:
            rows = self.listing.children[self.here]
        self.model.show_rows(rows, bool(words))
        self.table.scrollToTop()
        self.nothing.setText("No files match your search." if words
                             else "This folder is empty.")
        self.content.setCurrentIndex(0 if rows else 1)
        if words:
            clear_row(self.crumbs)
            text = label(plural(len(rows), "match").replace("matchs", "matches"), "small")
            text.setMinimumHeight(28)
            self.crumbs.addWidget(text)
            self.crumbs.addStretch()
        else:
            path = ""
            steps = [("All files", "")]
            for part in self.here.rstrip("/").split("/") if self.here else ():
                path += part + "/"
                steps.append((part, path))
            fill_crumbs(self.crumbs, steps, self.go_to)
        self.refresh()

    def selected(self):
        return [self.model.rows[i.row()] for i in
                self.table.selectionModel().selectedRows()]

    def refresh(self):
        count = len(self.table.selectionModel().selectedRows())
        self.go.setText(f"Extract {plural(count, 'item')}" if count else "Extract all")
        self.where.show_path(self.destination)
        idle = self.listing is not None and not self.window_.busy()
        self.go.setEnabled(idle)
        picked = self.selected() if count == 1 else []
        self.view_button.setEnabled(bool(picked) and not picked[0].folder)
        self.test.setEnabled(idle)

    def new_folder(self, parent):
        """A new folder to extract to, so that files never get mixed up.

        If the archive holds a single folder, that one is used, instead of putting
        it inside another folder of the same kind.
        """
        stem = os.path.splitext(os.path.basename(self.listing.path))[0]
        return free_name(os.path.join(parent, self.listing.top or stem))

    def show_recent(self):
        while self.recent.count():
            old = self.recent.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        paths = [p for p in self.window_.recent() if os.path.isfile(p)]
        if paths:
            title = label("Recent", "small")
            title.setAlignment(Qt.AlignCenter)
            title.setContentsMargins(0, 18, 0, 2)
            self.recent.addWidget(title)
        for path in paths:
            name = self.fontMetrics().elidedText(os.path.basename(path),
                                                 Qt.ElideMiddle, 340)
            self.recent.addWidget(
                button(name.replace("&", "&&"),
                       lambda p=path: self.window_.open_archive(p), "crumb", path),
                0, Qt.AlignCenter)

    def unlock(self, problem=""):
        """Make sure there is a password if one is needed; False if not given."""
        if not self.listing.locked or self.password and not problem:
            return True
        self.password = self.window_.ask_password(
            os.path.basename(self.listing.path), problem) or None
        return self.password is not None

    def retry(self, action):
        return lambda problem: self.unlock(problem) and action()

    def preview(self):
        rows = self.selected()
        if len(rows) != 1 or rows[0].folder or self.peek or not self.unlock():
            return
        row, archive, password = rows[0], self.listing.path, self.password
        picture = row.name.rpartition(".")[2].lower() in Preview.PICTURES
        limit = Preview.PICTURE_LIMIT if picture else Preview.TEXT_LIMIT
        task = self.peek = Task(lambda _: tz.read_member(archive, row.info, limit,
                                                         password))

        def finish(data):
            self.peek = None
            Preview(self.window_, row, data, picture).exec()

        def fail(text):
            self.peek = None
            if isinstance(task.error, tz.PasswordError):
                self.retry(self.preview)(text)
            else:
                self.window_.tell("That file cannot be shown", text)

        task.done.connect(finish)
        task.failed.connect(fail)
        task.start()

    def aim(self, parent=None):
        """Extract into this folder: in a new folder there, or directly."""
        self.parent_folder = parent or self.parent_folder
        if self.listing:
            self.destination = (self.new_folder(self.parent_folder)
                                if self.wrap.isChecked() else self.parent_folder)
        self.refresh()

    def pick_destination(self):
        for folder in Picker.ask(self.window_, "folder", "Extract into", "Extract in",
                                 self.parent_folder):
            self.aim(folder)

    def start(self):
        if not self.listing or self.window_.busy() or not self.unlock():
            return
        password, workers = self.password, self.window_.compress.workers()
        archive, only = self.listing.path, [r.path for r in self.selected()] or None
        wrap = self.wrap.isChecked()
        if wrap:              # something may have appeared there in the meantime
            self.destination = free_name(self.destination)
        target = self.destination
        listing = self.listing

        def finish(result):
            self.window_.job.show_done(
                f"Extracted {plural(result.files, 'file')}",
                f"{tz.human(result.size)} in {duration(result.seconds)}.", None,
                result.path, result.skipped)
            if self.listing is listing:
                self.aim()
            self.refresh()

        self.window_.job.run(
            "Extracting", os.path.basename(archive),
            lambda task: tz.extract(archive, target, workers, False, task.report,
                                    task.cancel, only, password,
                                    wrap and bool(listing.top), not wrap), finish,
            "Files already extracted were kept.", self.retry(self.start))

    def start_test(self):
        if self.window_.busy() or not self.unlock():
            return
        archive, password = self.listing.path, self.password
        self.window_.job.run(
            "Testing", os.path.basename(archive),
            lambda task: tz.extract(archive, None, None, False, task.report, task.cancel,
                                    None, password),
            lambda result: self.window_.job.show_done(
                "The archive is intact",
                f"All {plural(result.files, 'file')} match their checksums. "
                f"Took {duration(result.seconds)}.", None, None, []),
            "Nothing was changed.", self.retry(self.start_test))


class Preview(QDialog):
    """Shows a text file or picture from an archive. Never runs anything."""
    PICTURES = {"png", "jpg", "jpeg", "gif", "bmp", "webp", "ico", "tif", "tiff"}
    PICTURE_LIMIT, TEXT_LIMIT = 64 << 20, 512 << 10

    def __init__(self, window, row, data, picture):
        super().__init__(window)
        self.setWindowTitle(row.name)
        self.resize(760, 560)
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 16)
        column.setSpacing(10)
        title = PathLabel("title")
        title.show_path(row.name)
        column.addWidget(title)
        self.note = label(tz.human(row.size), "small")
        column.addWidget(self.note)
        image = self.read_picture(data) if picture else None
        if image is not None and not image.isNull():
            self.note.setText(f"{self.pixels}, {tz.human(row.size)}")
            body = QLabel(alignment=Qt.AlignCenter)
            body.setPixmap(QPixmap.fromImage(image))
        elif picture or b"\0" in data[:8192]:
            body = label("There is no preview for this kind of file.\n"
                         "Extract it to open it.", "soft")
            body.setAlignment(Qt.AlignCenter)
        else:
            try:                              # the end may cut a letter in two
                text = data.decode("utf-8", "strict" if len(data) == row.size
                                   else "ignore")
            except UnicodeDecodeError:
                text = data.decode("cp1252", "replace")
            body = QPlainTextEdit(text)
            body.setReadOnly(True)
            body.setLineWrapMode(QPlainTextEdit.NoWrap)
            body.setStyleSheet("font-family: monospace, Consolas, Menlo;")
            if len(data) < row.size:
                self.note.setText(f"Showing the first {tz.human(len(data))} of "
                                  f"{tz.human(row.size)}")
        self.body = body
        column.addWidget(body, 1)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(button("Close", self.accept))
        column.addLayout(bottom)

    def read_picture(self, data):
        buffer = QBuffer()
        buffer.setData(QByteArray(data))
        buffer.open(QBuffer.ReadOnly)
        reader = QImageReader(buffer)
        reader.setAutoTransform(True)
        size = reader.size()
        self.pixels = f"{size.width():,} \u00d7 {size.height():,} pixels"
        image = reader.read()
        if image.width() > 720 or image.height() > 420:
            image = image.scaled(720, 420, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return image


class JobPanel(QFrame):
    """The strip at the bottom: progress, then the result."""

    def __init__(self, window):
        super().__init__()
        self.setObjectName("card")
        self.window_, self.task, self.path, self.skipped = window, None, None, []
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 12, 12, 14)
        column.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title = PathLabel("heading")
        self.detail = label("", "soft", True)
        words.addWidget(self.title)
        words.addWidget(self.detail)
        row.addLayout(words, 1)
        self.warn = button("", self.show_skipped)
        self.inside = button("Look inside", lambda: self.look())
        self.show_file = button("Show in folder", self.reveal)
        self.stop = button("Cancel", self.cancel)
        self.dismiss = QToolButton()
        self.dismiss.setToolTip("Dismiss")
        self.dismiss.setAccessibleName("Dismiss")
        self.dismiss.clicked.connect(self.hide)
        for made in (self.warn, self.inside, self.show_file, self.stop, self.dismiss):
            row.addWidget(made)
        column.addLayout(row)
        self.bar = SizeBar()
        column.addWidget(self.bar)
        self.hide()

    def repaint_icons(self):
        self.dismiss.setIcon(icon("close"))

    def set_title(self, text, name="heading"):
        self.title.setObjectName(name)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)
        self.title.show_path(text)

    def buttons(self, *shown):
        for made in (self.warn, self.inside, self.show_file, self.stop, self.dismiss):
            made.setVisible(made in shown)

    def run(self, verb, name, work, finish, after_cancel="Nothing was changed.",
            on_password=None):
        if self.task:
            return
        self.verb, self.name, self.began = verb, name, time.monotonic()
        self.after_cancel = after_cancel
        self.set_title(f"{verb} {name}")
        self.detail.setText("Looking through the files...")
        self.bar.set(0)
        self.bar.show()
        self.stop.setEnabled(True)
        self.buttons(self.stop)
        self.show()
        task = self.task = Task(work)
        task.progress.connect(self.progress)
        task.done.connect(lambda value: (self.end(), finish(value)))

        def fail(text):
            self.end()
            if on_password and isinstance(task.error, tz.PasswordError):
                self.hide()
                on_password(text)
            else:
                self.show_problem(text)

        task.failed.connect(fail)
        task.cancelled.connect(lambda: (self.end(), self.show_cancelled()))
        self.window_.job_changed()
        task.start()

    def end(self):
        self.task = None
        self.window_.setWindowTitle("TurboZip")
        self.window_.job_changed()

    def progress(self, values):
        if isinstance(values, str):
            self.set_title(values)
            self.began = time.monotonic()
            return
        done, total, files, all_files = values
        share = done / total if total else 1
        self.bar.set(share)
        spent = time.monotonic() - self.began
        text = (f"{tz.human(done)} of {tz.human(total)}, "
                f"{files:,} of {plural(all_files, 'file')}")
        if spent > 0.5 and done:
            text += f", {tz.human(done / spent)}/s"
            if spent > 2 and share < 1:
                text += f", about {duration(max(spent / share - spent, 1))} left"
        if not self.task or not self.task.cancel.is_set():
            self.detail.setText(text)
        self.window_.setWindowTitle(f"{share:.0%} - {self.verb} {self.name}")

    def cancel(self):
        if self.task:
            self.task.cancel.set()
            self.stop.setEnabled(False)
            self.detail.setText("Stopping...")

    def show_cancelled(self):
        self.set_title(f"{self.verb} was cancelled")
        self.detail.setText(self.after_cancel)
        self.bar.hide()
        self.buttons(self.dismiss)
        self.show()

    def show_problem(self, text):
        if self.task:                         # never hide a running job
            self.window_.tell("That did not work", text)
            return
        self.set_title("That did not work", "bad")
        self.detail.setText(text)
        self.bar.hide()
        self.buttons(self.dismiss)
        self.show()

    def show_done(self, title, text, share, path, skipped, look=None):
        self.set_title(title, "good")
        self.detail.setText(text)
        self.path, self.skipped, self.look = path, skipped, look
        shown = [self.dismiss]
        if path:
            shown.append(self.show_file)
        if look:
            shown.append(self.inside)
        if skipped:
            self.warn.setText(f"{len(skipped):,} skipped")
            shown.append(self.warn)
        self.buttons(*shown)
        self.bar.setVisible(share is not None)
        if share is not None:                 # full bar shrinks to the new size
            self.bar.set(1)
            self.bar.glide(share)
            self.bar.setToolTip(f"The archive is {share:.0%} of the original size")
        self.show()
        QApplication.alert(self.window_)

    def reveal(self):
        folder = self.path if os.path.isdir(self.path) else os.path.dirname(self.path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def show_skipped(self):
        lines = [f"{path}\n    {reason}" for path, reason in self.skipped]
        box = QMessageBox(self.window_)
        box.setWindowTitle("Skipped items")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"{plural(len(lines), 'item')} could not be included.")
        box.setInformativeText("\n".join(lines[:8]))
        if len(lines) > 8:
            box.setDetailedText("\n".join(lines))
        box.exec()


class DropOverlay(QWidget):
    """Shown over the window while something is dragged across it."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.choices, self.active = [], 0
        self.hide()

    def offer(self, choices, x):
        self.choices = choices
        self.active = min(max(int(x * len(choices) / max(self.width(), 1)), 0),
                          len(choices) - 1)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        shade = QColor(theme["bg"])
        shade.setAlpha(250)
        p.fillRect(self.rect(), shade)
        margin, gap, count = 18, 14, len(self.choices)
        width = (self.width() - 2 * margin - gap * (count - 1)) / count
        font = QFont(self.font())
        font.setPixelSize(20)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        for i, (picture, text) in enumerate(self.choices):
            area = QRectF(margin + i * (width + gap), margin, width,
                          self.height() - 2 * margin)
            on = i == self.active
            p.setBrush(QColor(theme["select" if on else "card"]))
            p.setPen(QPen(QColor(theme["accent" if on else "line"]), 3 if on else 1))
            p.drawRoundedRect(area, 14, 14)
            p.drawPixmap(int(area.center().x() - 32), int(area.center().y() - 60),
                         pixmap(picture, theme["link"], 64))
            p.setPen(QColor(theme["ink"]))
            p.drawText(area.adjusted(10, 60, -10, 0), Qt.AlignCenter, text)


class Window(QWidget):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or QSettings("TurboZip", "TurboZip")
        self.closing = False
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("TurboZip")
        self.setMinimumSize(820, 560)
        space = QApplication.primaryScreen().availableGeometry()   # small old screens
        self.resize(min(980, space.width()), min(660, space.height() - 40))
        self.setAcceptDrops(True)
        self.job = JobPanel(self)
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 18)
        column.setSpacing(14)

        top = QHBoxLayout()
        self.logo = QLabel()
        self.logo.setPixmap(app_icon().pixmap(28, 28))
        self.tabs = Segments(("Compress", "Open archive"))
        self.tabs.setFixedWidth(280)
        self.look = QToolButton()
        self.look.clicked.connect(self.next_look)
        left, right = QHBoxLayout(), QHBoxLayout()
        left.setSpacing(9)
        left.addWidget(self.logo)
        left.addWidget(label("TurboZip", "wordmark"))
        left.addStretch()
        right.addStretch()
        right.addWidget(self.look)
        top.addLayout(left, 1)
        top.addWidget(self.tabs)
        top.addLayout(right, 1)
        column.addLayout(top)

        self.pages = QStackedWidget()
        self.compress = CompressPage(self)
        self.archive = ArchivePage(self)
        self.pages.addWidget(self.compress)
        self.pages.addWidget(self.archive)
        self.tabs.changed.connect(self.pages.setCurrentIndex)
        column.addWidget(self.pages, 1)
        column.addWidget(self.job)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setFocus()
        self.overlay = DropOverlay(self)

        try:
            level = int(self.settings.value("compression", 6))
        except (TypeError, ValueError):
            level = 6
        if level not in self.compress.LEVELS or level == tz.SMALLEST and not tz.lzma:
            level = 6
        self.compress.level.choose(self.compress.LEVELS.index(level))
        for name, made in self.saved_switches():
            made.setChecked(self.settings.value(name, "false") in ("true", True))
        self.archive.wrap.setChecked(
            self.settings.value("new_folder", "true") in ("true", True))
        self.compress.exclude.setText(str(self.settings.value("exclude", "") or ""))
        self.archive.show_recent()
        self.mode = self.settings.value("look", "system")
        size = self.settings.value("geometry")
        if size:
            self.restoreGeometry(size)
        for keys, action in (("Ctrl+O", lambda: self.pages.currentWidget().pick()),
                             ("Ctrl+N", lambda: self.tabs.choose(0)),
                             ("Ctrl+F", self.find), ("Ctrl+V", self.paste),
                             ("Ctrl+Return", lambda: self.pages.currentWidget().start()),
                             ("Ctrl+Enter", lambda: self.pages.currentWidget().start())):
            QShortcut(QKeySequence(keys), self).activated.connect(action)
        QApplication.styleHints().colorSchemeChanged.connect(lambda _: self.apply_look())
        self.apply_look()

    # Appearance
    def next_look(self):
        order = ("system", "light", "dark")
        self.mode = order[(order.index(self.mode) + 1) % 3]
        self.settings.setValue("look", self.mode)
        self.apply_look()

    def apply_look(self):
        if self.mode not in ("system", "light", "dark"):
            self.mode = "system"
        dark = self.mode == "dark" or (
            self.mode == "system"
            and QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        theme.update(DARK if dark else LIGHT)
        colors = QPalette()
        for role, name in ((QPalette.Window, "bg"), (QPalette.WindowText, "ink"),
                           (QPalette.Base, "card"), (QPalette.AlternateBase, "raised"),
                           (QPalette.Text, "ink"), (QPalette.Button, "raised"),
                           (QPalette.ButtonText, "ink"), (QPalette.Highlight, "accent"),
                           (QPalette.HighlightedText, "on_accent"),
                           (QPalette.PlaceholderText, "soft"),
                           (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "ink")):
            colors.setColor(role, QColor(theme[name]))
        QApplication.setPalette(colors)
        QApplication.instance().setStyleSheet(STYLE.format(**theme))
        text = {"system": "Appearance: same as the system",
                "light": "Appearance: light", "dark": "Appearance: dark"}[self.mode]
        self.look.setIcon(icon(self.mode))
        self.look.setIconSize(QSize(20, 20))
        self.look.setToolTip(text)
        self.look.setAccessibleName(text)
        for part in (self.compress, self.archive, self.job):
            part.repaint_icons()

    # Settings. The password is never saved.
    def saved_switches(self):
        page = self.compress
        return (("verify", page.verify), ("junk", page.junk),
                ("no_hidden", page.no_hidden), ("open_after", page.open_after),
                ("inside", page.inside))

    def recent(self):
        saved = self.settings.value("recent") or []
        return [saved] if isinstance(saved, str) else list(saved)

    def remember(self, path, keep=True):
        others = [p for p in self.recent() if p != path]
        self.settings.setValue("recent", ([path] if keep else []) + others[:4])

    # Shared by the pages
    def busy(self):
        return self.job.task is not None

    def job_changed(self):
        self.compress.refresh()
        self.archive.refresh()
        if self.closing and not self.busy():
            QTimer.singleShot(0, self.close)

    def open_archive(self, path):
        self.tabs.choose(1)
        self.archive.load(path)

    def add(self, paths):
        """Open a single .zip; anything else goes into a new archive."""
        if len(paths) == 1 and paths[0].lower().endswith(".zip"):
            self.open_archive(paths[0])
        elif paths:
            self.tabs.choose(0)
            self.compress.add(paths)

    def paste(self):
        self.add([u.toLocalFile() for u in QApplication.clipboard().mimeData().urls()
                  if u.isLocalFile()])

    def find(self):
        if self.archive.listing:
            self.tabs.choose(1)
            self.archive.search.setFocus()

    def confirm(self, title, text, action):
        box = QMessageBox(self)
        box.setWindowTitle("TurboZip")
        box.setTextFormat(Qt.PlainText)
        box.setText(title)
        box.setInformativeText(text)
        yes = box.addButton(action, QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        return box.clickedButton() is yes

    def ask_password(self, name, problem=""):
        box = QInputDialog(self)
        box.setWindowTitle("Password")
        box.setLabelText((problem + "\n" if problem else "") + f"Password for {name}:")
        box.setTextEchoMode(QLineEdit.Password)
        box.setOkButtonText("Unlock")
        return box.textValue() if box.exec() else ""

    def tell(self, title, text):
        box = QMessageBox(self)
        box.setWindowTitle("TurboZip")
        box.setTextFormat(Qt.PlainText)
        box.setText(title)
        box.setInformativeText(text)
        box.exec()

    # Drag and drop
    @staticmethod
    def dropped(event):
        return [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]

    def dragEnterEvent(self, event):
        if self.dropped(event):
            event.acceptProposedAction()
            self.dragMoveEvent(event)

    def dragMoveEvent(self, event):
        paths = self.dropped(event)
        if not paths:
            return
        self.overlay.setGeometry(self.rect())
        choices = [("folder", "Add to a new archive")]
        if len(paths) == 1 and paths[0].lower().endswith(".zip"):
            choices.insert(0, ("archive", "Open this archive"))
        self.overlay.offer(choices, event.position().x())
        event.acceptProposedAction()

    def dragLeaveEvent(self, _):
        self.overlay.hide()

    def dropEvent(self, event):
        paths = self.dropped(event)
        self.overlay.hide()
        if not paths:
            return
        event.acceptProposedAction()
        if self.overlay.choices[self.overlay.active][0] == "archive":
            self.open_archive(paths[0])
        else:
            self.tabs.choose(0)
            self.compress.add(paths)

    def closeEvent(self, event):
        if self.busy():
            event.ignore()
            if not self.closing and self.confirm(
                    "Stop and close?", f"{self.job.verb} {self.job.name} has not "
                    "finished yet.", "Stop and close"):
                self.closing = True
                if self.busy():
                    self.job.cancel()         # closes when the job has stopped
                else:
                    self.close()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("compression",
                               self.compress.LEVELS[self.compress.level.value()])
        for name, made in self.saved_switches():
            self.settings.setValue(name, made.isChecked())
        self.settings.setValue("new_folder", self.archive.wrap.isChecked())
        self.settings.setValue("exclude", self.compress.exclude.text())
        event.accept()


def can_run():
    """Qt stops the whole program when there is no display, so look first."""
    return (not sys.platform.startswith("linux")
            or any(os.environ.get(name) for name in
                   ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")))


def run(paths=()):
    """Open the app, with the given files if it was started with some."""
    if not can_run():
        print("TurboZip needs a desktop to open its window.", file=sys.stderr)
        return 1
    if os.name == "nt":                       # own icon in the Windows taskbar
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TurboZip")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("TurboZip")
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    window = Window()
    window.show()
    window.add([os.path.abspath(p) for p in paths if os.path.exists(p)])
    return app.exec()


if __name__ == "__main__":
    # Worker processes load the main file again: point them at the light engine
    # so that they do not each load the whole interface.
    __file__ = tz.__file__
    sys.exit(run(sys.argv[1:]))
