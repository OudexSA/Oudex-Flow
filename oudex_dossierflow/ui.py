from __future__ import annotations

import os
import sqlite3
import subprocess
import threading
import traceback
import unicodedata
import webbrowser
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QDate, QEvent, QLibraryInfo, QObject, QRectF, QSettings, QSize, QStringListModel, Qt, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QCompleter,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QProxyStyle,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QStyledItemDelegate,
    QStyle,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .constants import (
    APP_ORG,
    APP_STYLESHEET,
    APP_TITLE,
    APP_VERSION,
    ICON_FILENAME,
    STATUS_ICONS,
    STATS_ORDER,
    TAB_DEFINITIONS,
    TAB_ORDER,
    TRACKING_URLS,
)
from .database import DashboardRow, DossierFlowRepository
from . import attachments, backups, display, drive_update, palettes, projects, telemetry
from .diagnostics import LOG_FILENAME, install_exception_hooks, logger, setup_logging
from .exporters import export_to_excel, export_to_word
from .i18n import Translator
from .icons import icon
from .utils import (
    date_db_to_display,
    get_db_path,
    natural_key,
    clean_oudex_filename,
    make_status_icon,
    parse_db_date,
    qdate_to_db,
    resource_path,
    user_guide_path,
)


TAB_TITLE_KEYS = {
    "all_articles": "tab_all_articles",
    "submitted": "tab_submitted",
    "not_submitted": "tab_not_submitted",
    "in_progress": "tab_in_progress",
    "rejected": "tab_rejected",
    "reservations": "tab_reservations",
    "not_ordered": "tab_not_ordered",
    "ordered": "tab_ordered",
    "shipped": "tab_shipped",
    "in_transit": "tab_in_transit",
    "delivered": "tab_delivered",
}

TAB_ICON_KEYS = {
    "all_articles": "cmd",
    "submitted": "cmd",
    "not_submitted": "non",
    "in_progress": "encours",
    "rejected": "rej",
    "reservations": "non_cde",
    "not_ordered": "non_cde",
    "ordered": "cmd",
    "shipped": "tra",
    "in_transit": "tra",
    "delivered": "exp",
}

LANGUAGES = {"ar": "العربية", "fr": "Français", "en": "English"}

ROW_ACTION_KEYS = {
    "create": "create",
    "process": "process",
    "order": "order_action",
    "logistics": "logistics",
    "attachments": "attachments",
    "edit": "edit",
    "delete": "delete",
}

STAT_TAB_TARGETS = {
    "non_soumis": "not_submitted",
    "en_cours": "in_progress",
    "rejetes": "rejected",
    "non_commandes": "not_ordered",
    "en_transit": "in_transit",
    "livre_site": "delivered",
}


def app_stylesheet() -> str:
    return palettes.filled(APP_STYLESHEET.replace("@ASSETS@", resource_path("assets").replace("\\", "/")))


def palette_picture(colours: palettes.Palette) -> QIcon:
    """A set of colours at a glance: the window, a card with its title, and the main button."""
    result = QIcon()
    for scale in (1, 2):
        picture = QPixmap(16 * scale, 16 * scale)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(scale, scale)
        painter.setPen(QColor(colours.soft))
        painter.setBrush(QColor(colours.window))
        painter.drawRoundedRect(QRectF(0.5, 0.5, 15, 15), 3, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        for colour, x, y, width, height in ((colours.button, 3, 3, 10, 5), (colours.link, 4.5, 5, 6, 1.4), (colours.accent, 3, 10, 7, 3)):
            painter.setBrush(QColor(colour))
            painter.drawRoundedRect(QRectF(x, y, width, height), 0.7, 0.7)
        painter.end()
        result.addPixmap(picture)
    return result


def _normalize_search_text(value: object) -> str:
    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKD", str(value))
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(stripped.upper().split())


def error_text(translator: Translator, exc: BaseException) -> str:
    """User-facing text: repository errors carry a translation key, others their own message."""
    if isinstance(exc, PermissionError):
        return translator.t("file_locked")
    return translator.t(str(exc)) or type(exc).__name__


def select_or_add(combo: QComboBox, text: str) -> None:
    """Select text, adding it when absent so saving never swaps an unlisted stored value."""
    if combo.findText(text) < 0:
        combo.addItem(text)
    combo.setCurrentText(text)


def update_scope(project: projects.Project, known: projects.ProjectList) -> dict[str, Any]:
    """What the update check must know to offer the database of this project only, once it is open."""
    return {"project": project.name, "main": project.key == projects.MAIN, "opened": known.opened}


def for_project(translator: Translator, project: projects.Project, message: str) -> str:
    """Say which project a question is about, once projects have names."""
    return f"{translator.t('project', name=project.name)}\n\n{message}" if project.name else message


def confirm(parent: QWidget, translator: Translator, message: str) -> bool:
    answer = QMessageBox.question(
        parent,
        translator.t("warning"),
        message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


def safety_backup(parent: QWidget, translator: Translator, repo: DossierFlowRepository, reason: str) -> bool:
    """Backup before a destructive action; the action must stop when this returns False."""
    try:
        backups.safety_backup(repo, reason)
        return True
    except Exception as exc:
        logger.exception("Safety backup failed")
        QMessageBox.warning(parent, translator.t("error"), translator.t("backup_failed", error=error_text(translator, exc)))
        return False


def confirm_delete(parent: QWidget, translator: Translator, repo: DossierFlowRepository, *details: str) -> bool:
    """Ask, then keep a backup: True when the deletion may go on."""
    message = "\n\n".join([translator.t("confirm_delete"), *details, translator.t("safety_backup_note")])
    return confirm(parent, translator, message) and safety_backup(parent, translator, repo, "Delete")


class SortableItem(QTableWidgetItem):
    """Cell sorted by natural order (FN2 before FN10), dates by day, blanks last."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        parts = text.split("/")
        if len(parts) == 3 and all(part.isdigit() for part in parts):
            text = "".join(reversed(parts))
        self.sort_key = (not text, natural_key(text))

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortableItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class WrappedTextDelegate(QStyledItemDelegate):
    pass


class TabNavigationStyle(QProxyStyle):
    """Reserve enough room for clear tab-overflow navigation buttons."""

    def pixelMetric(self, metric, option=None, widget=None) -> int:  # type: ignore[override]
        if metric == QStyle.PixelMetric.PM_TabBarScrollButtonWidth:
            return 32
        return super().pixelMetric(metric, option, widget)


class ScrollableTabBar(QTabBar):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PrimaryTabBar")
        self._navigation_style = TabNavigationStyle()
        self.setStyle(self._navigation_style)
        self._previous_tabs_tooltip = ""
        self._next_tabs_tooltip = ""

    def set_navigation_tooltips(self, previous: str, next_: str) -> None:
        self._previous_tabs_tooltip = previous
        self._next_tabs_tooltip = next_
        self._schedule_navigation_button_refresh()

    def _schedule_navigation_button_refresh(self) -> None:
        QTimer.singleShot(0, self, self._refresh_navigation_buttons)

    def _refresh_navigation_buttons(self) -> None:
        is_rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        for button in self.findChildren(QToolButton):
            if button.objectName() not in {"ScrollLeftButton", "ScrollRightButton"}:
                continue
            button.setProperty("tabNavigation", True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoRaise(False)
            button.setFixedSize(28, 28)
            points_to_previous = (button.objectName() == "ScrollLeftButton") != is_rtl
            button.setToolTip(
                self._previous_tabs_tooltip if points_to_previous else self._next_tabs_tooltip
            )
            button.style().unpolish(button)
            button.style().polish(button)

    def tabInserted(self, index: int) -> None:  # type: ignore[override]
        super().tabInserted(index)
        self._schedule_navigation_button_refresh()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._schedule_navigation_button_refresh()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._schedule_navigation_button_refresh()

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        delta = event.angleDelta().x() or event.angleDelta().y()
        if delta == 0 or self.count() <= 1:
            super().wheelEvent(event)
            return
        step = -1 if delta > 0 else 1
        self.setCurrentIndex(max(0, min(self.count() - 1, self.currentIndex() + step)))
        event.accept()


class ExternalLinkLabel(QLabel):
    def __init__(self, text: str = "", url: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._url = url
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_url(self, url: str) -> None:
        self._url = url

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._url:
            try:
                QDesktopServices.openUrl(QUrl(self._url))
                event.accept()
                return
            except Exception:
                pass
        super().mouseReleaseEvent(event)


class DateField(QDateEdit):
    """Day-first date input. Left-to-right even in Arabic: Qt reverses the format otherwise."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd/MM/yyyy")


class OptionalDateField(QWidget):
    def __init__(self, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.translator = translator
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.date_edit = DateField()
        self.date_edit.setDate(QDate.currentDate())
        self.na_check = QCheckBox()
        self.na_check.toggled.connect(self._toggle_state)

        layout.addWidget(self.date_edit, 1)
        layout.addWidget(self.na_check)
        self.set_translator(translator)
        self.clear_to_na()

    def set_translator(self, translator: Translator) -> None:
        self.translator = translator
        self.na_check.setText(self.translator.t("na"))

    def _toggle_state(self, checked: bool) -> None:
        self.date_edit.setEnabled(not checked)

    def clear_to_na(self) -> None:
        self.date_edit.setDate(QDate.currentDate())
        self.na_check.setChecked(True)

    def set_db_value(self, value: str | None) -> None:
        if value:
            self.na_check.setChecked(False)
            self.date_edit.setDate(parse_db_date(value))
        else:
            self.clear_to_na()

    def setDate(self, value: QDate) -> None:
        self.na_check.setChecked(False)
        self.date_edit.setDate(value)

    def db_value(self) -> str | None:
        return None if self.na_check.isChecked() else qdate_to_db(self.date_edit.date())


class ActionButton(QToolButton):
    """Icon and text with room between them; Qt leaves almost none."""

    def setText(self, text: str) -> None:  # type: ignore[override]
        super().setText(f"\u00a0{text}" if not self.icon().isNull() else text)


class StatCard(QFrame):
    clicked = Signal()

    def __init__(self, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatsCard")
        self.setFixedHeight(60)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("active", False)
        palettes.paint(
            self,
            "QFrame#StatsCard { background: @card@; border: 1px solid @veil:0.10@; "
            f"border-bottom: 3px solid {color}; border-radius: 12px; }}"
            f"QFrame#StatsCard:hover, QFrame#StatsCard[active=\"true\"] {{ background: @card_on@; border-color: {color}; }}",
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(7)
        text_block = QVBoxLayout()
        text_block.setSpacing(1)
        self.title_label = QLabel()
        self.value_label = QLabel("0")
        self.title_label.setObjectName("MutedLabel")
        palettes.paint(self.title_label, "font-size: 8.1pt; font-weight: 600; color: @muted@;")
        palettes.paint(self.value_label, "font-size: 14.5pt; font-weight: 800; color: @text@;")
        text_block.addWidget(self.title_label)
        text_block.addWidget(self.value_label)
        layout.addLayout(text_block, 1)

    def set_active(self, active: bool) -> None:
        if self.property("active") != active:
            self.setProperty("active", active)
            self.style().unpolish(self)
            self.style().polish(self)

    def update_content(self, title: str, value: int) -> None:
        self.title_label.setText(title)
        self.value_label.setText(str(value))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


NOTE_COLUMNS = {"remarks", "remark", "reason", "reservations"}


class DataTable(QTableWidget):
    row_double_clicked = Signal(str)
    note_clicked = Signal(str, object)   # column, row

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.column_keys: list[str] = []
        self._rows: list[DashboardRow] = []
        self._translator: Translator | None = None
        self._icon_map: dict[str, QIcon] = {}
        self._query = ""
        self._sort: tuple[int, Qt.SortOrder] | None = None
        self._columns_sized = False
        self.itemDoubleClicked.connect(self._emit_double_click)
        self.itemClicked.connect(self._emit_note)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setWordWrap(True)
        self.setShowGrid(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionsClickable(True)
        self.horizontalHeader().sectionClicked.connect(self.cycle_sort)
        self.setItemDelegate(WrappedTextDelegate(self))

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        if self._translator is None or any(not self.isRowHidden(row) for row in range(self.rowCount())):
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor(palettes.current().soft))
        text = self._translator.t("no_results" if self.rowCount() else "no_items")
        painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, text)

    def cycle_sort(self, column: int) -> None:
        """Ascending, then descending, then back to the default order."""
        if self._sort is None or self._sort[0] != column:
            self._sort = (column, Qt.SortOrder.AscendingOrder)
        elif self._sort[1] == Qt.SortOrder.AscendingOrder:
            self._sort = (column, Qt.SortOrder.DescendingOrder)
        else:
            self._sort = None
        if self._translator is not None:
            self.populate(self._translator, self._rows, self._icon_map)

    def _emit_note(self, item: QTableWidgetItem) -> None:
        """A click on a remark shows it whole; with Ctrl or Shift, the user is selecting rows."""
        key = self.column_keys[item.column()]
        if key in NOTE_COLUMNS and item.text().strip() and not QGuiApplication.keyboardModifiers():
            self.note_clicked.emit(key, self.row_context(item.row()))

    def paint_again(self) -> None:
        """After another choice of colours."""
        if self._translator is not None:
            self.populate(self._translator, self._rows, self._icon_map)

    def _emit_double_click(self, item: QTableWidgetItem) -> None:
        row = self.row(item)
        row_data = self.row_context(row)
        if row_data:
            self.row_double_clicked.emit(str(row_data.item_id))

    def set_headers(self, translator: Translator, column_keys: list[str]) -> None:
        labels = [translator.t(key) for key in column_keys]
        current = [self.horizontalHeaderItem(index) for index in range(self.columnCount())]
        if [item.text() if item else "" for item in current] == labels:
            return
        self.column_keys = column_keys
        self._columns_sized = False
        self.setColumnCount(len(column_keys))
        self.setHorizontalHeaderLabels(labels)

    def populate(self, translator: Translator, rows: list[DashboardRow], icon_map: dict[str, QIcon]) -> None:
        self._translator, self._rows, self._icon_map = translator, rows, icon_map
        selected = {(row.kind, row.item_id) for row in self.selected_rows_context()}
        scroll_position = self.verticalScrollBar().value()
        self.setUpdatesEnabled(False)
        try:
            self._fill(translator, rows, icon_map)
            header = self.horizontalHeader()
            header.setSortIndicatorShown(self._sort is not None)
            if self._sort is not None:
                header.setSortIndicator(*self._sort)
                self.sortItems(*self._sort)
            self.apply_filter(self._query)
            self._restore_selection(selected)
            self.verticalScrollBar().setValue(scroll_position)
        finally:
            self.setUpdatesEnabled(True)

    def _restore_selection(self, selected: set[tuple[str, int]]) -> None:
        self.clearSelection()
        model = self.selectionModel()
        flags = model.SelectionFlag.Select | model.SelectionFlag.Rows
        for row_index in range(self.rowCount()):
            row = self.row_context(row_index)
            if row is not None and (row.kind, row.item_id) in selected:
                model.select(self.model().index(row_index, 0), flags)

    def _fill(self, translator: Translator, rows: list[DashboardRow], icon_map: dict[str, QIcon]) -> None:
        colours = palettes.current()
        self.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            display_values = [
                translator.t(value) if self.column_keys[column_index] in {"current_status", "purchase_state"} else value
                for column_index, value in enumerate(row.values)
            ]
            extra_terms = row.context.get("search_terms", []) if isinstance(row.context, dict) else []
            search_blob = _normalize_search_text(" ".join([*display_values, *[str(term) for term in extra_terms]]))
            for column_index, text in enumerate(display_values):
                item = SortableItem(text)
                item.setToolTip(text)
                if row.context.get("late") and self.column_keys[column_index] in {"eta", "days_late"}:
                    item.setForeground(QColor(colours.danger))
                if row.context.get("answer") and self.column_keys[column_index] == "waiting_days":
                    item.setForeground(QColor(colours.danger if row.context["answer"] == "late" else colours.warning))
                if column_index == 0:
                    item.setIcon(icon_map.get(row.state_key, QIcon()))
                    item.setData(Qt.ItemDataRole.UserRole, row)
                    item.setData(Qt.ItemDataRole.UserRole + 1, search_blob)
                self.setItem(row_index, column_index, item)
            self.setRowHeight(row_index, 32)
        if rows and not self._columns_sized:
            self._columns_sized = True
            self.resizeColumnsToContents()
            for column_index, key in enumerate(self.column_keys):
                if key in {"designation", "remark", "remarks", "shared_with"}:
                    width = max(self.columnWidth(column_index), 220)
                else:
                    width = max(self.columnWidth(column_index), 120)
                self.setColumnWidth(column_index, min(width, 420))

    def row_context(self, row_index: int) -> DashboardRow | None:
        item = self.item(row_index, 0)
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def selected_rows_context(self) -> list[DashboardRow]:
        contexts: list[DashboardRow] = []
        for row_index in sorted({index.row() for index in self.selectionModel().selectedRows()}):
            row = self.row_context(row_index)
            if row is not None:
                contexts.append(row)
        return contexts

    def current_row_context(self) -> DashboardRow | None:
        selection = self.selected_rows_context()
        return selection[0] if selection else None

    def apply_filter(self, query: str) -> int:
        self._query = query
        words = _normalize_search_text(query).split()
        visible_count = 0
        for row_index in range(self.rowCount()):
            item = self.item(row_index, 0)
            haystack = ""
            if item is not None:
                haystack = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
            matched = all(word in haystack for word in words)
            self.setRowHidden(row_index, not matched)
            if matched:
                visible_count += 1
        return visible_count


class OrderDialog(QDialog):
    def __init__(self, repo: DossierFlowRepository, translator: Translator, fiche_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.translator = translator
        self.fiche_id = fiche_id
        self.fiche = self.repo.get_fiche(fiche_id)

        self.setObjectName("DialogCard")
        self.setModal(True)
        self.resize(380, 160)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.date_edit = DateField()
        self.date_edit.setDate(QDate.currentDate())
        self.clear_check = QCheckBox()
        self.clear_check.toggled.connect(lambda checked: self.date_edit.setEnabled(not checked))
        if self.fiche and self.fiche["date_commande"]:
            self.date_edit.setDate(parse_db_date(self.fiche["date_commande"]))
            self.clear_check.setChecked(False)
        else:
            self.clear_check.setChecked(True)
        form.addRow(self.translator.t("order_date"), self.date_edit)
        form.addRow(self.translator.t("not_yet"), self.clear_check)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.apply_language()

    def apply_language(self) -> None:
        self.setWindowTitle(self.translator.t("order_info"))
        self.clear_check.setText(self.translator.t("not_yet"))

    def accept(self) -> None:
        value = None if self.clear_check.isChecked() else qdate_to_db(self.date_edit.date())
        self.repo.set_order_date(self.fiche_id, value)
        super().accept()


DECISION_ORDER = ("in_progress", "approved_a", "approved_b", "rejected_c")


class NoteDialog(QDialog):
    """A whole remark, which a cell of a table cannot show. Accepted when the user wants to change it."""

    def __init__(self, translator: Translator, title: str, subject: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(520, 300)
        layout = QVBoxLayout(self)
        heading = QLabel(subject)
        heading.setWordWrap(True)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        palettes.paint(heading, "font-size: 11.5pt; font-weight: 700; color: @link@;")
        layout.addWidget(heading)
        self.text = QTextEdit()
        self.text.setPlainText(text)
        self.text.setReadOnly(True)
        layout.addWidget(self.text, 1)
        buttons = QDialogButtonBox()
        self.edit_button = buttons.addButton(translator.t("edit"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.close_button = buttons.addButton(translator.t("drive_close"), QDialogButtonBox.ButtonRole.RejectRole)
        self.close_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


def typed(field: QLineEdit, before: str | None) -> str:
    """The text of a field; what was not touched keeps its line breaks, which a line cannot hold."""
    return field.text() if field.text() != QLineEdit(before or "").text() else before or ""


def note_field(text: str) -> QTextEdit:
    field = QTextEdit()
    field.setAcceptRichText(False)
    field.setTabChangesFocus(True)
    field.setPlainText(text)
    field.setFixedHeight(64)
    return field


class EditDialog(QDialog):
    """Everything that was typed about an article and its file, to correct a mistake."""

    def __init__(self, repo: DossierFlowRepository, translator: Translator, row: DashboardRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.translator = translator
        self.row = row
        t = translator.t
        self.setWindowTitle(t("edit"))
        self.resize(560, 300)
        layout = QVBoxLayout(self)
        page = QWidget()
        self.form = form = QFormLayout(page)
        area = QScrollArea()   # for the small screens
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(page)
        layout.addWidget(area, 1)

        self.fiche_id = row.fiche_id if row.kind == "ref" else row.fiche_id or row.item_id
        data = self.fiche_data = self.repo.get_fiche(self.fiche_id) if self.fiche_id else None
        self.ref_id = int(data["ref_id"]) if data and data["ref_id"] is not None else row.ref_id or row.item_id
        ref = self.repo.get_ref(self.ref_id)

        self.code_ref_edit = QLineEdit(ref["code_ref"] if ref else "")
        self.ref_designation = (ref["designation"] if ref else "") or ""
        self.ref_designation_edit = QLineEdit(self.ref_designation)
        self.remarks_edit = note_field((ref["remarques"] if ref else "") or "")
        if data:
            self._add_heading("edit_article")
        form.addRow(t("code_ref"), self.code_ref_edit)
        form.addRow(t("designation"), self.ref_designation_edit)
        form.addRow(t("remarks"), self.remarks_edit)
        if data:
            self._add_fiche_fields(data)
        for field in [*page.findChildren(QComboBox), *page.findChildren(QDateEdit)]:
            field.installEventFilter(self)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        """The wheel moves the page; it must not change a date or a decision on its way."""
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def _add_heading(self, key: str) -> None:
        heading = QLabel(self.translator.t(key))
        palettes.paint(heading, "font-size: 11.5pt; font-weight: 700; color: @link@;")
        self.form.addRow(heading)

    def _add_fiche_fields(self, data: sqlite3.Row) -> None:
        t, form = self.translator.t, self.form
        self.resize(640, min(860, QGuiApplication.primaryScreen().availableGeometry().height() - 60))
        self._add_heading("edit_file")
        self.fn_edit = QLineEdit(data["fn_code"] or "")
        self.designation_edit = QLineEdit(data["designation_snap"] or "")
        self.revision_combo = QComboBox()
        self.revision_combo.addItems([f"{value:02d}" for value in range(1, 100)])
        select_or_add(self.revision_combo, str(data["revision"] or "01").strip())
        self.sent_date_edit = OptionalDateField(self.translator)
        self.sent_date_edit.set_db_value(data["date_envoi"])
        self.sent_bordereau_edit = QLineEdit(data["ref_bordereau"] or "")
        form.addRow(t("fn_code"), self.fn_edit)
        form.addRow(t("designation"), self.designation_edit)
        form.addRow(t("revision"), self.revision_combo)
        form.addRow(t("sent_date"), self.sent_date_edit)
        form.addRow(t("sent_bordereau"), self.sent_bordereau_edit)

        self._add_heading("edit_answer")
        self.decision_combo = QComboBox()
        for code in DECISION_ORDER:
            self.decision_combo.addItem(t(f"decision_{code}"), code)
        self.old_decision = self.repo.normalize_status_code(data["statut"])
        self.decision_combo.setCurrentIndex(self.decision_combo.findData(self.old_decision))
        self.response_received_check = QCheckBox()
        self.response_received_check.setChecked(bool(data["date_retour"] or data["ref_bordereau_retour"]))
        self.response_date_edit = DateField()
        self.response_date_edit.setDate(parse_db_date(data["date_retour"]) if data["date_retour"] else QDate.currentDate())
        self.response_bordereau_edit = QLineEdit(data["ref_bordereau_retour"] or "")
        self.reason_label = QLabel()
        self.reason_edit = note_field(data["motif"] or "")
        self.lifted_date = OptionalDateField(self.translator)
        self.lifted_date.na_check.setText(t("not_yet"))
        self.lifted_date.set_db_value(data["date_levee"])
        self.order_confirmed_check = QCheckBox()
        self.order_confirmed_check.setChecked(bool(data["date_commande"]))
        self.order_date_edit = DateField()
        self.order_date_edit.setDate(parse_db_date(data["date_commande"]) if data["date_commande"] else QDate.currentDate())
        self.shipped = bool(self.repo.fetch_shipments(int(data["id"])))
        form.addRow(t("decision"), self.decision_combo)
        form.addRow(t("response_received"), self.response_received_check)
        form.addRow(t("response_date"), self.response_date_edit)
        form.addRow(t("response_bordereau"), self.response_bordereau_edit)
        form.addRow(self.reason_label, self.reason_edit)
        form.addRow(t("reservations_lifted"), self.lifted_date)
        form.addRow(t("order_confirmed"), self.order_confirmed_check)
        form.addRow(t("order_date"), self.order_date_edit)

        self.response_received_check.toggled.connect(self._refresh_fields)
        self.order_confirmed_check.toggled.connect(self._refresh_fields)
        self.decision_combo.currentIndexChanged.connect(self._decision_chosen)
        self._refresh_fields()

    def _decision_chosen(self) -> None:
        self.response_received_check.setChecked(self.decision_combo.currentData() != "in_progress")
        self._refresh_fields()

    def _refresh_fields(self) -> None:
        decision = self.decision_combo.currentData()
        for field, shown in (
            (self.reason_edit, decision in {"rejected_c", "approved_b"}),
            (self.lifted_date, decision == "approved_b"),
            (self.order_confirmed_check, decision in {"approved_a", "approved_b"}),
            (self.order_date_edit, decision in {"approved_a", "approved_b"}),
        ):
            self.form.setRowVisible(field, shown)
        self.reason_label.setText(self.translator.t("reservations" if decision == "approved_b" else "reason_if_rejected"))
        self.response_date_edit.setEnabled(self.response_received_check.isChecked())
        self.response_bordereau_edit.setEnabled(self.response_received_check.isChecked())
        # What has left was ordered: the date can be corrected, not removed.
        self.order_confirmed_check.setEnabled(not (self.shipped and self.fiche_data["date_commande"]))
        self.order_date_edit.setEnabled(self.order_confirmed_check.isChecked())

    def _save(self) -> None:
        if not self.fiche_data:
            self.repo.update_ref_identity(
                self.ref_id, self.code_ref_edit.text(), typed(self.ref_designation_edit, self.ref_designation), self.remarks_edit.toPlainText()
            )
            return
        has_response = self.response_received_check.isChecked()
        decision = str(self.decision_combo.currentData())
        approved = decision in {"approved_a", "approved_b"}
        self.repo.update_fiche_details(
            int(self.fiche_data["id"]),
            self.fn_edit.text(),
            typed(self.designation_edit, self.fiche_data["designation_snap"]),
            self.code_ref_edit.text(),
            self.sent_date_edit.db_value(),
            self.sent_bordereau_edit.text(),
            qdate_to_db(self.response_date_edit.date()) if has_response else None,
            self.response_bordereau_edit.text() if has_response else "",
            update_order=approved and (int(self.fiche_data["stage"] or 0) >= 3 or decision != self.old_decision),
            order_date=qdate_to_db(self.order_date_edit.date()) if self.order_confirmed_check.isChecked() else None,
            ref_designation=typed(self.ref_designation_edit, self.ref_designation),
            remarks=self.remarks_edit.toPlainText(),
            revision=self.revision_combo.currentText(),
            decision=decision,
            reason=self.reason_edit.toPlainText(),
            lifted_date=self.lifted_date.db_value(),
        )

    def accept(self) -> None:
        try:
            self._save()
        except sqlite3.IntegrityError as exc:
            error_key = "duplicate_ref" if "duplicate_ref" in str(exc) else "duplicate_fn"
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t(error_key))
            return
        except ValueError as exc:
            QMessageBox.warning(self, self.translator.t("warning"), error_text(self.translator, exc))
            return
        super().accept()


class HistoryDialog(QDialog):
    """One line of the history, to correct a mistake."""

    def __init__(self, repo: DossierFlowRepository, translator: Translator, entry: sqlite3.Row, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo, self.entry = repo, entry
        t = translator.t
        self.setWindowTitle(t("edit_history_entry"))
        self.resize(460, 280)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.revision_combo = QComboBox()
        self.revision_combo.addItems([f"{value:02d}" for value in range(1, 100)])
        select_or_add(self.revision_combo, str(entry["revision"] or "01").strip())
        self.decision_combo = QComboBox()
        for code in DECISION_ORDER:
            self.decision_combo.addItem(t(f"decision_{code}"), code)
        self.decision_combo.setCurrentIndex(self.decision_combo.findData(repo.normalize_status_code(entry["statut_old"])))
        self.date_edit = OptionalDateField(translator)
        self.date_edit.set_db_value(entry["date_action"])
        self.reason_edit = note_field(entry["motif_old"] or "")
        form.addRow(t("revision"), self.revision_combo)
        form.addRow(t("decision"), self.decision_combo)
        form.addRow(t("date"), self.date_edit)
        form.addRow(t("note"), self.reason_edit)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self) -> None:
        self.repo.update_history_entry(
            int(self.entry["id"]),
            self.revision_combo.currentText(),
            str(self.decision_combo.currentData()),
            self.date_edit.db_value(),
            self.reason_edit.toPlainText(),
        )
        super().accept()


class CreateFicheDialog(QDialog):
    def __init__(self, repo: DossierFlowRepository, translator: Translator, ref_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.translator = translator
        self.ref_id = ref_id
        self.ref_data = self.repo.get_ref(ref_id)

        self.resize(420, 300)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.fn_label = QLabel()
        self.designation_label = QLabel()
        self.revision_label = QLabel()
        self.sent_date_label = QLabel()
        self.sent_bordereau_label = QLabel()
        self.fn_combo = QComboBox()
        self.fn_combo.setEditable(True)
        self.fn_combo.addItems(self.repo.available_fn_codes())
        self.designation_edit = QLineEdit(self.ref_data["designation"] if self.ref_data else "")
        self.revision_combo = QComboBox()
        self.revision_combo.addItems([f"{value:02d}" for value in range(1, 21)])
        self.sent_date = DateField()
        self.sent_date.setDate(QDate.currentDate())
        self.sent_bordereau_edit = QLineEdit()
        form.addRow(self.fn_label, self.fn_combo)
        form.addRow(self.designation_label, self.designation_edit)
        form.addRow(self.revision_label, self.revision_combo)
        form.addRow(self.sent_date_label, self.sent_date)
        form.addRow(self.sent_bordereau_label, self.sent_bordereau_edit)
        layout.addLayout(form)
        self.form = form

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.apply_language()

    def apply_language(self) -> None:
        self.setWindowTitle(self.translator.t("create_fiche_title"))
        self.fn_label.setText(self.translator.t("fn_code"))
        self.designation_label.setText(self.translator.t("designation"))
        self.revision_label.setText(self.translator.t("revision"))
        self.sent_date_label.setText(self.translator.t("sent_date"))
        self.sent_bordereau_label.setText(self.translator.t("sent_bordereau"))

    def accept(self) -> None:
        try:
            self.repo.create_fiche(
                self.fn_combo.currentText(),
                self.ref_id,
                self.designation_edit.text(),
                self.revision_combo.currentText(),
                qdate_to_db(self.sent_date.date()),
                self.sent_bordereau_edit.text(),
            )
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t("duplicate_fn"))
            return
        except ValueError as exc:
            QMessageBox.warning(self, self.translator.t("warning"), error_text(self.translator, exc))
            return
        super().accept()


class StatusDialog(QDialog):
    def __init__(self, repo: DossierFlowRepository, translator: Translator, fiche_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.translator = translator
        self.fiche_id = fiche_id
        self.fiche = self.repo.get_fiche(fiche_id)
        self.current_stage = int(self.fiche["stage"] or 0) if self.fiche else 0

        self.resize(560, 620)
        root = QVBoxLayout(self)
        self.current_rev_label = QLabel()
        palettes.paint(self.current_rev_label, "font-size: 14pt; font-weight: 700; color: @link@;")
        root.addWidget(self.current_rev_label)

        self.form = QFormLayout()
        self.status_labels = {
            "revision": QLabel(),
            "decision": QLabel(),
            "resubmit_date": QLabel(),
            "resubmit_bordereau": QLabel(),
            "return_date": QLabel(),
            "response_bordereau": QLabel(),
            "reason": QLabel(),
            "lifted_date": QLabel(),
            "order_date": QLabel(),
            "not_yet": QLabel(),
        }
        self.revision_combo = QComboBox()
        self.revision_combo.addItems([f"{value:02d}" for value in range(1, 100)])
        self.decision_combo = QComboBox()
        for code in ["in_progress", "approved_a", "approved_b", "rejected_c"]:
            self.decision_combo.addItem(code, code)
        self.resubmit_date = DateField()
        self.resubmit_date.setDate(QDate.currentDate())
        self.resubmit_bordereau = QLineEdit()
        self.return_date = DateField()
        self.return_date.setDate(QDate.currentDate())
        self.response_bordereau_edit = QLineEdit()
        self.reason_edit = QLineEdit()
        self.lifted_date = OptionalDateField(translator)
        self.order_date = DateField()
        self.order_date.setDate(QDate.currentDate())
        self.not_yet_check = QCheckBox()

        self.form.addRow(self.status_labels["revision"], self.revision_combo)
        self.form.addRow(self.status_labels["decision"], self.decision_combo)
        self.form.addRow(self.status_labels["resubmit_date"], self.resubmit_date)
        self.form.addRow(self.status_labels["resubmit_bordereau"], self.resubmit_bordereau)
        self.form.addRow(self.status_labels["return_date"], self.return_date)
        self.form.addRow(self.status_labels["response_bordereau"], self.response_bordereau_edit)
        self.form.addRow(self.status_labels["reason"], self.reason_edit)
        self.form.addRow(self.status_labels["lifted_date"], self.lifted_date)
        self.form.addRow(self.status_labels["order_date"], self.order_date)
        self.form.addRow(self.status_labels["not_yet"], self.not_yet_check)
        root.addLayout(self.form)

        self.decision_combo.currentIndexChanged.connect(self._update_visibility)
        self.not_yet_check.toggled.connect(lambda checked: self.order_date.setEnabled(not checked))

        history_title = QLabel()
        palettes.paint(history_title, "font-weight: 700; color: @menu@;")
        root.addWidget(history_title)
        self.history_title = history_title

        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(["Rev", "Status", "Date", "Note"])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.history_table, 1)

        self.history_table.itemDoubleClicked.connect(lambda _item: self.edit_history_entry())
        self.history_table.itemSelectionChanged.connect(self._refresh_history_buttons)

        actions = QHBoxLayout()
        self.edit_history_button = QPushButton()
        self.edit_history_button.clicked.connect(self.edit_history_entry)
        actions.addWidget(self.edit_history_button)
        self.delete_history_button = QPushButton()
        self.delete_history_button.clicked.connect(self.delete_history_entry)
        actions.addWidget(self.delete_history_button)
        actions.addStretch(1)
        root.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.load_values()
        self.apply_language()

    def _next_revision_text(self, revision: str | None) -> str:
        try:
            return f"{min(max(int(str(revision or '01')), 1) + 1, 99):02d}"
        except ValueError:
            return str(revision or "01")

    def load_values(self) -> None:
        current_rev = str((self.fiche["revision"] if self.fiche else "") or "01").strip()
        if self.current_stage == 2:
            select_or_add(self.revision_combo, self._next_revision_text(current_rev))
        else:
            select_or_add(self.revision_combo, current_rev)
        decision = self.repo.normalize_status_code(self.fiche["statut"] if self.fiche else None)
        if self.current_stage == 2:
            decision = "in_progress"
        self.decision_combo.setCurrentIndex(max(0, self.decision_combo.findData(decision)))
        if self.fiche and self.fiche["date_retour"]:
            self.return_date.setDate(parse_db_date(self.fiche["date_retour"]))
        if self.fiche and self.fiche["ref_bordereau_retour"]:
            self.response_bordereau_edit.setText(self.fiche["ref_bordereau_retour"])
        if self.fiche and self.fiche["motif"]:
            self.reason_edit.setText(self.fiche["motif"])
        self.lifted_date.set_db_value(self.fiche["date_levee"] if self.fiche else None)
        if self.fiche and self.fiche["date_commande"]:
            self.order_date.setDate(parse_db_date(self.fiche["date_commande"]))
            self.not_yet_check.setChecked(False)
        else:
            self.not_yet_check.setChecked(True)
        self._update_visibility()
        self.refresh_history()

    def _update_visibility(self) -> None:
        decision = str(self.decision_combo.currentData())
        rejected = decision == "rejected_c"
        approved = decision in {"approved_a", "approved_b"}
        resubmitting = self.current_stage == 2 and decision == "in_progress"
        self.status_labels["resubmit_date"].setVisible(resubmitting)
        self.resubmit_date.setVisible(resubmitting)
        self.status_labels["resubmit_bordereau"].setVisible(resubmitting)
        self.resubmit_bordereau.setVisible(resubmitting)
        self.status_labels["return_date"].setVisible(decision != "in_progress" and not resubmitting)
        self.return_date.setVisible(decision != "in_progress" and not resubmitting)
        self.status_labels["response_bordereau"].setVisible(decision != "in_progress" and not resubmitting)
        self.response_bordereau_edit.setVisible(decision != "in_progress" and not resubmitting)
        reserved = decision == "approved_b"
        self.status_labels["reason"].setText(self.translator.t("reservations" if reserved else "reason_if_rejected"))
        self.status_labels["reason"].setVisible(rejected or reserved)
        self.reason_edit.setVisible(rejected or reserved)
        self.status_labels["lifted_date"].setVisible(reserved)
        self.lifted_date.setVisible(reserved)
        self.status_labels["order_date"].setVisible(approved)
        self.order_date.setVisible(approved)
        self.status_labels["not_yet"].setVisible(approved)
        self.not_yet_check.setVisible(approved)

    def refresh_history(self) -> None:
        rows = self.repo.fetch_history(self.fiche_id)
        self.history_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            status = self.translator.t(f"decision_{self.repo.normalize_status_code(row['statut_old'])}")
            values = [row["revision"] or "", status, date_db_to_display(row["date_action"]), row["motif_old"] or ""]
            for col_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col_index == 0:
                    item.setData(Qt.ItemDataRole.UserRole, int(row["id"]))
                self.history_table.setItem(row_index, col_index, item)
                item.setToolTip(str(value))
        self.history_table.resizeColumnsToContents()
        self._refresh_history_buttons()

    def _refresh_history_buttons(self) -> None:
        chosen = bool(self.history_table.selectionModel().selectedRows())
        self.edit_history_button.setEnabled(chosen)
        self.delete_history_button.setEnabled(chosen)

    def edit_history_entry(self) -> None:
        selection = self.history_table.selectionModel().selectedRows()
        if not selection:
            return
        history_id = self.history_table.item(selection[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        entry = next(row for row in self.repo.fetch_history(self.fiche_id) if row["id"] == history_id)
        if HistoryDialog(self.repo, self.translator, entry, self).exec():
            self.refresh_history()

    def delete_history_entry(self) -> None:
        selection = self.history_table.selectionModel().selectedRows()
        if not selection:
            return
        if not confirm_delete(self, self.translator, self.repo):
            return
        history_id = self.history_table.item(selection[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        self.repo.delete_history_entry(int(history_id))
        self.refresh_history()

    def apply_language(self) -> None:
        self.setWindowTitle(self.translator.t("status_dialog_title"))
        self.current_rev_label.setText(f"{self.translator.t('current_revision')}: {self.fiche['revision'] if self.fiche else '01'}")
        self.status_labels["revision"].setText(self.translator.t("new_revision"))
        self.status_labels["decision"].setText(self.translator.t("decision_label"))
        self.status_labels["resubmit_date"].setText(self.translator.t("resubmission_date"))
        self.status_labels["resubmit_bordereau"].setText(self.translator.t("resubmission_bordereau"))
        self.status_labels["return_date"].setText(self.translator.t("return_or_validation_date"))
        self.status_labels["response_bordereau"].setText(self.translator.t("response_bordereau"))
        self.status_labels["lifted_date"].setText(self.translator.t("reservations_lifted"))
        self.lifted_date.na_check.setText(self.translator.t("not_yet"))
        self.status_labels["order_date"].setText(self.translator.t("order_date_optional"))
        self.status_labels["not_yet"].setText(self.translator.t("not_yet"))
        self.not_yet_check.setText(self.translator.t("not_yet"))
        for index, code in enumerate(["in_progress", "approved_a", "approved_b", "rejected_c"]):
            self.decision_combo.setItemText(index, self.translator.t(f"decision_{code}"))
        self.history_title.setText(self.translator.t("history"))
        self.edit_history_button.setText(self.translator.t("edit_history_entry"))
        self.delete_history_button.setText(self.translator.t("delete_history_entry"))
        self.history_table.setHorizontalHeaderLabels(["Rev", self.translator.t("decision"), self.translator.t("sent_date"), self.translator.t("note")])
        self._update_visibility()
        self.refresh_history()

    def accept(self) -> None:
        decision = str(self.decision_combo.currentData())
        if decision == "rejected_c" and not self.reason_edit.text().strip():
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t("invalid_form"))
            return
        try:
            if self.current_stage == 2 and decision == "in_progress":
                self.repo.resubmit_rejected_fiche(
                    self.fiche_id,
                    self.revision_combo.currentText(),
                    qdate_to_db(self.resubmit_date.date()),
                    self.resubmit_bordereau.text(),
                )
            else:
                self.repo.save_status_update(
                    self.fiche_id,
                    self.revision_combo.currentText(),
                    decision,
                    None if decision == "in_progress" else qdate_to_db(self.return_date.date()),
                    self.reason_edit.text(),
                    qdate_to_db(self.order_date.date()),
                    self.not_yet_check.isChecked(),
                    self.response_bordereau_edit.text(),
                    self.lifted_date.db_value(),
                )
        except ValueError as exc:
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t(str(exc)))
            return
        super().accept()


class LogisticsDialog(QDialog):
    def __init__(self, repo: DossierFlowRepository, translator: Translator, fiche_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.translator = translator
        self.fiche_id = fiche_id
        self.selected_shipment_id: int | None = None
        self.add_mode = True
        self.fiche = self.repo.get_fiche(fiche_id)

        self.resize(1080, 720)
        root = QVBoxLayout(self)

        self.title_label = QLabel()
        self.subtitle_label = QLabel()
        palettes.paint(self.title_label, "font-size: 16pt; font-weight: 800; color: @link@;")
        self.subtitle_label.setWordWrap(True)
        root.addWidget(self.title_label)
        root.addWidget(self.subtitle_label)

        self.table = QTableWidget(0, 8)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.load_selected_shipment)
        self.table.itemDoubleClicked.connect(self.open_tracking)
        root.addWidget(self.table, 1)

        form_card = QFrame()
        form_card.setObjectName("DialogCard")
        form_layout = QGridLayout(form_card)
        self.container_edit = QLineEdit()
        self.carrier_combo = QComboBox()
        self.carrier_combo.addItem("")
        self.carrier_combo.addItems(sorted(TRACKING_URLS.keys()))
        self.departure_date = OptionalDateField(self.translator)
        self.eta_date = OptionalDateField(self.translator)
        self.port_date = OptionalDateField(self.translator)
        self.site_date = OptionalDateField(self.translator)
        self.note_edit = QTextEdit()
        self.note_edit.setFixedHeight(90)

        self.form_labels = {
            "container": QLabel(),
            "carrier": QLabel(),
            "departure": QLabel(),
            "eta": QLabel(),
            "port": QLabel(),
            "site": QLabel(),
            "note": QLabel(),
        }
        form_layout.addWidget(self.form_labels["container"], 0, 0)
        form_layout.addWidget(self.container_edit, 0, 1)
        form_layout.addWidget(self.form_labels["carrier"], 0, 2)
        form_layout.addWidget(self.carrier_combo, 0, 3)
        form_layout.addWidget(self.form_labels["departure"], 1, 0)
        form_layout.addWidget(self.departure_date, 1, 1)
        form_layout.addWidget(self.form_labels["eta"], 1, 2)
        form_layout.addWidget(self.eta_date, 1, 3)
        form_layout.addWidget(self.form_labels["port"], 2, 0)
        form_layout.addWidget(self.port_date, 2, 1)
        form_layout.addWidget(self.form_labels["site"], 2, 2)
        form_layout.addWidget(self.site_date, 2, 3)
        form_layout.addWidget(self.form_labels["note"], 3, 0)
        form_layout.addWidget(self.note_edit, 3, 1, 1, 3)
        root.addWidget(form_card)

        actions = QHBoxLayout()
        self.new_button = QPushButton()
        self.delete_button = QPushButton()
        self.update_button = QPushButton()
        self.save_button = QPushButton()
        self.copy_label = QLabel()
        self.copy_label.setObjectName("MutedLabel")
        actions.addWidget(self.new_button)
        actions.addWidget(self.delete_button)
        actions.addWidget(self.update_button)
        actions.addStretch(1)
        actions.addWidget(self.copy_label)
        actions.addWidget(self.save_button)
        root.addLayout(actions)

        self.new_button.clicked.connect(self.clear_form)
        self.delete_button.clicked.connect(self.delete_current_shipment)
        self.update_button.clicked.connect(self.update_current_shipment)
        self.save_button.clicked.connect(self.save_current_shipment)

        self.apply_language()
        self.refresh_shipments()
        self.clear_form()

    def apply_language(self) -> None:
        self.setWindowTitle(self.translator.t("logistics_title"))
        self.title_label.setText(f"{self.translator.t('logistics_title')} - {self.fiche['fn_code'] if self.fiche else ''}")
        self.subtitle_label.setText(self.fiche["designation_snap"] if self.fiche else "")
        self.table.setHorizontalHeaderLabels(
            [
                self.translator.t("container"),
                self.translator.t("carrier"),
                self.translator.t("departure"),
                self.translator.t("eta"),
                self.translator.t("port_arrival"),
                self.translator.t("site_arrival"),
                self.translator.t("remark"),
                self.translator.t("shared_with"),
            ]
        )
        self.form_labels["container"].setText(self.translator.t("container"))
        self.form_labels["carrier"].setText(self.translator.t("carrier"))
        self.form_labels["departure"].setText(self.translator.t("departure"))
        self.form_labels["eta"].setText(self.translator.t("eta"))
        self.form_labels["port"].setText(self.translator.t("port_arrival"))
        self.form_labels["site"].setText(self.translator.t("site_arrival"))
        self.form_labels["note"].setText(self.translator.t("note"))
        self.departure_date.set_translator(self.translator)
        self.eta_date.set_translator(self.translator)
        self.port_date.set_translator(self.translator)
        self.site_date.set_translator(self.translator)
        self.new_button.setText(self.translator.t("new_shipment"))
        self.delete_button.setText(self.translator.t("delete_shipment"))
        self.update_button.setText(self.translator.t("update_shipment"))
        self.save_button.setText(self.translator.t("save_shipment"))

    def refresh_shipments(self, select_id: int | None = None) -> None:
        rows = self.repo.fetch_shipments(self.fiche_id)
        index = self.repo.build_container_index()
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        fn_code = self.fiche["fn_code"] if self.fiche else ""
        for row_index, row in enumerate(rows):
            values = [
                row["container_num"] or "",
                row["navire"] or "",
                date_db_to_display(row["date_expedition"]),
                date_db_to_display(row["date_eta"]),
                date_db_to_display(row["date_arrivee_port"]),
                date_db_to_display(row["date_site"]),
                row["note"] or "",
                self.repo.shared_with_for_container(row["container_num"] or "", fn_code, index),
            ]
            for col_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col_index == 0:
                    item.setData(Qt.ItemDataRole.UserRole, int(row["id"]))
                self.table.setItem(row_index, col_index, item)
        self.table.resizeColumnsToContents()
        if select_id is not None:
            for row_index in range(self.table.rowCount()):
                if self.table.item(row_index, 0).data(Qt.ItemDataRole.UserRole) == select_id:
                    self.table.setCurrentCell(row_index, 0)   # selectRow can select nothing from right to left
                    break
        self.table.blockSignals(False)
        if select_id is not None:
            self.load_selected_shipment()

    def clear_form(self) -> None:
        self.selected_shipment_id = None
        self.add_mode = True
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        self.container_edit.clear()
        self.carrier_combo.setCurrentText("")
        self.departure_date.setDate(QDate.currentDate())
        self.eta_date.clear_to_na()
        self.port_date.clear_to_na()
        self.site_date.clear_to_na()
        self.note_edit.clear()
        self.update_button.setEnabled(False)

    def load_selected_shipment(self) -> None:
        row_index = self.table.currentRow()
        if row_index < 0:
            return
        shipment_id = self.table.item(row_index, 0).data(Qt.ItemDataRole.UserRole)
        shipment = self.repo.get_shipment(int(shipment_id))
        if not shipment:
            return
        self.selected_shipment_id = int(shipment["id"])
        self.add_mode = False
        self.update_button.setEnabled(True)
        self.container_edit.setText(shipment["container_num"] or "")
        select_or_add(self.carrier_combo, shipment["navire"] or "")
        self.departure_date.set_db_value(shipment["date_expedition"])
        self.eta_date.set_db_value(shipment["date_eta"])
        self.port_date.set_db_value(shipment["date_arrivee_port"])
        self.site_date.set_db_value(shipment["date_site"])
        self.note_edit.setPlainText(shipment["note"] or "")
        self.copy_container_only()

    def copy_container_only(self) -> None:
        container = self.container_edit.text().strip()
        if not container:
            return
        QGuiApplication.clipboard().setText(container)
        self.copy_label.setText(f"{self.translator.t('copy_notice')}: {container}")

    def open_tracking(self, *_args) -> None:
        self.copy_container_only()
        carrier = self.carrier_combo.currentText().strip()
        url = TRACKING_URLS.get(carrier, "")
        if url:
            webbrowser.open(url)
            self.copy_label.setText(self.translator.t("tracking_opened"))
        else:
            self.copy_label.setText(self.translator.t("copied_without_link"))

    def save_current_shipment(self) -> None:
        container_text = self.container_edit.text().strip()
        if not container_text:
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t("invalid_form"))
            return
        try:
            saved_id = self.repo.save_shipment(
                self.fiche_id,
                None,
                container_text,
                self.carrier_combo.currentText(),
                self.departure_date.db_value(),
                self.eta_date.db_value(),
                self.port_date.db_value(),
                self.site_date.db_value(),
                self.note_edit.toPlainText(),
            )
        except Exception as exc:
            QMessageBox.warning(self, self.translator.t("error"), error_text(self.translator, exc))
            return
        self.refresh_shipments(saved_id)
        self.copy_container_only()
        self.accept()

    def update_current_shipment(self) -> None:
        if self.selected_shipment_id is None:
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t("invalid_form"))
            return
        container_text = self.container_edit.text().strip()
        if not container_text:
            QMessageBox.warning(self, self.translator.t("warning"), self.translator.t("invalid_form"))
            return
        try:
            saved_id = self.repo.save_shipment(
                self.fiche_id,
                self.selected_shipment_id,
                container_text,
                self.carrier_combo.currentText(),
                self.departure_date.db_value(),
                self.eta_date.db_value(),
                self.port_date.db_value(),
                self.site_date.db_value(),
                self.note_edit.toPlainText(),
            )
        except Exception as exc:
            QMessageBox.warning(self, self.translator.t("error"), error_text(self.translator, exc))
            return
        self.refresh_shipments(saved_id)
        self.copy_container_only()
        self.accept()

    def delete_current_shipment(self) -> None:
        if self.selected_shipment_id is None:
            return
        if not confirm_delete(self, self.translator, self.repo):
            return
        self.repo.delete_shipment(self.fiche_id, self.selected_shipment_id)
        self.refresh_shipments()
        self.clear_form()


def open_document(store: attachments.AttachmentStore, item: attachments.Attachment) -> None:
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(store.copy_to_open(item)))):
        raise ValueError("attachment_no_program")


class AttachmentsDialog(QDialog):
    """The documents of a file, and those of the other submissions of its article."""

    def __init__(self, repo: DossierFlowRepository, translator: Translator, fiche_id: int, subject: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo, self.translator, self.fiche_id = repo, translator, fiche_id
        self.store = attachments.AttachmentStore(repo.db_path)
        self.items: list[attachments.Attachment] = []
        t = translator.t
        self.setWindowTitle(t("attachments"))
        self.setAcceptDrops(True)
        self.resize(820, 480)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        heading = QLabel(t("attachments_of", name=subject))
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        palettes.paint(heading, "font-size: 11.5pt; font-weight: 700; color: @link@;")
        layout.addWidget(heading)

        add_row = QHBoxLayout()
        self.kind_combo = QComboBox()
        for kind in attachments.KINDS:
            self.kind_combo.addItem(self._kind_text(kind), kind)
        self.add_button = QPushButton(t("attachment_add"))
        self.add_button.setProperty("accent", True)
        add_row.addWidget(QLabel(t("attachment_kind")))
        add_row.addWidget(self.kind_combo, 1)
        add_row.addWidget(self.add_button)
        layout.addLayout(add_row)
        self.hint_label = QLabel()
        self.hint_label.setObjectName("MutedLabel")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [t("attachment_kind"), t("revision"), t("attachment_file"), t("attachment_size"), t("attachment_added_at")]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.open_button = QPushButton(t("attachment_open"))
        self.save_button = QPushButton(t("attachment_save"))
        self.kind_button = QPushButton(t("attachment_change_kind"))
        kinds = QMenu(self.kind_button)
        for kind in attachments.KINDS:
            kinds.addAction(self._kind_text(kind)).triggered.connect(lambda _checked=False, chosen=kind: self.change_kind(chosen))
        self.kind_button.setMenu(kinds)
        self.delete_button = QPushButton(t("delete"))
        self.close_button = QPushButton(t("drive_close"))
        for button in (self.open_button, self.save_button, self.kind_button, self.delete_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)   # Enter opens the selected document

        self.kind_combo.currentIndexChanged.connect(self._refresh_hint)
        self.add_button.clicked.connect(self.choose_files)
        self.open_button.clicked.connect(self.open_selected)
        self.save_button.clicked.connect(self.save_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.close_button.clicked.connect(self.accept)
        self.table.itemSelectionChanged.connect(self._refresh_buttons)
        self.table.itemActivated.connect(lambda _item: self.open_selected())
        self._refresh_hint()
        self.refresh()

    def _kind_text(self, kind: str) -> str:
        return self.translator.t(f"attachment_kind_{kind}")

    def _refresh_hint(self) -> None:
        t, column = self.translator.t, attachments.NUMBER_COLUMNS.get(self.kind_combo.currentData())
        text = t("attachment_drop_hint")
        if column:
            number = str(self.repo.get_fiche(self.fiche_id)[column] or "").strip()
            key = attachments.number_key(number)
            count = sum(attachments.number_key(row[0]) == key for row in self.repo.conn.execute(f"SELECT {column} FROM fiches"))
            text = t("attachment_shared_hint", number=number, count=count) if key else t("attachment_no_number")
        self.hint_label.setText(text)

    def refresh(self) -> None:
        self.items = self.store.for_fiche(self.repo, self.fiche_id)
        self.table.setRowCount(len(self.items))
        for index, item in enumerate(self.items):
            kind = self._kind_text(item.kind)
            if item.shared:
                kind += f" ({self.translator.t('attachment_shared_mark')})"
            day, _, hour = item.added_at.partition(" ")
            values = (kind, item.revision, item.filename, attachments.size_text(item.size), f"{date_db_to_display(day)} {hour}".strip())
            for column, value in enumerate(values):
                cell = QTableWidgetItem(f"\u2066{value}\u2069" if column >= 2 else value)   # left to right, in Arabic too
                cell.setToolTip(value)
                self.table.setItem(index, column, cell)
        self._refresh_buttons()

    def selected(self) -> list[attachments.Attachment]:
        return [self.items[row] for row in sorted({index.row() for index in self.table.selectionModel().selectedRows()})]

    def _refresh_buttons(self) -> None:
        chosen = bool(self.selected())
        for button in (self.open_button, self.save_button, self.kind_button, self.delete_button):
            button.setEnabled(chosen)

    def _each(self, things: list[Any], work: Callable[[Any], Any], name: Callable[[Any], str]) -> None:
        """Do all that can be done, then say once what could not."""
        failures = []
        for thing in things:
            try:
                work(thing)
            except (OSError, sqlite3.Error, ValueError) as exc:
                logger.warning("Attachment refused", exc_info=True)
                failures.append(f"{name(thing)}: {error_text(self.translator, exc)}")
        if failures:
            QMessageBox.warning(self, self.windowTitle(), "\n\n".join(failures))

    def add_files(self, paths: list[str]) -> None:
        kind = self.kind_combo.currentData()
        self._each(paths, lambda path: self.store.add(self.repo, self.fiche_id, kind, path), lambda path: Path(path).name)
        self.refresh()

    def choose_files(self) -> None:
        patterns = " ".join(f"*{extension}" for extension in attachments.EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(self, self.translator.t("attachment_add"), "", f"Documents ({patterns})")
        if paths:
            self.add_files(paths)

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # type: ignore[override]
        event.acceptProposedAction()
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        QTimer.singleShot(0, lambda: self.add_files(paths))   # Explorer waits until this returns

    def open_selected(self) -> None:
        self._each(self.selected(), lambda item: open_document(self.store, item), lambda item: item.filename)

    def save_selected(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.translator.t("attachment_save"))
        if folder:
            self._each(
                self.selected(),
                lambda item: self.store.save(item, attachments.free_path(Path(folder) / attachments.safe_filename(item.filename))),
                lambda item: item.filename,
            )

    def change_kind(self, kind: str) -> None:
        self._each(self.selected(), lambda item: self.store.change_kind(self.repo, item.uid, kind), lambda item: item.filename)
        self.refresh()

    def delete_selected(self) -> None:
        chosen, t = self.selected(), self.translator.t
        message = t("attachment_confirm_delete", count=len(chosen))
        if any(item.kind in attachments.NUMBER_COLUMNS for item in chosen):
            message += "\n\n" + t("attachment_confirm_shared")
        if chosen and confirm(self, self.translator, message):
            self._each([[item.uid for item in chosen]], self.store.delete, lambda _uids: t("delete"))
            self.refresh()


class BackgroundTask(QObject):
    """Runs fn on a daemon thread and reports back through queued signals.

    A daemon thread (not a QThread) lets the app close at once while a slow
    network call is still pending.
    """

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(object, str)
    finished = Signal()

    def __init__(self, fn: Callable[[drive_update.ProgressCallback], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._thread = threading.Thread(target=self._run, name="oudex-flow-task", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def isRunning(self) -> bool:
        return self._thread.is_alive()

    def _report_progress(self, percent: int | None, message: str = "") -> None:
        self.progress.emit(percent, str(message or ""))

    def _run(self) -> None:
        try:
            try:
                result = self._fn(self._report_progress)
            except Exception as exc:
                logger.warning("Background task failed", exc_info=True)
                self.failed.emit(str(exc) or type(exc).__name__)
            else:
                self.succeeded.emit(result)
            self.finished.emit()
        except RuntimeError:
            pass  # the window was destroyed while the task was running


class DriveDatabaseUpdateDialog(QDialog):
    def __init__(
        self,
        repo: DossierFlowRepository,
        translator: Translator,
        parent: QWidget | None = None,
        *,
        initial_result: dict[str, Any] | None = None,
        startup_prompt: bool = False,
        project: projects.Project = projects.Project(projects.MAIN, ""),
        scope: dict[str, Any] | None = None,
        device_db_path: str = "",
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.project = project
        self.scope = scope or {}
        self.device_db_path = device_db_path or repo.db_path   # the program and its tracking belong to no project
        self.translator = translator
        self.remote_app_info: dict[str, Any] = {}
        self.remote_info: dict[str, Any] = {}
        self.remote_files_info: dict[str, Any] = {}
        self.changed = False   # something was applied, even if the window is then closed with Later
        self._thread: BackgroundTask | None = None
        self._startup_prompt = bool(startup_prompt)

        self.setModal(True)
        self.resize(820, 470)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        self.title_label = QLabel()
        self.title_label.setObjectName("SectionTitle")
        self.intro_label = QLabel()
        self.intro_label.setWordWrap(True)
        self.intro_label.setObjectName("MutedLabel")
        root.addWidget(self.title_label)
        root.addWidget(self.intro_label)

        top_actions = QHBoxLayout()
        top_actions.setSpacing(10)
        self.check_button = QPushButton()
        self.check_button.setProperty("accent", True)
        top_actions.addWidget(self.check_button)
        top_actions.addStretch(1)
        root.addLayout(top_actions)

        packages_card = QFrame()
        packages_card.setObjectName("PanelCard")
        packages_layout = QVBoxLayout(packages_card)
        packages_layout.setContentsMargins(14, 14, 14, 14)
        packages_layout.setSpacing(12)
        self.packages_title = QLabel()
        self.packages_title.setObjectName("SectionTitle")
        packages_layout.addWidget(self.packages_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        self.program_package_label = QLabel()
        self.program_package_label.setStyleSheet("font-weight:700;")
        self.program_package_sub_label = QLabel()
        self.program_package_sub_label.setObjectName("MutedLabel")
        self.package_label = QLabel()
        self.package_label.setStyleSheet("font-weight:700;")
        self.package_sub_label = QLabel()
        self.package_sub_label.setObjectName("MutedLabel")
        self.files_package_label = QLabel()
        self.files_package_label.setStyleSheet("font-weight:700;")
        self.files_package_sub_label = QLabel()
        self.files_package_sub_label.setObjectName("MutedLabel")
        self.files_local_value = QLabel("-")
        self.files_remote_value = QLabel("-")
        self.files_status_value = QLabel("-")
        self.local_title = QLabel()
        self.remote_title = QLabel()
        self.status_title = QLabel()
        self.action_title = QLabel()
        self.notes_title = QLabel()
        self.program_local_value = QLabel("-")
        self.program_remote_value = QLabel("-")
        self.program_status_value = QLabel("-")
        self.local_value = QLabel("-")
        self.remote_value = QLabel("-")
        self.status_value = QLabel("-")
        self.notes_value = QLabel("-")
        self.notes_value.setWordWrap(True)
        self.overall_status_value = QLabel("-")
        self.overall_status_value.setWordWrap(True)

        for header in (self.local_title, self.remote_title, self.status_title, self.action_title):
            palettes.paint(header, "font-weight:700; color:@muted@;")

        program_box = QVBoxLayout()
        program_box.setContentsMargins(0, 0, 0, 0)
        program_box.setSpacing(2)
        program_box.addWidget(self.program_package_label)
        program_box.addWidget(self.program_package_sub_label)
        program_host = QWidget()
        program_host.setLayout(program_box)

        package_box = QVBoxLayout()
        package_box.setContentsMargins(0, 0, 0, 0)
        package_box.setSpacing(2)
        package_box.addWidget(self.package_label)
        package_box.addWidget(self.package_sub_label)
        package_host = QWidget()
        package_host.setLayout(package_box)

        files_box = QVBoxLayout()
        files_box.setContentsMargins(0, 0, 0, 0)
        files_box.setSpacing(2)
        files_box.addWidget(self.files_package_label)
        files_box.addWidget(self.files_package_sub_label)
        files_host = QWidget()
        files_host.setLayout(files_box)

        self.program_button = QPushButton()
        self.program_button.setEnabled(False)
        self.apply_button = QPushButton()
        self.apply_button.setEnabled(False)
        self.files_button = QPushButton()
        self.files_button.setEnabled(False)
        for button in (self.program_button, self.apply_button, self.files_button):
            button.setMinimumWidth(190)
            button.setFixedHeight(34)

        grid.addWidget(self.local_title, 0, 1)
        grid.addWidget(self.remote_title, 0, 2)
        grid.addWidget(self.status_title, 0, 3)
        grid.addWidget(self.action_title, 0, 4)
        grid.addWidget(program_host, 1, 0)
        grid.addWidget(self.program_local_value, 1, 1)
        grid.addWidget(self.program_remote_value, 1, 2)
        grid.addWidget(self.program_status_value, 1, 3)
        grid.addWidget(self.program_button, 1, 4)
        grid.addWidget(package_host, 2, 0)
        grid.addWidget(self.local_value, 2, 1)
        grid.addWidget(self.remote_value, 2, 2)
        grid.addWidget(self.status_value, 2, 3)
        grid.addWidget(self.apply_button, 2, 4)
        grid.addWidget(files_host, 3, 0)
        grid.addWidget(self.files_local_value, 3, 1)
        grid.addWidget(self.files_remote_value, 3, 2)
        grid.addWidget(self.files_status_value, 3, 3)
        grid.addWidget(self.files_button, 3, 4)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 2)
        grid.setColumnStretch(4, 1)
        packages_layout.addLayout(grid)
        root.addWidget(packages_card)

        status_card = QFrame()
        status_card.setObjectName("PanelCard")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(14, 14, 14, 14)
        status_layout.setSpacing(10)
        self.status_card_title = QLabel()
        self.status_card_title.setObjectName("SectionTitle")
        status_layout.addWidget(self.status_card_title)

        status_grid = QGridLayout()
        status_grid.setHorizontalSpacing(14)
        status_grid.setVerticalSpacing(8)
        self.overall_status_title = QLabel()
        palettes.paint(self.overall_status_title, "font-weight:700; color:@muted@;")
        palettes.paint(self.notes_title, "font-weight:700; color:@muted@;")
        status_grid.addWidget(self.overall_status_title, 0, 0)
        status_grid.addWidget(self.overall_status_value, 0, 1)
        status_grid.addWidget(self.notes_title, 1, 0)
        status_grid.addWidget(self.notes_value, 1, 1)
        status_grid.setColumnStretch(1, 1)
        status_layout.addLayout(status_grid)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.hide()
        status_layout.addWidget(self.progress_bar)
        root.addWidget(status_card)

        actions = QHBoxLayout()
        actions.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        actions.addWidget(buttons)
        root.addLayout(actions)

        self.check_button.clicked.connect(self.check_updates)
        self.program_button.clicked.connect(self.apply_program_update)
        self.apply_button.clicked.connect(self.apply_update)
        self.files_button.clicked.connect(self.apply_files_update)
        buttons.rejected.connect(self.reject)

        self.apply_language()
        self._refresh_local_version()
        if initial_result:
            self.apply_update_result(initial_result, notify=False)
        else:
            self.overall_status_value.setText(self.t("drive_status_ready"))

    def t(self, key: str, **kwargs: object) -> str:
        return self.translator.t(key, **kwargs)

    def reject(self) -> None:
        # Escape or the title-bar button must not hide a download that would still be applied.
        if self._thread is None:
            super().reject()

    def apply_language(self) -> None:
        self.setWindowTitle(self.t("drive_update_title"))
        self.title_label.setText(self.t("drive_update_title"))
        self.intro_label.setText(self.t("drive_update_intro"))
        self.packages_title.setText(self.t("drive_packages_title"))
        self.program_package_label.setText(self.t("drive_program_package"))
        self.program_package_sub_label.setText(self.t("drive_program_package_sub"))
        self.package_label.setText(self.t("drive_update_package"))
        self.package_sub_label.setText(self.t("drive_update_package_sub"))
        self.files_package_label.setText(self.t("drive_files_package"))
        self.files_package_sub_label.setText(self.t("drive_files_package_sub"))
        self.files_button.setText(self.t("drive_apply_files_update"))
        self.local_title.setText(self.t("drive_local_version"))
        self.remote_title.setText(self.t("drive_remote_version"))
        self.status_title.setText(self.t("drive_status"))
        self.action_title.setText(self.t("drive_action"))
        self.status_card_title.setText(self.t("drive_status_title"))
        self.overall_status_title.setText(self.t("drive_status"))
        self.notes_title.setText(self.t("drive_update_notes"))
        self.check_button.setText(self.t("drive_check_updates"))
        self.program_button.setText(self.t("drive_apply_program_update"))
        self.apply_button.setText(self.t("drive_apply_database_update"))
        if self.close_button is not None:
            self.close_button.setText(self.t("drive_later") if self._startup_prompt else self.t("drive_close"))

    def _refresh_local_version(self) -> None:
        state = drive_update.load_update_state(self.repo.db_path)
        self.program_local_value.setText(APP_VERSION)
        self.local_value.setText(str(state.get("data_version_applied") or "-"))
        self.files_local_value.setText(str(state.get("attachments_version_applied") or "-"))

    def _set_progress(self, percent: int | None, message: str | None = None) -> None:
        if message:
            self.overall_status_value.setText(message)
        self.progress_bar.show()
        if percent is None:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat("")
            return
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
        value = max(0, min(100, int(percent)))
        self.progress_bar.setValue(value)
        self.progress_bar.setFormat(f"{value}%")

    def _set_busy(self, text: str, *, indeterminate: bool = False) -> None:
        self.check_button.setEnabled(False)
        self.program_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.files_button.setEnabled(False)
        if self.close_button is not None:
            self.close_button.setEnabled(False)
        self._set_progress(None if indeterminate else 0, text)

    def _clear_busy(self) -> None:
        self.check_button.setEnabled(True)
        self.program_button.setEnabled(bool(self.remote_app_info))
        self.apply_button.setEnabled(bool(self.remote_info))
        self.files_button.setEnabled(bool(self.remote_files_info))
        if self.close_button is not None:
            self.close_button.setEnabled(True)
        self.progress_bar.hide()

    def _run_task(
        self,
        text: str,
        fn: Callable[[drive_update.ProgressCallback], Any],
        on_success: Callable[[Any], None],
        *,
        indeterminate: bool = False,
        clear_on_success: bool = True,
    ) -> None:
        self._set_busy(text, indeterminate=indeterminate)
        thread = BackgroundTask(fn, self)
        self._thread = thread

        def _success(result: Any) -> None:
            self._thread = None
            if clear_on_success:
                self._clear_busy()
            on_success(result)

        def _failure(message: str) -> None:
            self._thread = None
            self._clear_busy()
            self.overall_status_value.setText(self.t("drive_failed"))
            self.notes_value.setText(message)
            QMessageBox.warning(self, self.t("drive_update_title"), message)

        thread.succeeded.connect(_success)
        thread.failed.connect(_failure)
        thread.progress.connect(lambda percent, message: self._set_progress(percent, message))
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def check_updates(self) -> None:
        self.remote_app_info = {}
        self.remote_info = {}
        self.remote_files_info = {}
        self.program_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.files_button.setEnabled(False)
        self.program_remote_value.setText("-")
        self.program_status_value.setText("-")
        self.remote_value.setText("-")
        self.files_remote_value.setText("-")
        self.overall_status_value.setText(self.t("drive_checking"))
        self.notes_value.setText("")
        self._run_task(
            self.t("drive_checking"),
            lambda _progress: drive_update.check_updates(self.repo.db_path, **self.scope),
            lambda result: self.apply_update_result(result, notify=True),
            indeterminate=True,
        )

    def apply_update_result(self, result: dict[str, Any], *, notify: bool = True) -> bool:
        self._refresh_local_version()
        status = str(result.get("status") or "")
        app_available = bool(result.get("app_update"))
        data_available = bool(result.get("data_update"))
        app_configured = bool(result.get("app_configured"))
        data_configured = bool(result.get("data_configured"))
        self.remote_app_info = dict(result.get("app_info") or {}) if app_available else {}
        self.remote_info = dict(result.get("data_info") or {}) if data_available else {}
        self.program_remote_value.setText(str(result.get("remote_app_version") or "-"))
        self.remote_value.setText(str(result.get("remote_data_version") or self.remote_info.get("version") or "-"))
        self.notes_value.setText("-")   # what changed is for developers: it is in CHANGELOG.md
        self.program_button.setEnabled(app_available)
        self.apply_button.setEnabled(data_available)
        files_available = bool(result.get("files_update"))
        self.remote_files_info = dict(result.get("files_info") or {}) if files_available else {}
        self.files_remote_value.setText(str(result.get("remote_files_version") or "-"))
        self.files_button.setEnabled(files_available)
        if files_available:
            self.files_status_value.setText(self.t("drive_files_available"))
        else:
            self.files_status_value.setText(self.t("drive_files_up_to_date" if result.get("files_configured") else "drive_not_configured_short"))

        if app_available:
            self.program_status_value.setText(self.t("drive_program_available"))
        elif app_configured:
            self.program_status_value.setText(self.t("drive_program_up_to_date"))
        else:
            self.program_status_value.setText(self.t("drive_not_configured_short"))

        if data_available:
            self.status_value.setText(self.t("drive_database_available"))
        elif data_configured:
            self.status_value.setText(self.t("drive_database_up_to_date"))
        else:
            self.status_value.setText(self.t("drive_not_configured_short"))

        if status == "available":
            self.overall_status_value.setText(self.t("drive_available"))
            return True
        if status == "up_to_date":
            self.overall_status_value.setText(self.t("drive_up_to_date"))
            if notify:
                QMessageBox.information(self, self.t("drive_update_title"), self.t("drive_up_to_date"))
            return False
        if status == "not_configured":
            self.overall_status_value.setText(self.t("drive_not_configured_short"))
            self.notes_value.setText(self.t("drive_not_configured"))
            return False

        self.overall_status_value.setText(status or "-")
        return False

    def apply_program_update(self) -> None:
        if not self.remote_app_info:
            QMessageBox.information(self, self.t("drive_update_title"), self.t("drive_not_configured"))
            return
        answer = QMessageBox.question(
            self,
            self.t("drive_update_title"),
            self.t("drive_confirm_program_apply"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._run_task(
            self.t("drive_program_downloading"),
            lambda progress: drive_update.download_program_update(self.remote_app_info, progress=progress),
            self._on_program_downloaded,
            clear_on_success=False,
        )

    def _on_program_downloaded(self, setup_path: str) -> None:
        try:
            drive_update.mark_app_version_installed(self.device_db_path, self.remote_app_info)
            try:
                telemetry.queue_update_event(
                    self.device_db_path,
                    "program_update_started",
                    remote_app_version=str(self.remote_app_info.get("version") or ""),
                    remote_app_filename=str(self.remote_app_info.get("filename") or ""),
                    setup_path=str(setup_path or ""),
                )
            except Exception:
                pass
            subprocess.Popen([setup_path], close_fds=True)
        except Exception as exc:
            self._clear_busy()
            self.program_status_value.setText(self.t("drive_failed"))
            self.notes_value.setText(str(exc))
            QMessageBox.warning(self, self.t("drive_update_title"), self.t("drive_program_start_failed", error=exc))
            return
        self._set_progress(100, self.t("drive_program_started"))
        QMessageBox.information(self, self.t("drive_update_title"), self.t("drive_program_started"))
        parent = self.parentWidget()
        self.accept()
        if parent is not None:
            parent.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def apply_update(self) -> None:
        if not self.remote_info:
            QMessageBox.information(self, self.t("drive_update_title"), self.t("drive_not_configured"))
            return
        answer = QMessageBox.question(
            self,
            self.t("drive_update_title"),
            for_project(self.translator, self.project, self.t("drive_confirm_apply")),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._run_task(
            self.t("drive_downloading"),
            lambda progress: drive_update.download_database_update(self.remote_info, progress=progress),
            self._on_database_downloaded,
            clear_on_success=False,
        )

    def _on_database_downloaded(self, downloaded_db_path: str) -> None:
        try:
            self._set_progress(95, self.t("drive_importing"))
            backup_path = drive_update.apply_downloaded_database(self.repo, downloaded_db_path, self.remote_info)
            try:
                telemetry.queue_update_event(
                    self.device_db_path,
                    "database_update_applied",
                    remote_data_version=str(self.remote_info.get("version") or ""),
                    remote_data_filename=str(self.remote_info.get("filename") or ""),
                    backup_path=str(backup_path or ""),
                )
            except Exception:
                pass
        except Exception as exc:
            self._clear_busy()
            self.overall_status_value.setText(self.t("drive_failed"))
            logger.exception("Database update failed")
            message = error_text(self.translator, exc)
            self.notes_value.setText(message)
            QMessageBox.warning(self, self.t("drive_update_title"), message)
            return
        self._set_progress(100, self.t("drive_done"))
        self._refresh_local_version()
        self.notes_value.setText(self.t("drive_backup_created", path=backup_path))
        QMessageBox.information(self, self.t("drive_update_title"), self.t("drive_done"))
        self.remote_info = {}
        self._applied(self.status_value, "drive_database_up_to_date")

    def _applied(self, status: QLabel, text: str) -> None:
        """Close, unless something else can still be updated here."""
        self.changed = True
        status.setText(self.t(text))
        self._refresh_local_version()
        self._clear_busy()
        if not self.remote_info and not self.remote_files_info:
            self.accept()

    def apply_files_update(self) -> None:
        info = self.remote_files_info
        message = self.t("drive_files_confirm")
        try:
            message += "\n\n" + self.t("drive_files_size", size=attachments.size_text(int(info["size"])))
        except (KeyError, TypeError, ValueError):
            pass   # the manifest does not have to give it
        if not info or not confirm(self, self.translator, for_project(self.translator, self.project, message)):
            return
        db_path = self.repo.db_path
        self._run_task(
            self.t("drive_files_downloading"),
            lambda progress: drive_update.update_attachments(db_path, info, progress=progress),
            self._on_files_applied,
        )

    def _on_files_applied(self, count: int) -> None:
        message = self.t("attachments_imported", count=count)
        self.notes_value.setText(message)
        QMessageBox.information(self, self.t("drive_update_title"), message)
        self.remote_files_info = {}
        self._applied(self.files_status_value, "drive_files_up_to_date")


class ProjectDialog(QDialog):
    """Choose a project and give its word, asked once for each project on a computer."""

    def __init__(
        self,
        known: projects.ProjectList,
        translator: Translator,
        choices: list[projects.Project],
        parent: QWidget | None = None,
        *,
        first: bool = False,
    ) -> None:
        super().__init__(parent)
        self.known, self.choices, self.t = known, choices, translator.t
        self.setWindowTitle(self.t("project_choose_title"))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator.language == "ar" else Qt.LayoutDirection.LeftToRight)
        self.setMinimumWidth(380)
        self.list = QComboBox()
        self.list.addItems([item.name for item in choices])
        self.word = QLineEdit()
        self.word.setPlaceholderText(self.t("project_word"))
        self.message = QLabel()
        self.message.setWordWrap(True)
        buttons = QDialogButtonBox()
        accept = buttons.addButton(self.t("project_open"), QDialogButtonBox.ButtonRole.AcceptRole)
        if first:
            buttons.addButton(self.t("project_quit"), QDialogButtonBox.ButtonRole.RejectRole)
        else:
            buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        accept.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        question = QLabel(self.t("project_choose"))
        question.setWordWrap(True)
        for widget in (question, self.list, self.word, self.message, buttons):
            layout.addWidget(widget)
        self.list.currentIndexChanged.connect(self._show_choice)
        self._show_choice()

    def project(self) -> projects.Project:
        return self.choices[self.list.currentIndex()]

    def _show_choice(self) -> None:
        self.message.clear()
        self.word.clear()
        self.word.setVisible(self.known.is_locked(self.project()))
        self.word.setFocus()

    def accept(self) -> None:
        project = self.project()
        if self.known.is_locked(project) and not self.known.open_with(self.known.published_name(project), self.word.text()):
            self.message.setText(self.t("project_word_wrong"))
            self.word.selectAll()
            self.word.setFocus()
            return
        super().accept()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings(APP_ORG, APP_TITLE)
        self.translator = Translator(str(self.settings.value("language", "ar")))
        self.projects = projects.ProjectList(get_db_path())
        self.project = self.projects.current()
        self._asking_project = False
        self.repo = self._open_project_database()
        self.status_icons = {key: make_status_icon(color) for key, color in STATUS_ICONS.items()}
        self._icons: dict[QObject, tuple[str, bool]] = {}
        self.tables: dict[str, DataTable] = {}
        self.stat_cards: dict[str, StatCard] = {}
        self.ref_lookup: dict[str, int] = {}
        self.search_suggestions: list[str] = []
        self._startup_update_thread: BackgroundTask | None = None
        self._telemetry_timer: QTimer | None = None

        self.app_icon = QIcon(resource_path(ICON_FILENAME))
        self.setWindowIcon(self.app_icon)
        self.setStyleSheet(app_stylesheet())
        self.resize(1600, 960)
        self.setup_ui()
        self.apply_language()
        QTimer.singleShot(0, self.ask_first_project)
        QTimer.singleShot(300, self.run_daily_backup)
        QTimer.singleShot(900, self.check_drive_updates_on_startup)
        QTimer.singleShot(1800, self.start_device_telemetry)

    def _configure_action_button(self, button: QToolButton, icon_name: str = "", *, accent: bool = False, expand: bool = False) -> None:
        button.setProperty("accent", accent)
        button.setFixedHeight(34)
        button.setSizePolicy(QSizePolicy.Policy.Expanding if expand else QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if icon_name:
            self._set_icon(button, icon_name, accent)
            button.setIconSize(QSize(16, 16))
        style = Qt.ToolButtonStyle.ToolButtonTextBesideIcon if icon_name else Qt.ToolButtonStyle.ToolButtonTextOnly
        button.setToolButtonStyle(style)
        button.setCursor(Qt.CursorShape.PointingHandCursor)

    def _set_icon(self, target: QAction | QToolButton | QMenu, name: str, accent: bool = False) -> None:
        """An icon of the interface. It is drawn again when the colours change."""
        self._icons[target] = (name, accent)
        colours = palettes.current()
        target.setIcon(icon(name, colours.on_accent if accent else colours.menu, colours.icon_off))

    def _build_language_menu(self) -> None:
        self.language_menu = QMenu(self)
        for code, name in LANGUAGES.items():   # each in its own language, for whoever cannot read the present one
            action = self.language_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(code == self.translator.language)
            action.triggered.connect(lambda _checked=False, lang=code: self.set_language(lang))
        self.language_button.setMenu(self.language_menu)

    def _sync_table_title(self) -> None:
        current_index = self.tabs_widget.currentIndex()
        if current_index < 0:
            return
        tab_id = TAB_ORDER[current_index]
        self.table_title_label.setText(self.t(TAB_TITLE_KEYS[tab_id]))
        self.sort_hint_label.setText(self.t("all_articles_hint") if tab_id == "all_articles" else self.t("sort_note"))
        for stat_key, card in self.stat_cards.items():
            card.set_active(STAT_TAB_TARGETS.get(stat_key) == tab_id)
        self._refresh_row_buttons()
        self._update_search_result_label()

    def _rebuild_search_catalog(self, snapshot) -> None:
        seen: set[str] = set()
        suggestions: list[str] = []
        for rows in snapshot.tabs.values():
            for row in rows:
                raw_terms: list[str] = []
                if isinstance(row.context, dict):
                    raw_terms.extend(str(term) for term in row.context.get("suggestions", []))
                if not raw_terms:
                    raw_terms.extend(str(value) for value in row.values[:3])
                for term in raw_terms:
                    text = str(term).strip()
                    if not text or len(text) < 3:
                        continue
                    if text.count("/") == 2 or (len(text) == 10 and text[4:5] == "-" and text[7:8] == "-"):
                        continue
                    normalized = _normalize_search_text(text)
                    if not normalized or normalized in seen:
                        continue
                    seen.add(normalized)
                    suggestions.append(text)
        self.search_suggestions = sorted(suggestions, key=lambda item: _normalize_search_text(item))

    def _refresh_search_suggestions(self, query: str) -> None:
        normalized_query = _normalize_search_text(query)
        if not normalized_query:
            self.search_model.setStringList([])
            self.search_completer.popup().hide()
            return
        matches = [item for item in self.search_suggestions if normalized_query in _normalize_search_text(item)]
        self.search_model.setStringList(matches[:80])
        if matches and self.search_edit.hasFocus():
            self.search_completer.complete()
        else:
            self.search_completer.popup().hide()

    def _update_search_result_label(self) -> None:
        if not hasattr(self, "search_edit"):
            return
        query = self.search_edit.text().strip()
        if not query:
            self.search_result_label.clear()
            return
        current_index = self.tabs_widget.currentIndex()
        if current_index < 0:
            self.search_result_label.clear()
            return
        table = self.tables[TAB_ORDER[current_index]]
        count = sum(0 if table.isRowHidden(row_index) else 1 for row_index in range(table.rowCount()))
        self.search_result_label.setText(self.t("search_results", count=count))

    def _apply_search_filter(self) -> None:
        query = self.search_edit.text().strip() if hasattr(self, "search_edit") else ""
        for table in self.tables.values():
            table.apply_filter(query)
        self._refresh_search_suggestions(query)
        self._update_search_result_label()

    def setup_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.late_label = QLabel()
        palettes.paint(self.late_label, "color:@danger@; font-weight:700;")
        self.status_bar.addPermanentWidget(self.late_label)
        self.version_label = QLabel(f"v{APP_VERSION}")
        self.version_label.setObjectName("MutedLabel")
        self.status_bar.addPermanentWidget(self.version_label)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 8, 12, 12)
        root.setSpacing(6)

        header_block = QWidget()
        header_layout = QHBoxLayout(header_block)
        header_layout.setContentsMargins(2, 0, 2, 0)
        header_layout.setSpacing(8)
        self.header_icon_label = QLabel()
        self.header_icon_label.setPixmap(QIcon(resource_path("assets/mark.png")).pixmap(QSize(48, 48), self.devicePixelRatioF()))
        self.header_icon_label.setFixedSize(48, 48)
        self.header_icon_label.setScaledContents(True)
        title_block = QVBoxLayout()
        title_block.setContentsMargins(0, 0, 0, 0)
        title_block.setSpacing(0)
        self.title_label = QLabel()
        self.title_label.setObjectName("AppTitle")
        self.subtitle_label = QLabel()
        self.subtitle_label.setObjectName("SubTitle")
        # The project belongs to the title: a quiet name beside it, not one more button.
        self.project_button = QToolButton()
        self.project_button.setObjectName("ProjectName")
        self.project_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        palettes.paint(
            self.project_button,
            "QToolButton#ProjectName { background: transparent; border: none; border-radius: 6px; padding: 0 8px;"
            " font-size: 12pt; font-weight: 600; color: @link@; }"
            "QToolButton#ProjectName:hover, QToolButton#ProjectName:pressed { background: @button@; }"
            "QToolButton#ProjectName::menu-indicator { image: none; width: 0; }",
        )
        self.project_menu = QMenu(self)
        self.project_button.setMenu(self.project_menu)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_row.addWidget(self.title_label)
        title_row.addWidget(self.project_button)
        title_row.addStretch(1)
        title_block.addLayout(title_row)
        title_block.addWidget(self.subtitle_label)
        header_layout.addWidget(self.header_icon_label, 0, Qt.AlignmentFlag.AlignTop)
        header_layout.addLayout(title_block, 1)
        header_layout.addStretch(1)

        self.developer_widget = QWidget()
        developer_layout = QVBoxLayout(self.developer_widget)
        developer_layout.setContentsMargins(0, 2, 0, 0)
        developer_layout.setSpacing(1)
        contact = drive_update.contact_details()
        self.developer_title = ExternalLinkLabel(url=contact["page"])
        self.developer_title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        palettes.paint(self.developer_title, "font-size:8.4pt; font-weight:600; color:@tab_text@;")
        self.developer_mail = ExternalLinkLabel(contact["email"], f"mailto:{contact['email']}")
        self.developer_mail.setVisible(bool(contact["email"]))
        self._contact_page = contact["page"]
        self.developer_mail.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        palettes.paint(self.developer_mail, "font-size:8pt; color:@soft@;")
        self.developer_mail.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        developer_layout.addWidget(self.developer_title)
        developer_layout.addWidget(self.developer_mail)
        header_layout.addWidget(self.developer_widget, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        root.addWidget(header_block)

        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("ToolbarFrame")
        toolbar_layout = QHBoxLayout(toolbar_frame)
        toolbar_layout.setContentsMargins(10, 8, 10, 8)
        toolbar_layout.setSpacing(7)
        self.save_button = ActionButton()
        self.export_button = ActionButton()
        self.export_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.export_menu = QMenu(self)
        self.excel_action = self.export_menu.addAction("", self.export_excel)
        self.word_action = self.export_menu.addAction("", self.export_word)
        self._set_icon(self.excel_action, "excel")
        self._set_icon(self.word_action, "word")
        self.export_button.setMenu(self.export_menu)
        self.drive_button = ActionButton()
        self.folder_button = ActionButton()
        self.guide_button = ActionButton()
        self.language_button = ActionButton()
        self.language_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for button, icon_name, handler in (
            (self.save_button, "save", self.save_current_work),
            (self.export_button, "word", None),
            (self.drive_button, "update", self.open_drive_update_dialog),
            (self.folder_button, "folder", self.open_data_folder),
            (self.guide_button, "guide", self.open_user_guide),
            (self.language_button, "language", None),
        ):
            self._configure_action_button(button, icon_name, accent=button is self.save_button)
            if handler is not None:
                button.clicked.connect(handler)
            toolbar_layout.addWidget(button)
        # What the selected file has, in the room that is left: it never widens the window.
        self.documents_label = QLabel()
        self.documents_label.setTextFormat(Qt.TextFormat.RichText)
        self.documents_label.setWordWrap(True)
        self.documents_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.documents_label.setMaximumHeight(38)
        self.documents_label.setIndent(10)
        self.documents_label.linkActivated.connect(self.open_documents_of_kind)
        toolbar_layout.addWidget(self.documents_label, 1)
        root.addWidget(toolbar_frame)

        stats_host = QWidget()
        stats_layout = QGridLayout(stats_host)
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setHorizontalSpacing(6)
        stats_layout.setVerticalSpacing(0)
        for index, (stat_key, _, color) in enumerate(STATS_ORDER):
            card = StatCard(color)
            card.clicked.connect(lambda key=stat_key: self.open_stat_tab(key))
            self.stat_cards[stat_key] = card
            stats_layout.addWidget(card, 0, index)
            stats_layout.setColumnStretch(index, 1)
        root.addWidget(stats_host)

        splitter = self.splitter = QSplitter()
        splitter.setOrientation(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        root.addWidget(splitter, 1)

        left_card = QFrame()
        left_card.setObjectName("PanelCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(8)
        self.panel_title_label = QLabel()
        self.panel_title_label.setObjectName("SectionTitle")
        self.panel_subtitle_label = QLabel()
        self.panel_subtitle_label.setObjectName("MutedLabel")
        self.panel_subtitle_label.setWordWrap(True)
        left_layout.addWidget(self.panel_title_label)
        left_layout.addWidget(self.panel_subtitle_label)
        self.mode_new_button = QToolButton()
        self.mode_new_button.setCheckable(True)
        self.mode_new_button.setAutoExclusive(True)
        self.mode_ref_button = QToolButton()
        self.mode_ref_button.setCheckable(True)
        self.mode_ref_button.setAutoExclusive(True)
        self.mode_new_button.clicked.connect(lambda: self.switch_mode("fiche"))
        self.mode_ref_button.clicked.connect(lambda: self.switch_mode("ref"))
        self._configure_action_button(self.mode_new_button, expand=True)
        self._configure_action_button(self.mode_ref_button, expand=True)
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(6)
        toggle_row.addWidget(self.mode_new_button)
        toggle_row.addWidget(self.mode_ref_button)
        left_layout.addLayout(toggle_row)

        self.form_stack = QTabWidget()
        self.form_stack.tabBar().hide()
        left_layout.addWidget(self.form_stack, 1)
        splitter.addWidget(left_card)

        self._build_new_fiche_form()
        self._build_ref_form()

        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(12, 12, 12, 12)
        right_layout.setSpacing(8)
        self.table_title_label = QLabel()
        self.table_title_label.setObjectName("SectionTitle")
        self.sort_hint_label = QLabel()
        self.sort_hint_label.setObjectName("MutedLabel")
        # A long hint is cut rather than making the window wider than a small screen.
        self.sort_hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(self.table_title_label)
        titles.addWidget(self.sort_hint_label)
        title_row.addLayout(titles, 1)
        self.row_buttons: dict[str, QToolButton] = {}
        for name in ("create", "process", "order", "logistics", "attachments", "edit", "delete"):
            button = ActionButton()
            self._configure_action_button(button, name)
            button.setProperty("danger", name == "delete")
            button.clicked.connect(lambda _checked=False, key=name: self._run_row_action(key))
            self.row_buttons[name] = button
            title_row.addWidget(button)
        right_layout.addLayout(title_row)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _text: self._apply_search_filter())
        self.search_result_label = QLabel()
        self.search_result_label.setObjectName("MutedLabel")
        self.search_result_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.search_model = QStringListModel(self)
        self.search_completer = QCompleter(self.search_model, self)
        self.search_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.search_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.search_completer.activated.connect(self.search_edit.setText)
        self.search_edit.setCompleter(self.search_completer)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(self.search_result_label)
        right_layout.addLayout(search_row)
        self.tabs_widget = QTabWidget()
        self.primary_tab_bar = ScrollableTabBar()
        self.tabs_widget.setTabBar(self.primary_tab_bar)
        self.tabs_widget.setDocumentMode(True)
        self.tabs_widget.tabBar().setExpanding(False)
        self.tabs_widget.tabBar().setUsesScrollButtons(True)
        self.tabs_widget.tabBar().setDrawBase(False)
        self.tabs_widget.tabBar().setIconSize(QPixmap(12, 12).size())
        self.tabs_widget.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs_widget.currentChanged.connect(self._sync_table_title)
        right_layout.addWidget(self.tabs_widget, 1)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 1300])

        for tab_id in TAB_ORDER:
            table = DataTable()
            table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, key=tab_id: self.show_context_menu(key, pos))
            table.note_clicked.connect(self.show_note)
            table.row_double_clicked.connect(lambda _item_id, key=tab_id: self.handle_row_double_click(key))
            table.itemSelectionChanged.connect(self._refresh_row_buttons)
            self.tables[tab_id] = table
            self.tabs_widget.addTab(table, "")

        self._create_menu()
        self._build_language_menu()
        self._create_shortcuts()
        self.switch_mode("fiche")

    def _create_shortcuts(self) -> None:
        for sequence, handler in [
            (QKeySequence.StandardKey.Find, self.focus_search),
            (QKeySequence.StandardKey.Save, self.save_current_work),
            (QKeySequence("F5"), self.reload_view),
            (QKeySequence("Ctrl+E"), self.export_excel),
        ]:
            QShortcut(sequence, self, activated=handler)
        for tab_id, table in self.tables.items():
            for sequence, handler in [
                ("Del", lambda key=tab_id: self.delete_selected(key)),
                ("Return", lambda key=tab_id: self.handle_row_double_click(key)),
            ]:
                shortcut = QShortcut(QKeySequence(sequence), table, activated=handler)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def reload_view(self) -> None:
        self.refresh_all()
        self.status_bar.showMessage(self.t("refreshed"), 3000)

    def _build_new_fiche_form(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.new_form_labels = {
            "available_ref": QLabel(),
            "fn_code": QLabel(),
            "designation": QLabel(),
            "revision": QLabel(),
            "sent_date": QLabel(),
            "bordereau": QLabel(),
        }
        self.available_ref_combo = QComboBox()
        # Not the width of the longest article: Qt measures it again when the colours change.
        self.available_ref_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.available_ref_combo.setMinimumContentsLength(8)
        self.available_ref_combo.currentIndexChanged.connect(self.on_ref_selection_changed)
        self.fn_combo = QComboBox()
        self.fn_combo.setEditable(True)
        self.designation_edit = QLineEdit()
        self.revision_combo = QComboBox()
        self.revision_combo.addItems([f"{value:02d}" for value in range(1, 21)])
        self.sent_date_edit = DateField()
        self.sent_date_edit.setDate(QDate.currentDate())
        self.bordereau_edit = QLineEdit()
        self.create_fiche_button = QPushButton()

        form.addRow(self.new_form_labels["available_ref"], self.available_ref_combo)
        form.addRow(self.new_form_labels["fn_code"], self.fn_combo)
        form.addRow(self.new_form_labels["designation"], self.designation_edit)
        form.addRow(self.new_form_labels["revision"], self.revision_combo)
        form.addRow(self.new_form_labels["sent_date"], self.sent_date_edit)
        form.addRow(self.new_form_labels["bordereau"], self.bordereau_edit)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(self.create_fiche_button)
        self.create_fiche_button.clicked.connect(self.create_fiche_from_panel)
        self.new_fiche_form = form
        self.form_stack.addTab(page, "fiche")

    def _build_ref_form(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.import_hint_label = QLabel()
        self.import_hint_label.setWordWrap(True)
        self.import_hint_label.setObjectName("MutedLabel")
        self.import_button = QPushButton()
        self.import_button.clicked.connect(self.import_excel)
        layout.addWidget(self.import_hint_label)
        layout.addWidget(self.import_button)

        form = QFormLayout()
        self.ref_form_labels = {
            "ref_code": QLabel(),
            "designation": QLabel(),
        }
        self.ref_code_edit = QLineEdit()
        self.ref_designation_edit = QLineEdit()
        self.add_ref_button = QPushButton()
        form.addRow(self.ref_form_labels["ref_code"], self.ref_code_edit)
        form.addRow(self.ref_form_labels["designation"], self.ref_designation_edit)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(self.add_ref_button)
        self.add_ref_button.clicked.connect(self.add_ref_from_panel)
        self.ref_form = form
        self.form_stack.addTab(page, "ref")

    def _create_menu(self) -> None:
        menubar = self.menuBar()
        self.system_menu = menubar.addMenu("")

        self.backup_action = QAction(self)
        self.backup_action.triggered.connect(self.backup_database)
        self.restore_action = QAction(self)
        self.restore_action.triggered.connect(self.restore_database)
        self.drive_update_action = QAction(self)
        self.drive_update_action.triggered.connect(self.open_drive_update_dialog)
        self.reset_action = QAction(self)
        self.reset_action.triggered.connect(self.reset_data)
        self.attachments_export_action = QAction(self)
        self.attachments_export_action.triggered.connect(self.export_attachments)
        self.attachments_import_action = QAction(self)
        self.attachments_import_action.triggered.connect(self.import_attachments)
        self.open_folder_action = QAction(self)
        self.open_folder_action.triggered.connect(self.open_data_folder)
        self.exit_action = QAction(self)
        self.exit_action.triggered.connect(self.close)

        for action in [self.backup_action, self.restore_action, self.drive_update_action, self.reset_action, self.open_folder_action]:
            self.system_menu.addAction(action)
        self.system_menu.addSeparator()
        self.system_menu.addAction(self.attachments_export_action)
        self.system_menu.addAction(self.attachments_import_action)
        self.system_menu.addSeparator()
        self._create_display_menu()
        self._create_palette_menu()
        self.telemetry_action = self.system_menu.addAction("", self.toggle_telemetry)
        self._set_icon(self.telemetry_action, "telemetry")
        self.answer_days_action = self.system_menu.addAction("", self.choose_answer_days)
        self._set_icon(self.answer_days_action, "order")
        self.system_menu.addSeparator()
        self.system_menu.addAction(self.exit_action)
        for action, name in (
            (self.backup_action, "backup"),
            (self.restore_action, "restore"),
            (self.drive_update_action, "update"),
            (self.reset_action, "delete"),
            (self.attachments_export_action, "attachments"),
            (self.attachments_import_action, "import"),
            (self.open_folder_action, "folder"),
            (self.exit_action, "exit"),
        ):
            self._set_icon(action, name)

        self.help_menu = menubar.addMenu("")
        self.guide_action = self.help_menu.addAction("", self.open_user_guide)
        self._set_icon(self.guide_action, "guide")
        self.guide_action.setShortcut(QKeySequence("F1"))
        self.log_action = self.help_menu.addAction("", self.open_log)
        self._set_icon(self.log_action, "info")
        self.about_action = self.help_menu.addAction(self.app_icon, "", self.show_about)

    def _create_display_menu(self) -> None:
        self.display_menu = self.system_menu.addMenu("")
        self._set_icon(self.display_menu, "display")
        self.display_actions: dict[int, QAction] = {}
        group = QActionGroup(self)
        current = display.chosen_size(self.settings)
        for size in (display.AUTOMATIC, *display.SIZES):
            action = self.display_menu.addAction("" if size == display.AUTOMATIC else f"{size} %")
            action.setCheckable(True)
            action.setChecked(size == current)
            action.triggered.connect(lambda _checked=False, chosen=size: self.set_display_size(chosen))
            group.addAction(action)
            self.display_actions[size] = action

    def _create_palette_menu(self) -> None:
        self.palette_menu = self.system_menu.addMenu("")
        self._set_icon(self.palette_menu, "palette")
        self.palette_actions: dict[str, QAction] = {}
        group = QActionGroup(self)
        for name, colours in palettes.PALETTES.items():
            action = self.palette_menu.addAction(palette_picture(colours), "")
            action.setCheckable(True)
            action.setChecked(name == palettes.MANAGER.name)
            action.triggered.connect(lambda _checked=False, chosen=name: self.choose_palette(chosen))
            group.addAction(action)
            self.palette_actions[name] = action

    def choose_palette(self, name: str) -> None:
        """At once, and for the next times. What is being typed stays."""
        sizes = self.splitter.sizes()
        palettes.MANAGER.choose(name)
        self.palette_actions[name].setChecked(True)
        self.setStyleSheet(app_stylesheet())
        for target, (icon_name, accent) in list(self._icons.items()):
            self._set_icon(target, icon_name, accent)
        self._refresh_projects()
        for table in self.tables.values():
            table.paint_again()
        self._refresh_documents()
        self.splitter.setSizes(sizes)
        self.tabs_widget.tabBar()._schedule_navigation_button_refresh()

    def _open_project_database(self) -> DossierFlowRepository:
        """The database of the last project; the main one when it cannot be opened."""
        try:
            return DossierFlowRepository(self.projects.path(self.project.key))
        except Exception:
            if self.project.key == projects.MAIN:
                raise
            logger.exception("Project %s cannot be opened", self.project.key)
            self.project = self.projects.items()[0]
            return DossierFlowRepository(self.projects.path(self.project.key))

    def _project_label(self, project: projects.Project) -> str:
        return project.name or self.t("project_main")

    def _refresh_projects(self) -> None:
        self.setWindowTitle(self.t("app_title") + (f" - {self.project.name}" if self.project.name else ""))
        self.project_button.setText(f"{self.t('project', name=self._project_label(self.project))}  ▾".replace("&", "&&"))
        self.project_button.setToolTip(self.t("project_tooltip"))
        self.project_menu.clear()
        for item in self.projects.items():
            action = self.project_menu.addAction(self._project_label(item).replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(item.key == self.project.key)
            action.triggered.connect(lambda _checked=False, chosen=item: self.open_project(chosen))
        for name in self._absent_projects():
            action = self.project_menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, chosen=projects.Project("", name): self.open_project(chosen))
        self.project_menu.addSeparator()
        self.project_menu.addAction(icon("create"), self.t("project_new"), self.create_project)
        self.project_menu.addAction(icon("edit"), self.t("project_rename"), self.rename_project)

    def _ask_project_name(self, title: str, question: str, name: str = "") -> str:
        text, accepted = QInputDialog.getText(self, title, question, text=name)
        return text if accepted else ""

    def _absent_projects(self) -> list[str]:
        """The projects of the organisation that this computer does not have yet."""
        present = {self.projects.published_name(item) for item in self.projects.items()}
        return [name for name in self.projects.published if name not in present]

    def _has_word(self, name: str) -> bool:
        """Is this published project open here? Otherwise ask its word, once for all."""
        if not projects.is_locked(self.projects.published, self.projects.opened, name, main=False):
            return True
        return bool(ProjectDialog(self.projects, self.translator, [projects.Project("", name)], self).exec())

    def open_project(self, project: projects.Project) -> None:
        """Open a project of the menu. Without a key, this computer does not have it yet."""
        name = self.projects.published_name(project)
        if project.key != self.project.key and name and not self._has_word(name):
            self._refresh_projects()   # the click has moved the mark of the menu
            return
        try:
            key = project.key or self.projects.create(project.name)
        except (OSError, ValueError) as exc:
            self._project_error(exc)
            return
        self.switch_project(key)

    def ask_first_project(self) -> bool:
        """While the present project is closed by a word, ask which one to open; without an answer, quit."""
        if self._asking_project or not self.projects.is_locked(self.project):
            return self._asking_project
        if QApplication.activeModalWidget() is not None:   # a sheet being typed belongs to the open database
            QTimer.singleShot(1000, self.ask_first_project)
            return True
        self._asking_project, leaving = True, False
        try:
            main = self.projects.items()[0]
            unused = not main.name and self.project.key == main.key and self.repo.is_empty()
            if unused:   # a new computer: its main project becomes the chosen one
                choices = [projects.Project("", name) for name in self.projects.published]
            else:
                if not main.name:
                    self.projects.rename(main.key, self.projects.published_name(main))
                choices = [*self.projects.items(), *(projects.Project("", name) for name in self._absent_projects())]
            dialog = ProjectDialog(self.projects, self.translator, choices, self, first=True)
            if not dialog.exec():
                leaving = True   # and no second question before the window is closed
                QTimer.singleShot(0, self.close)
                return True
            chosen = dialog.project()
            if unused:
                self.projects.rename(main.key, chosen.name)
                chosen = self.projects.items()[0]
            key = chosen.key or self.projects.create(chosen.name)
            if key == self.project.key:
                self.project = self.projects.current()
                self._refresh_projects()
                self.check_drive_updates_on_startup()
            else:
                self.switch_project(key)
        except (OSError, ValueError) as exc:
            self._project_error(exc)
        finally:
            self._asking_project = leaving
        return True

    def _project_error(self, exc: Exception) -> None:
        logger.warning("Project not changed", exc_info=True)
        QMessageBox.warning(self, self.t("error"), error_text(self.translator, exc))

    def create_project(self) -> None:
        main = self.projects.items()[0]
        try:
            if not main.name:   # with two projects, the first one needs a name too
                name = self._ask_project_name(self.t("project_new"), self.t("project_name_main"))
                if not name:
                    return
                self.projects.rename(main.key, name)
                self.project = self.projects.current()
                self._refresh_projects()
            name = self._ask_project_name(self.t("project_new"), self.t("project_name"))
            published = projects.published_name(self.projects.published, name, main=False)
            if not name or (published and not self._has_word(published)):
                return
            key = self.projects.create(name)
        except (OSError, ValueError) as exc:
            self._project_error(exc)
            return
        self.switch_project(key)

    def rename_project(self) -> None:
        name = self._ask_project_name(self.t("project_rename"), self.t("project_name"), self.project.name)
        published = projects.published_name(self.projects.published, name, main=False)
        if not name or (published and not self._has_word(published)):
            return
        try:
            self.projects.rename(self.project.key, name)
        except (OSError, ValueError) as exc:
            self._project_error(exc)
            return
        self.project = projects.Project(self.project.key, " ".join(name.split()))
        self._refresh_projects()

    def switch_project(self, key: str) -> None:
        """Open the database of another project; the present one stays open if that fails."""
        if key == self.project.key:
            self._refresh_projects()   # the click has removed the mark of the menu
            return
        opened = None
        try:
            opened = DossierFlowRepository(self.projects.path(key))
            self.projects.select(key)
        except Exception as exc:
            if opened is not None:
                opened.close()
            self._project_error(exc)
            self._refresh_projects()
            return
        previous, self.repo = self.repo, opened
        previous.close()
        self.project = next(item for item in self.projects.items() if item.key == key)
        for field in (self.search_edit, self.ref_code_edit, self.ref_designation_edit, self.bordereau_edit, self.designation_edit):
            field.clear()   # typed for the other project
        self._refresh_projects()
        self.refresh_all()
        self.run_daily_backup()
        self.check_drive_updates_on_startup()

    def choose_answer_days(self) -> None:
        question = for_project(self.translator, self.project, self.t("answer_days_question"))
        days, accepted = QInputDialog.getInt(self, self.t("answer_days"), question, self.repo.answer_days(), 0, 365)
        if accepted:
            self.repo.set_answer_days(days)
            self.refresh_all()

    def set_display_size(self, size: int) -> None:
        if size == display.chosen_size(self.settings):
            return
        self.settings.setValue(display.SETTING, size)
        self.settings.sync()   # the new copy of the program reads it at once
        if not confirm(self, self.translator, self.t("display_restart")):
            return
        try:
            display.start_again()
        except OSError as exc:
            logger.exception("Restart failed")
            QMessageBox.warning(self, self.t("error"), str(exc))
            return
        self.close()

    def t(self, key: str, **kwargs: object) -> str:
        return self.translator.t(key, **kwargs)

    def apply_language(self) -> None:
        self._refresh_projects()
        direction = Qt.LayoutDirection.RightToLeft if self.translator.is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        # Latin titles and figures would otherwise stay on the left in the Arabic layout.
        side = Qt.AlignmentFlag.AlignRight if self.translator.is_rtl() else Qt.AlignmentFlag.AlignLeft
        for label in (self.title_label, *(card.value_label for card in self.stat_cards.values())):
            label.setAlignment(side | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
        self.title_label.setText(self.t("app_title"))
        self.subtitle_label.setText(self.t("header_subtitle"))
        self.developer_title.setText(self.t("developer_credit"))
        self.developer_title.setToolTip(self._contact_page)
        self.developer_mail.setToolTip(self.t("email_tooltip"))
        self.save_button.setText(self.t("save"))
        self.refresh_telemetry_button()
        self.language_button.setText(self.translator.language.upper())
        self.export_button.setText(self.t("export_docs"))
        self.excel_action.setText(f"{self.t('export_excel')}\tCtrl+E")
        self.word_action.setText(self.t("export_word"))
        self.drive_button.setText(self.t("drive_db_update"))
        self.folder_button.setText(self.t("open_data_short"))
        self.guide_button.setText(self.t("user_guide"))
        self.guide_button.setToolTip(f"{self.t('user_guide_tooltip')} (F1)")
        for name, button in self.row_buttons.items():
            button.setText(self.t(ROW_ACTION_KEYS[name]))
        self.mode_new_button.setText(self.t("new_fiche_mode"))
        self.mode_ref_button.setText(self.t("ref_catalog_mode"))
        self.table_title_label.setText(self.t("tab_all_articles"))
        self.sort_hint_label.setText(self.t("all_articles_hint"))
        self.search_edit.setPlaceholderText(self.t("search_placeholder"))
        self.search_edit.setToolTip(f"{self.t('search')} (Ctrl+F)")
        self.primary_tab_bar.set_navigation_tooltips(
            self.t("previous_tabs"),
            self.t("next_tabs"),
        )
        self.save_button.setToolTip(f"{self.t('save')} (Ctrl+S)")
        self.language_button.setToolTip(self.t("language_switch_tooltip"))
        self.export_button.setToolTip(f"{self.t('export_excel')} / {self.t('export_word')}")
        self.drive_button.setToolTip(self.t("drive_update_title"))
        self.folder_button.setToolTip(self.t("open_data_folder"))
        self.import_hint_label.setText(self.t("excel_hint"))
        self.import_button.setText(self.t("import_excel"))
        self.add_ref_button.setText(self.t("add_to_ref"))
        self.create_fiche_button.setText(self.t("validate_send"))
        self.new_form_labels["available_ref"].setText(self.t("available_ref"))
        self.new_form_labels["fn_code"].setText(self.t("fn_code"))
        self.new_form_labels["designation"].setText(self.t("designation"))
        self.new_form_labels["revision"].setText(self.t("revision"))
        self.new_form_labels["sent_date"].setText(self.t("sent_date"))
        self.new_form_labels["bordereau"].setText(self.t("bordereau"))
        self.ref_form_labels["ref_code"].setText(self.t("ref_code"))
        self.ref_form_labels["designation"].setText(self.t("designation"))

        self.system_menu.setTitle(self.t("settings"))
        self.backup_action.setText(self.t("backup_db"))
        self.restore_action.setText(self.t("restore_db"))
        self.drive_update_action.setText(self.t("drive_db_update"))
        self.reset_action.setText(self.t("reset_data"))
        self.attachments_export_action.setText(self.t("attachments_export"))
        self.attachments_import_action.setText(self.t("attachments_import"))
        self.open_folder_action.setText(self.t("open_data_folder"))
        self.exit_action.setText(self.t("exit"))
        self.display_menu.setTitle(self.t("display_size"))
        self.palette_menu.setTitle(self.t("palette"))
        for name, action in self.palette_actions.items():
            action.setText(self.t(f"palette_{name}"))
        self.answer_days_action.setText(self.t("answer_days"))
        self.display_actions[display.AUTOMATIC].setText(self.t("display_automatic"))
        self.help_menu.setTitle(self.t("help_menu"))
        self.guide_action.setText(self.t("user_guide"))
        self.log_action.setText(self.t("open_log"))
        self.about_action.setText(self.t("about"))
        if hasattr(self, "language_menu"):
            self.language_menu.clear()
            self._build_language_menu()

        for index, tab_id in enumerate(TAB_ORDER):
            self.tabs_widget.setTabIcon(index, self.status_icons.get(TAB_ICON_KEYS[tab_id], QIcon()))
            self.tables[tab_id].set_headers(self.translator, TAB_DEFINITIONS[tab_id])

        for stat_key, title_key, _ in STATS_ORDER:
            self.stat_cards[stat_key].update_content(self.t(title_key), 0)

        self.switch_mode("fiche" if self.mode_new_button.isChecked() else "ref")
        self._sync_table_title()
        self.refresh_all()

    def switch_mode(self, mode: str) -> None:
        self.mode_new_button.setChecked(mode == "fiche")
        self.mode_ref_button.setChecked(mode == "ref")
        self.form_stack.setCurrentIndex(0 if mode == "fiche" else 1)
        if mode == "fiche":
            self.panel_title_label.setText(self.t("new_fiche"))
            self.panel_subtitle_label.clear()
        else:
            self.panel_title_label.setText(self.t("ref_catalog"))
            self.panel_subtitle_label.clear()

    def set_language(self, language_code: str) -> None:
        self.translator.set_language(language_code)
        self.settings.setValue("language", self.translator.language)
        install_qt_translation(self.translator.language)
        self.apply_language()

    def refresh_telemetry_button(self, status: dict[str, Any] | None = None) -> None:
        if status is None:
            try:
                status = telemetry.telemetry_status(self.projects.main_db_path, allow_remote=False)
            except Exception:
                status = {"enabled": False, "device_id": "", "source": ""}
        self._telemetry_enabled = bool(status.get("enabled"))
        enabled = bool(status.get("enabled"))
        device = str(status.get("device_id") or "")
        self.telemetry_action.setText(self.t("telemetry_button_on") if enabled else self.t("telemetry_button_off"))
        tooltip_key = "telemetry_tooltip_on" if enabled else "telemetry_tooltip_off"
        self.telemetry_action.setToolTip(self.t(tooltip_key, device_id=device))

    def toggle_telemetry(self) -> None:
        db_path = self.projects.main_db_path
        new_enabled = not self._telemetry_enabled

        def _toggle(_progress) -> tuple[dict[str, Any], str]:
            telemetry.set_local_telemetry_enabled(db_path, new_enabled)
            error = ""
            if new_enabled:
                ok, error = telemetry.send_event_sync(db_path, "telemetry_enabled_from_ui")
                error = "" if ok else error or "-"
            return telemetry.telemetry_status(db_path), error

        def _done(result: tuple[dict[str, Any], str]) -> None:
            status, error = result
            self.refresh_telemetry_button(status)
            if not new_enabled:
                message = self.t("telemetry_disabled")
            else:
                message = self.t("telemetry_enabled_pending" if error else "telemetry_enabled")
            self.status_bar.showMessage(message, 4500)
            if error:
                details = self.t("telemetry_send_failed", error=error)
                QMessageBox.warning(self, self.t("telemetry_title"), f"{message}\n\n{details}")
            else:
                QMessageBox.information(self, self.t("telemetry_title"), message)

        self.telemetry_action.setEnabled(False)
        task = BackgroundTask(_toggle, self)
        task.finished.connect(lambda: self.telemetry_action.setEnabled(True))
        task.finished.connect(task.deleteLater)
        task.succeeded.connect(_done)
        task.failed.connect(lambda message: QMessageBox.warning(self, self.t("telemetry_title"), message))
        task.start()

    def open_drive_update_dialog(self) -> None:
        dialog = DriveDatabaseUpdateDialog(self.repo, self.translator, self, project=self.project, scope=update_scope(self.project, self.projects), device_db_path=self.projects.main_db_path)
        QTimer.singleShot(0, dialog.check_updates)
        if dialog.exec() or dialog.changed:
            self.refresh_all()

    def start_device_telemetry(self) -> None:
        db_path = self.projects.main_db_path

        def _start(_progress) -> dict[str, Any]:
            telemetry.queue_startup_heartbeat(db_path)
            return telemetry.telemetry_status(db_path)

        # The configuration may come from the network, so never fetch it on the UI thread.
        task = BackgroundTask(_start, self)
        task.succeeded.connect(self.refresh_telemetry_button)
        task.finished.connect(task.deleteLater)
        task.start()
        if self._telemetry_timer is None:
            self._telemetry_timer = QTimer(self)
            self._telemetry_timer.timeout.connect(self.send_device_heartbeat)
        if not self._telemetry_timer.isActive():
            self._telemetry_timer.start(60 * 60 * 1000)

    def send_device_heartbeat(self) -> None:
        db_path = self.projects.main_db_path
        task = BackgroundTask(lambda _progress: telemetry.queue_heartbeat_if_due(db_path), self)
        task.finished.connect(task.deleteLater)
        task.start()

    def check_drive_updates_on_startup(self) -> None:
        if self._startup_update_thread is not None and self._startup_update_thread.isRunning():
            return
        project, db_path, scope = self.project, self.repo.db_path, update_scope(self.project, self.projects)
        thread = BackgroundTask(lambda _progress: drive_update.check_updates(db_path, **scope), self)
        self._startup_update_thread = thread

        def _success(result: dict[str, Any]) -> None:
            self._startup_update_thread = None
            if project != self.project:   # the answer is about the database of another project
                self.check_drive_updates_on_startup()
                return
            if result.get("published_projects") is not None:
                self.projects.set_published(result["published_projects"])
                self._refresh_projects()
            if self.ask_first_project():
                return   # the choice has started another check
            if str(result.get("status") or "") != "available":
                return
            try:
                telemetry.queue_update_event(
                    self.projects.main_db_path,
                    "update_available",
                    app_update=bool(result.get("app_update")),
                    data_update=bool(result.get("data_update")),
                    remote_app_version=str(result.get("remote_app_version") or ""),
                    remote_data_version=str(result.get("remote_data_version") or ""),
                )
            except Exception:
                pass
            dialog = DriveDatabaseUpdateDialog(
                self.repo,
                self.translator,
                self,
                initial_result=result,
                startup_prompt=True,
                project=self.project,
                scope=update_scope(self.project, self.projects),
                device_db_path=self.projects.main_db_path,
            )
            if dialog.exec() or dialog.changed:
                self.refresh_all()

        def _failure(message: str) -> None:
            self._startup_update_thread = None
            self.status_bar.showMessage(f"{self.t('drive_failed')}: {message}", 5000)

        thread.succeeded.connect(_success)
        thread.failed.connect(_failure)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def save_current_work(self) -> None:
        self.repo.commit()
        self.status_bar.showMessage(self.t("save_success"), 3000)

    def run_daily_backup(self) -> None:
        try:
            backups.daily_backup(self.repo)
        except Exception as exc:
            logger.exception("Daily backup failed")
            self.status_bar.showMessage(self.t("backup_failed", error=error_text(self.translator, exc)), 8000)

    def _safety_backup(self, reason: str) -> bool:
        return safety_backup(self, self.translator, self.repo, reason)

    def backup_database(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            self.t("backup_db"),
            clean_oudex_filename("Database", "db", project=self.project.name),
            "Database (*.db)",
        )
        if not path:
            return
        try:
            self.repo.backup_database(path)
        except Exception as exc:
            logger.exception("Backup failed")
            QMessageBox.warning(self, self.t("error"), error_text(self.translator, exc))
            return
        QMessageBox.information(self, self.t("success"), self.t("backup_success"))

    def restore_database(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.t("restore_db"), "", "Database (*.db)")
        if not path:
            return
        if not confirm(self, self.translator, for_project(self.translator, self.project, self.t("confirm_restore"))) or not self._safety_backup("Restore"):
            return
        try:
            self.repo.restore_database(path)
        except Exception as exc:
            logger.exception("Restore failed")
            QMessageBox.warning(self, self.t("error"), error_text(self.translator, exc))
            return
        self.refresh_all()
        QMessageBox.information(self, self.t("success"), self.t("restore_success"))

    def reset_data(self) -> None:
        message = for_project(self.translator, self.project, f"{self.t('confirm_reset')}\n\n{self.t('safety_backup_note')}")
        if not confirm(self, self.translator, message) or not self._safety_backup("Reset"):
            return
        self.repo.reset_all_data()
        self.refresh_all()

    def open_user_guide(self) -> None:
        guide = user_guide_path(self.translator.language)
        if guide is None or not QDesktopServices.openUrl(QUrl.fromLocalFile(guide)):
            QMessageBox.warning(self, self.t("user_guide"), self.t("user_guide_missing"))

    def open_log(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.projects.main_db_path).with_name(LOG_FILENAME))))

    def show_about(self) -> None:
        QMessageBox.about(self, self.t("about"), self.t("about_text", version=APP_VERSION))

    def open_data_folder(self) -> None:
        os.startfile(str(Path(self.repo.db_path).parent))

    def _suggest_export_filename(self, extension: str) -> str:
        suffix = extension.lower().lstrip(".")
        kind = "Report" if suffix == "docx" else "Export"
        return clean_oudex_filename(kind, suffix, project=self.project.name)

    def refresh_forms(self) -> None:
        available_refs = self.repo.fetch_available_refs()
        current_ref = self.available_ref_combo.currentText()
        self.ref_lookup = {}
        self.available_ref_combo.blockSignals(True)
        self.available_ref_combo.clear()
        for row in available_refs:
            label = f"{row['code_ref']} - {row['designation']}"
            self.available_ref_combo.addItem(label)
            self.ref_lookup[label] = int(row["id"])
        self.available_ref_combo.blockSignals(False)
        if current_ref and current_ref in self.ref_lookup:
            self.available_ref_combo.setCurrentText(current_ref)
        self.fn_combo.clear()
        self.fn_combo.addItems(self.repo.available_fn_codes())
        self.on_ref_selection_changed()

    def on_ref_selection_changed(self) -> None:
        text = self.available_ref_combo.currentText()
        if " - " in text:
            self.designation_edit.setText(text.split(" - ", 1)[1])

    def create_fiche_from_panel(self) -> None:
        ref_text = self.available_ref_combo.currentText()
        ref_id = self.ref_lookup.get(ref_text)
        if not ref_id or not self.fn_combo.currentText().strip():
            QMessageBox.warning(self, self.t("warning"), self.t("invalid_form"))
            return
        try:
            self.repo.create_fiche(
                self.fn_combo.currentText(),
                ref_id,
                self.designation_edit.text(),
                self.revision_combo.currentText(),
                qdate_to_db(self.sent_date_edit.date()),
                self.bordereau_edit.text(),
            )
        except (sqlite3.IntegrityError, ValueError) as exc:
            QMessageBox.warning(self, self.t("warning"), error_text(self.translator, exc))
            return
        self.refresh_all()

    def add_ref_from_panel(self) -> None:
        try:
            self.repo.save_ref(self.ref_code_edit.text(), self.ref_designation_edit.text())
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, self.t("warning"), self.t("duplicate_ref"))
            return
        except ValueError as exc:
            QMessageBox.warning(self, self.t("warning"), error_text(self.translator, exc))
            return
        self.ref_code_edit.clear()
        self.ref_designation_edit.clear()
        self.refresh_all()

    def import_excel(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.t("import_excel"), "", "Excel (*.xlsx *.xlsm)")
        if not path:
            return
        try:
            refs, fiches = self.repo.import_ref_excel(path)
        except Exception as exc:
            logger.exception("Excel import failed")
            QMessageBox.warning(self, self.t("error"), self.t("import_failed", error=error_text(self.translator, exc)))
            return
        self.refresh_all()
        QMessageBox.information(self, self.t("success"), self.t("import_summary", refs=refs, fiches=fiches))

    def refresh_all(self) -> None:
        snapshot = self.repo.get_dashboard_snapshot()
        for stat_key, title_key, _ in STATS_ORDER:
            self.stat_cards[stat_key].update_content(self.t(title_key), snapshot.stats[stat_key])
        for tab_id in TAB_ORDER:
            table = self.tables[tab_id]
            table.set_headers(self.translator, TAB_DEFINITIONS[tab_id])
            table.populate(self.translator, snapshot.tabs[tab_id], self.status_icons)
            title = f"{self.t(TAB_TITLE_KEYS[tab_id])} ({len(snapshot.tabs[tab_id])})"
            self.tabs_widget.setTabText(TAB_ORDER.index(tab_id), title)
        warnings = [
            ("late_shipments", snapshot.stats["late"]),
            ("late_answers", snapshot.stats["no_answer"]),
            ("open_reservations", len(snapshot.tabs["reservations"])),
        ]
        days = self.repo.answer_days()
        self.late_label.setText("     ".join(self.t(key, count=count, days=days) for key, count in warnings if count))
        self._rebuild_search_catalog(snapshot)
        self._apply_search_filter()
        self._refresh_row_buttons()
        self.refresh_forms()

    def current_row(self, tab_id: str) -> DashboardRow | None:
        return self.tables[tab_id].current_row_context()

    def open_stat_tab(self, stat_key: str) -> None:
        tab_id = STAT_TAB_TARGETS.get(stat_key)
        if not tab_id or tab_id not in self.tables:
            return
        self.search_edit.clear()
        self.tabs_widget.setCurrentIndex(TAB_ORDER.index(tab_id))
        self.tables[tab_id].setFocus()

    def selected_rows(self, tab_id: str) -> list[DashboardRow]:
        return self.tables[tab_id].selected_rows_context()

    def handle_row_double_click(self, tab_id: str) -> None:
        row = self.current_row(tab_id)
        if not row:
            return
        if tab_id in {"all_articles", "not_submitted"} and row.kind == "ref" and row.fiche_id is None:
            self.open_create_dialog(row.ref_id or row.item_id)
        elif tab_id == "all_articles" and row.fiche_id and row.stage in {1, 2}:
            self.open_status_dialog(row.fiche_id)
        elif tab_id == "all_articles" and row.fiche_id and row.stage == 3 and not row.has_order:
            self.open_order_dialog(row.fiche_id)
        elif tab_id == "all_articles" and row.fiche_id and (row.has_order or row.stage == 4):
            self.open_logistics_dialog(row.fiche_id)
        elif tab_id in {"submitted", "in_progress", "rejected", "reservations", "not_ordered"}:
            self.open_status_dialog(row.fiche_id or row.item_id)
        elif tab_id in {"ordered", "shipped", "in_transit", "delivered"} or (tab_id == "all_articles" and row.fiche_id):
            target = row.fiche_id or row.item_id
            if row.stage == 3 and not row.has_order:
                self.open_order_dialog(target)
            elif row.stage >= 3:
                self.open_logistics_dialog(target)

    def _row_actions(self, tab_id: str) -> dict[str, Callable[..., None]]:
        """What can be done now with the selected row: for the buttons and the context menu."""
        row = self.current_row(tab_id)
        if not row:
            return {}
        actions: dict[str, Callable[..., None]] = {}
        fiche_id = row.fiche_id
        if row.kind == "ref" and fiche_id is None:
            actions["create"] = lambda *_: self.open_create_dialog(row.ref_id or row.item_id)
        elif fiche_id:
            actions["process"] = lambda *_: self.open_status_dialog(fiche_id)
            if row.stage == 3:
                actions["order"] = lambda *_: self.open_order_dialog(fiche_id)
            if row.stage >= 3 and (row.has_order or row.stage == 4):
                actions["logistics"] = lambda *_: self.open_logistics_dialog(fiche_id)
            actions["attachments"] = lambda *_: self.open_attachments_dialog(row)
        actions["edit"] = lambda *_: self.open_edit_dialog(row)
        actions["delete"] = lambda *_: self.delete_selected(tab_id)
        return actions

    def _run_row_action(self, name: str) -> None:
        handler = self._row_actions(TAB_ORDER[self.tabs_widget.currentIndex()]).get(name)
        if handler is not None:
            handler()

    def _refresh_row_buttons(self) -> None:
        index = self.tabs_widget.currentIndex()
        if index < 0:
            return
        available = self._row_actions(TAB_ORDER[index])
        for name, button in self.row_buttons.items():
            button.setEnabled(name in available)
        self._refresh_documents()

    def show_context_menu(self, tab_id: str, position) -> None:
        row = self.current_row(tab_id)
        if not row:
            return
        menu = QMenu(self)
        for name, handler in self._row_actions(tab_id).items():
            if name == "edit":
                menu.addSeparator()
            menu.addAction(icon(name), self.t(ROW_ACTION_KEYS[name])).triggered.connect(handler)
        menu.exec(self.tables[tab_id].viewport().mapToGlobal(position))

    def open_create_dialog(self, ref_id: int) -> None:
        dialog = CreateFicheDialog(self.repo, self.translator, ref_id, self)
        if dialog.exec():
            self.refresh_all()

    def open_status_dialog(self, fiche_id: int) -> None:
        dialog = StatusDialog(self.repo, self.translator, fiche_id, self)
        if dialog.exec():
            self.refresh_all()

    def open_logistics_dialog(self, fiche_id: int) -> None:
        dialog = LogisticsDialog(self.repo, self.translator, fiche_id, self)
        if dialog.exec():
            self.refresh_all()
        else:
            self.refresh_all()

    def open_order_dialog(self, fiche_id: int) -> None:
        dialog = OrderDialog(self.repo, self.translator, fiche_id, self)
        if dialog.exec():
            self.refresh_all()

    def _selected_documents(self) -> tuple[DashboardRow | None, list[attachments.Attachment]]:
        """The selected submission, and its documents with those of the other ones of its article."""
        row = self.current_row(TAB_ORDER[self.tabs_widget.currentIndex()])
        if row is None or not row.fiche_id:
            return None, []
        try:
            return row, attachments.AttachmentStore(self.repo.db_path).for_fiche(self.repo, row.fiche_id)
        except (OSError, sqlite3.Error):   # the lists must stay usable without the documents
            logger.exception("The attachments cannot be read")
            return row, []

    def _refresh_documents(self) -> None:
        """The kinds of documents of the selected file. A click on one opens it."""
        row, items = self._selected_documents()
        present, colours, text = {item.kind for item in items}, palettes.current(), ""
        if row is not None and not present:
            text = f'<span style="color:{colours.muted};">{self.t("attachments_no_file")}</span>'
        elif present:
            names = [
                f'<a href="{kind}" style="color:{colours.web}; font-weight:700; text-decoration:none;">'
                f'{self.t(f"attachment_kind_{kind}").replace(" ", "&nbsp;")}</a>'
                for kind in attachments.KINDS if kind in present
            ]
            text = f'<span style="color:{colours.muted};">{self.t("attachments")}:</span> ' + " &nbsp;•&nbsp; ".join(names)
        self.documents_label.setText(text)
        self.documents_label.setToolTip(self.t("attachments_open_hint") if present else "")

    def open_documents_of_kind(self, kind: str) -> None:
        """Open the only document of this kind; with several, let the user choose."""
        row, items = self._selected_documents()
        chosen = [item for item in items if item.kind == kind]
        if row is None:
            return
        if len(chosen) != 1:
            self.open_attachments_dialog(row)
            return
        try:
            open_document(attachments.AttachmentStore(self.repo.db_path), chosen[0])
        except (OSError, sqlite3.Error, ValueError) as exc:
            logger.warning("The document cannot be opened", exc_info=True)
            QMessageBox.warning(self, self.t("attachments"), error_text(self.translator, exc))

    def open_attachments_dialog(self, row: DashboardRow) -> None:
        subject = " - ".join(value for value in row.values[:3 if row.kind == "fiche" else 2] if value)
        try:
            AttachmentsDialog(self.repo, self.translator, int(row.fiche_id or row.item_id), subject, self).exec()
        except (OSError, sqlite3.Error, ValueError) as exc:
            logger.exception("The attachments cannot be opened")
            QMessageBox.warning(self, self.t("attachments"), error_text(self.translator, exc))
        self.refresh_all()

    def export_attachments(self) -> None:
        name = clean_oudex_filename("Pièces jointes Oudex Flow", "db", project=self.project.name)
        path, _ = QFileDialog.getSaveFileName(self, self.t("attachments_export"), name, "Database (*.db)")
        if path:
            self._exchange_attachments(
                lambda store: store.publish(self.repo, path),
                lambda count: self.t("attachments_exported", count=count, size=attachments.size_text(os.path.getsize(path))),
            )

    def import_attachments(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.t("attachments_import"), "", "Database (*.db)")
        if path:
            self._exchange_attachments(
                lambda store: store.merge(path, published=False), lambda count: self.t("attachments_imported", count=count)
            )

    def _exchange_attachments(self, work: Callable[[attachments.AttachmentStore], int], done: Callable[[int], str]) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        failure, count = "", 0
        try:
            count = work(attachments.AttachmentStore(self.repo.db_path))
        except (OSError, sqlite3.Error, ValueError) as exc:
            logger.exception("The attachments cannot be exchanged")
            failure = error_text(self.translator, exc)
        finally:
            QApplication.restoreOverrideCursor()
        if failure:
            QMessageBox.warning(self, self.t("attachments"), failure)
            return
        self.refresh_all()
        QMessageBox.information(self, self.t("attachments"), done(count))

    def show_note(self, column: str, row: DashboardRow) -> None:
        """The whole remark; its button opens the window where it can be changed."""
        fiche_id = row.fiche_id or row.item_id
        if column == "remark":
            text, change = self.repo.shipment_notes(fiche_id), lambda: self.open_logistics_dialog(fiche_id)
        else:
            source = self.repo.get_ref(row.ref_id or row.item_id) if column == "remarks" else self.repo.get_fiche(fiche_id)
            text, change = str(source["remarques" if column == "remarks" else "motif"] or ""), lambda: self.open_edit_dialog(row)
        subject = " - ".join(value for value in row.values[:3 if row.kind == "fiche" else 2] if value)
        if NoteDialog(self.translator, self.t(column), subject, text, self).exec():
            change()

    def open_edit_dialog(self, row: DashboardRow) -> None:
        try:
            dialog = EditDialog(self.repo, self.translator, row, self)
            if dialog.exec():
                self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, self.t("error"), str(exc))

    def delete_selected(self, tab_id: str) -> None:
        rows = self.selected_rows(tab_id)
        if not rows:
            return
        ref_ids = [row.ref_id or row.item_id for row in rows if row.kind == "ref"]
        fiche_ids = [row.fiche_id or row.item_id for row in rows if row.kind == "fiche"]
        linked = self.repo.count_fiches_for_refs(ref_ids) if ref_ids else 0
        details = [self.t("confirm_delete_count", count=len(rows))]
        if linked:
            details.append(self.t("confirm_delete_linked", fiches=linked))
        if not confirm_delete(self, self.translator, self.repo, *details):
            return
        if ref_ids:
            self.repo.delete_refs(ref_ids)
        if fiche_ids:
            self.repo.delete_fiches(fiche_ids)
        self.refresh_all()

    def _export(self, exporter: Callable[..., None], path: str) -> None:
        try:
            exporter(self.repo, path, self.translator, self.project.name)
        except Exception as exc:
            logger.exception("Export failed")
            # xlsxwriter wraps the PermissionError raised when the file is open in Excel
            locked = isinstance(exc.__context__, PermissionError)
            # Not the exception itself in a variable: that cycle would keep this window until after Qt is gone.
            message = self.t("file_locked") if locked else error_text(self.translator, exc)
            QMessageBox.warning(self, self.t("error"), message)
            return
        QMessageBox.information(self, self.t("success"), self.t("export_success"))

    def export_excel(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self.t("export_excel"), self._suggest_export_filename("xlsx"), "Excel (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        self._export(export_to_excel, path)

    def export_word(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self.t("export_word"), self._suggest_export_filename("docx"), "Word (*.docx)")
        if not path:
            return
        if not path.lower().endswith(".docx"):
            path += ".docx"
        self._export(export_to_word, path)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        try:
            if self._telemetry_timer is not None:
                self._telemetry_timer.stop()
            telemetry.send_shutdown_event(self.projects.main_db_path)
        except Exception:
            pass
        self.repo.close()
        attachments.forget_opened()
        super().closeEvent(event)


_qt_translator: QTranslator | None = None


def install_qt_translation(language: str) -> None:
    """Translate Qt's own texts (OK, Cancel, Yes, No, calendar...)."""
    global _qt_translator
    app = QApplication.instance()
    if app is None:
        return
    # Dialogs are separate windows: they follow the application, not the main window.
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if language == "ar" else Qt.LayoutDirection.LeftToRight)
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
    _qt_translator = QTranslator(app)
    if _qt_translator.load(f"qtbase_{language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(_qt_translator)


def run() -> None:
    size = display.prepare()
    app = QApplication.instance() or QApplication([])
    display.forget()
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(APP_ORG)
    app.setStyle("Fusion")
    log_path = setup_logging(Path(get_db_path()).parent)
    logger.info("Oudex Flow %s started, display %s %%", APP_VERSION, size)
    window = MainWindow()
    install_qt_translation(window.translator.language)
    install_exception_hooks(
        lambda exc: QMessageBox.critical(
            window, window.t("error"), window.t("unexpected_error", error=exc, path=log_path)
        )
    )
    window.showMaximized()
    app.exec()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        QMessageBox.critical(None, "Fatal error", traceback.format_exc())
