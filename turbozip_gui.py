#!/usr/bin/env python3
"""TurboZip desktop app. Needs PySide6 (pip install PySide6-Essentials) and
turbozip.py in the same folder. Run either file to start it."""
from __future__ import annotations

import os
import re
import sys
import threading
import time
import zipfile

from PySide6.QtCore import (QAbstractTableModel, QByteArray, QEasingCurve,
                            QItemSelectionModel, QModelIndex, QObject,
                            QRectF, QSettings, QSize, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QKeySequence,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap,
                           QShortcut)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup,
                               QCheckBox, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton,
                               QSizePolicy, QStackedWidget, QTableView,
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
QListWidget, QTableView {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 8px; }}
QListWidget::item:selected {{ background: {select}; }}
QTableView {{ selection-background-color: {select}; selection-color: {ink}; }}
QTableView::item {{ border: none; padding: 0 8px; }}
QTableView::item:selected {{ background: {select}; color: {ink}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; border: none; color: {soft};
    border-bottom: 1px solid {line}; padding: 7px 8px; font-size: 13px; }}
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


class Segments(QFrame):
    """A row of choices where exactly one is active."""
    changed = Signal(int)

    def __init__(self, names, tips=()):
        super().__init__()
        self.setObjectName("segments")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, name in enumerate(names):
            made = QPushButton(name)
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
            signal, value = self.failed, (str(error) or repr(error),)
        try:
            signal.emit(*value)
        except RuntimeError:
            pass                              # the window has been closed


class Row:
    __slots__ = ("name", "path", "folder", "size", "packed", "date", "count")

    def __init__(self, name, path, folder, size=0, packed=0, date=None):
        self.name, self.path, self.folder = name, path, folder
        self.size, self.packed, self.date, self.count = size, packed, date, 0


class Listing:
    """An archive's contents, arranged by folder."""

    def __init__(self, path):
        try:
            with zipfile.ZipFile(path) as opened:
                infos = opened.infolist()
        except zipfile.BadZipFile:
            raise tz.TurboZipError("This file is not a zip archive, or it is "
                                   "damaged.") from None
        except OSError as error:
            raise tz.TurboZipError(f"Cannot open the file: {error.strerror}") from None
        self.path = path
        self.root = Row("", "", True)
        self.rows, self.children, self.files = {"": self.root}, {"": []}, []
        for info in infos:
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name.endswith("/"):
                self.folder(name.rstrip("/") + "/").date = info.date_time
                continue
            parent = self.folder(name.rpartition("/")[0] + "/" if "/" in name else "")
            row = Row(name.rpartition("/")[2], name, False, info.file_size,
                      info.compress_size, info.date_time)
            self.children[parent.path].append(row)
            self.files.append(row)
            while True:
                parent.size += row.size
                parent.packed += row.packed
                parent.count += 1
                if parent is self.root:
                    break
                parent = self.rows[self.above(parent.path)]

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

    def arrange(self):
        keys = (lambda r: r.name.casefold(), lambda r: r.size, lambda r: r.packed,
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

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 4

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return self.HEADERS[section]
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


class SourceRow(QWidget):
    def __init__(self, path, remove):
        super().__init__()
        self.path, self.is_folder = path, os.path.isdir(path)
        self.files = self.size = None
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
    LEVELS = (1, 6, 9, 0)
    HINTS = ("Quickest. The archive is usually noticeably larger.",
             "Nearly the smallest size, and still very quick.",
             "Takes longer to save a little more space.",
             "Packs files together without shrinking them.")

    def __init__(self, window):
        super().__init__()
        self.window_, self.counting, self.custom_name = window, set(), False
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
            [button("Add folder", self.pick_folder), button("Add files", self.pick_files)])
        self.stack.addWidget(self.empty)
        filled = QWidget()
        inside = QVBoxLayout(filled)
        inside.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.total = label("", "heading")
        top.addWidget(self.total, 1)
        self.clear_button = button("Clear", self.clear)
        self.edit_buttons = [button("Add folder", self.pick_folder),
                             button("Add files", self.pick_files), self.clear_button]
        for made in self.edit_buttons:
            top.addWidget(made)
        inside.addLayout(top)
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
        column = QVBoxLayout(right)
        column.setContentsMargins(18, 16, 18, 18)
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
        column.addSpacing(12)
        column.addWidget(label("Compression", "heading"))
        self.level = Segments(("Fast", "Balanced", "Small", "None"), self.HINTS)
        self.level.changed.connect(lambda i: self.hint.setText(self.HINTS[i]))
        column.addWidget(self.level)
        self.hint = label(self.HINTS[0], "small", True)
        self.hint.setMinimumHeight(38)
        self.hint.setAlignment(Qt.AlignTop)
        column.addWidget(self.hint)
        column.addSpacing(4)
        self.verify = Switch("Check the archive afterwards")
        self.verify.setToolTip("Reads everything back and compares checksums")
        column.addWidget(self.verify)
        column.addStretch()
        self.go = button("Compress", self.start, "primary", "Ctrl+Return")
        column.addWidget(self.go)
        page.addWidget(right)
        self.refresh()

    def rows(self):
        return [self.list.itemWidget(self.list.item(i)) for i in range(self.list.count())]

    def repaint_icons(self):
        self.empty.repaint_icons()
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
        path = row.path
        task = Task(lambda _: tz.scan([path]))

        def finish(found=None):
            self.counting.discard(task)
            if row not in self.rows():
                return
            row.files = len(found[0]) if found else 0
            row.size = sum(f.size for f in found[0]) if found else 0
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
        self.custom_name = False
        self.refresh()

    def name_edited(self, text):
        self.custom_name = bool(text)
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
        self.where.show_path(self.folder)
        self.go.setEnabled(bool(rows) and not self.window_.busy())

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

    def pick_folder(self):
        self.add(filter(None, [QFileDialog.getExistingDirectory(
            self, "Add a folder", self.folder)]))

    def pick_files(self):
        self.add(QFileDialog.getOpenFileNames(self, "Add files", self.folder)[0])

    def pick_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Save the archive in", self.folder)
        if folder:
            self.folder = folder
            self.refresh()

    def start(self):
        rows = self.rows()
        if not rows or self.window_.busy():
            return
        name = self.name.text().strip() or "Archive"
        if not name.lower().endswith(".zip"):
            name += ".zip"
        if re.search(r'[/\\]' if os.name != "nt" else r'[<>:"/\\|?*]', name):
            self.window_.job.show_problem("The archive name contains a character "
                                          "that is not allowed in file names.")
            return
        output = os.path.join(self.folder, name)
        if os.path.exists(output) and not self.window_.confirm(
                f"Replace \u201c{name}\u201d?",
                "A file with this name already exists in that folder.", "Replace"):
            return
        sources, level = [r.path for r in rows], self.LEVELS[self.level.value()]
        verify = self.verify.isChecked()

        def work(task):
            result = tz.compress(sources, output, level, None, True, task.report,
                                 task.cancel)
            if verify:
                task.progress.emit("Checking the archive")
                try:
                    tz.extract(output, None, None, False, task.report, task.cancel)
                except tz.Cancelled:
                    return result, False      # the finished archive is kept
            return result, verify

        self.window_.job.run("Compressing", name, work, self.finished)

    def finished(self, outcome):
        result, checked = outcome
        job = self.window_.job
        share = result.packed / result.size if result.size else 1
        if not result.size:
            words = plural(result.files, "file")
        else:
            saved = 1 - share
            words = (f"{tz.human(result.size)} \u2192 {tz.human(result.packed)}"
                     + (f", {saved:.0%} smaller" if saved >= 0.005 else ""))
        words += f". {plural(result.files, 'file')} in {duration(result.seconds)}"
        if checked:
            words += ", checked and intact"
        job.show_done(f"{os.path.basename(result.path)} is ready", words + ".", share,
                      result.path, result.skipped,
                      lambda: self.window_.open_archive(result.path))
        self.custom_name = False
        self.refresh()


class ArchivePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.listing, self.here, self.loading = window, None, "", None
        self.destination = ""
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
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAccessibleName("Archive contents")
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.setTabKeyNavigation(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in ((1, 105), (2, 105), (3, 160)):
            header.setSectionResizeMode(i, QHeaderView.Fixed)
            header.resizeSection(i, width)
        header.setSortIndicator(0, Qt.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.doubleClicked.connect(self.enter)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self.refresh())
        for keys, action in ((Qt.Key_Return, lambda: self.enter(self.table.currentIndex())),
                             (Qt.Key_Enter, lambda: self.enter(self.table.currentIndex())),
                             (Qt.Key_Backspace, self.up)):
            shortcut = QShortcut(QKeySequence(keys), self.table)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(action)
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
        path = QFileDialog.getOpenFileName(self, "Open an archive", self.start_folder(),
                                           "Zip archives (*.zip);;All files (*)")[0]
        if path:
            self.window_.open_archive(path)

    def start_folder(self):
        return os.path.dirname(self.listing.path) if self.listing else os.path.expanduser("~")

    def load(self, path):
        path = os.path.abspath(path)
        task = self.loading = Task(lambda _: Listing(path))

        def finish(listing):
            if self.loading is task:          # not replaced by a newer request
                self.loading, self.listing = None, listing
                self.destination = free_name(os.path.splitext(path)[0])
                self.title.show_path(os.path.basename(path))
                root = listing.root
                self.stats.setText(f"{plural(root.count, 'file')}, "
                                   f"{tz.human(root.size)} unpacked, "
                                   f"{tz.human(root.packed)} packed")
                self.search.clear()
                self.wait.stop()
                self.stack.setCurrentIndex(1)
                self.go_to("")

        def fail(message):
            if self.loading is task:
                self.loading = None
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
        if index.isValid() and self.model.rows[index.row()].folder:
            self.go_to(self.model.rows[index.row()].path)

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
        while self.crumbs.count():
            old = self.crumbs.takeAt(0).widget()
            if old:
                old.hide()                    # deletion itself happens later
                old.deleteLater()
        if words:
            text = label(plural(len(rows), "match").replace("matchs", "matches"), "small")
            text.setMinimumHeight(28)
            self.crumbs.addWidget(text)
        else:
            path = ""
            steps = [("All files", "")]
            for part in self.here.rstrip("/").split("/") if self.here else ():
                path += part + "/"
                steps.append((part, path))
            if len(steps) > 5:
                steps = steps[:1] + [("...", steps[-4][1])] + steps[-3:]
            for i, (name, target) in enumerate(steps):
                if i:
                    self.crumbs.addWidget(label("/", "small"))
                short = name if len(name) < 32 else name[:30] + "..."
                step = button(short.replace("&", "&&"), lambda t=target: self.go_to(t),
                              "crumb")
                step.setEnabled(i < len(steps) - 1)
                self.crumbs.addWidget(step)
        self.crumbs.addStretch()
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
        self.test.setEnabled(idle)

    def pick_destination(self):
        folder = QFileDialog.getExistingDirectory(self, "Extract into",
                                                  self.start_folder())
        if folder:
            # A new folder inside the chosen one, so files never get mixed up.
            name = os.path.splitext(os.path.basename(self.listing.path))[0]
            self.destination = free_name(os.path.join(folder, name))
            self.refresh()

    def start(self):
        if not self.listing or self.window_.busy():
            return
        archive, only = self.listing.path, [r.path for r in self.selected()] or None
        # Something may have appeared there since the archive was opened.
        self.destination = target = free_name(self.destination)

        def finish(result):
            self.window_.job.show_done(
                f"Extracted {plural(result.files, 'file')}",
                f"{tz.human(result.size)} in {duration(result.seconds)}.", None,
                result.path, result.skipped)
            self.destination = free_name(os.path.join(
                os.path.dirname(target),
                os.path.splitext(os.path.basename(archive))[0]))
            self.refresh()

        self.window_.job.run(
            "Extracting", os.path.basename(archive),
            lambda task: tz.extract(archive, target, None, False, task.report,
                                    task.cancel, only), finish)

    def start_test(self):
        archive = self.listing.path
        self.window_.job.run(
            "Testing", os.path.basename(archive),
            lambda task: tz.extract(archive, None, None, False, task.report, task.cancel),
            lambda result: self.window_.job.show_done(
                "The archive is intact",
                f"All {plural(result.files, 'file')} match their checksums. "
                f"Took {duration(result.seconds)}.", None, None, []))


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

    def run(self, verb, name, work, finish):
        if self.task:
            return
        self.verb, self.name, self.began = verb, name, time.monotonic()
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
        task.failed.connect(lambda text: (self.end(), self.show_problem(text)))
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
        self.detail.setText("Files already extracted were kept."
                            if self.verb == "Extracting" else "Nothing was changed.")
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
        self.resize(980, 660)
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
            level = int(self.settings.value("level", 1))
        except (TypeError, ValueError):
            level = 1
        self.compress.level.choose(level if 0 <= level < 4 else 1)
        self.compress.verify.setChecked(self.settings.value("verify", "false") in ("true", True))
        self.mode = self.settings.value("look", "system")
        size = self.settings.value("geometry")
        if size:
            self.restoreGeometry(size)
        for keys, action in (("Ctrl+O", self.archive.pick),
                             ("Ctrl+N", lambda: self.tabs.choose(0)),
                             ("Ctrl+F", self.find),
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
        self.settings.setValue("level", self.compress.level.value())
        self.settings.setValue("verify", self.compress.verify.isChecked())
        event.accept()


def can_run():
    """Qt stops the whole program when there is no display, so look first."""
    return (not sys.platform.startswith("linux")
            or any(os.environ.get(name) for name in
                   ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")))


def run():
    if os.name == "nt":                       # own icon in the Windows taskbar
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TurboZip")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("TurboZip")
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    # Worker processes load the main file again: point them at the light engine
    # so that they do not each load the whole interface.
    __file__ = tz.__file__
    sys.exit(run())
