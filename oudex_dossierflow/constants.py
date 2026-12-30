from __future__ import annotations

APP_TITLE = "Oudex Flow"
APP_VERSION = "1.5.1"
# The numbers started again from 1.0.0 after 4.5.2. Programs 4.x only accept a higher number, so each version
# is also offered to them under this one, which never changes. Do not use 4.0 to 4.5 again.
BRIDGE_VERSION = "4.5.3"
APP_ORG = "Oudex"
DB_FILENAME = "Oudex_DossierFlow.db"
LEGACY_DB_FILENAME = "SuiviPro_Manager.db"
ICON_FILENAME = "OudexDossierFlow.ico"
# In the folder docs. Another language of the interface opens the first one.
USER_GUIDES = {
    "en": "Oudex_Flow_User_Guide_EN.pdf",
    "fr": "Oudex_Flow_User_Guide_FR.pdf",
    "ar": "Oudex_Flow_User_Guide_AR.pdf",
}

TRACKING_URLS = {
    "CMA CGM": "https://www.cma-cgm.com/ebusiness/tracking",
    "MSC": "https://www.msc.com/track-a-shipment",
    "Maersk": "https://www.maersk.com/tracking",
    "ONE": "https://ecomm.one-line.com/one-ecom/manage-shipment/cargo-tracking",
    "HMM": "https://www.hmm21.com/e-service/general/trackNTrace/TrackNTrace.do",
    "Hapag-Lloyd": "https://www.hapag-lloyd.com/en/online-business/track/track-by-container.html",
    "COSCO": "https://elines.coscoshipping.com/ebusiness/cargoTracking/",
    "ZIM": "https://www.zim.com/tools/track-a-shipment",
    "OOCL": "https://www.oocl.com/eng/ourservices/eservices/cargotracking/pages/default.aspx",
    "Yang Ming": "https://www.yangming.com/en/esolution/cargo_tracking",
    "Autre": "",
}

TAB_ORDER = [
    "all_articles",
    "submitted",
    "not_submitted",
    "in_progress",
    "rejected",
    "reservations",
    "not_ordered",
    "ordered",
    "shipped",
    "in_transit",
    "delivered",
]

TAB_DEFINITIONS = {
    "all_articles": ["code_ref", "designation", "remarks", "current_status"],
    "submitted": ["code_ref", "fn_code", "designation", "revision", "sent_date", "bordereau"],
    "not_submitted": ["code_ref", "designation", "remarks"],
    "in_progress": ["code_ref", "fn_code", "designation", "revision", "sent_date", "bordereau", "waiting_days"],
    "rejected": ["code_ref", "fn_code", "designation", "revision", "return_date", "reason"],
    "reservations": ["code_ref", "fn_code", "designation", "revision", "validation_date", "reservations", "waiting_days"],
    "not_ordered": ["code_ref", "fn_code", "designation", "revision", "validation_date", "purchase_state"],
    "ordered": ["code_ref", "fn_code", "designation", "revision", "validation_date", "order_date"],
    "shipped": ["code_ref", "fn_code", "designation", "container_count", "last_departure", "last_site", "remark", "shared_with"],
    "in_transit": ["code_ref", "fn_code", "designation", "container_count", "arrived_count", "last_departure", "eta", "days_late", "remark", "shared_with"],
    "delivered": ["code_ref", "fn_code", "designation", "container_count", "last_departure", "last_site", "remark", "shared_with"],
}

# Days without an answer before a warning, until the project has its own number. 0: no warning.
ANSWER_DAYS = 30
ANSWER_SOON = 7   # days before the limit

STATS_ORDER = [
    ("non_soumis", "stat_non_soumis", "#2dd4bf"),
    ("en_cours", "stat_en_cours", "#f59e0b"),
    ("rejetes", "stat_rejetes", "#f87171"),
    ("non_commandes", "stat_non_commandes", "#fb923c"),
    ("en_transit", "stat_en_transit", "#a78bfa"),
    ("livre_site", "stat_livre_site", "#4ade80"),
]

STATUS_ICONS = {
    "non": "#2dd4bf",
    "encours": "#f59e0b",
    "rej": "#f87171",
    "non_cde": "#fb923c",
    "cmd": "#38bdf8",
    "tra": "#a78bfa",
    "exp": "#4ade80",
}

# The names between @ are colours: see palettes.py.
APP_STYLESHEET = """
QWidget {
    background: transparent;
    color: @text@;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QMainWindow,
QDialog,
QWidget#CentralRoot {
    background: @window@;
}
QLabel {
    background: transparent;
}
QLabel#AppTitle {
    color: @text@;
    font-family: "Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI";
    font-size: 17pt;
    font-weight: 800;
}
QLabel#SubTitle {
    color: @muted@;
    font-size: 9.2pt;
    font-weight: 600;
}
QLabel#HeaderMeta,
QLabel#MutedLabel {
    color: @soft@;
    font-size: 8.3pt;
    font-weight: 600;
}
QLabel#SectionTitle {
    color: @text@;
    font-size: 11.2pt;
    font-weight: 700;
}
QFrame#PanelCard,
QFrame#DialogCard,
QFrame#ToolbarFrame,
QFrame#HeaderCard,
QFrame#ActionCard,
QFrame#BrandCard {
    background: @card@;
    border: 1px solid @veil:0.09@;
    border-radius: 14px;
}
QFrame#PanelCard:hover,
QFrame#ToolbarFrame:hover {
    border-color: @veil:0.16@;
}
QPushButton,
QToolButton {
    background: @button@;
    border: 1px solid @veil:0.26@;
    border-radius: 10px;
    color: @text@;
    font-size: 8.8pt;
    font-weight: 600;
    min-height: 32px;
    max-height: 32px;
    padding: 0 12px;
}
QPushButton:hover,
QToolButton:hover {
    background: @button_hover@;
    border-color: @edge@;
}
QPushButton:pressed,
QToolButton:pressed {
    background: @button_pressed@;
}
QPushButton:checked,
QToolButton:checked {
    background: @edge:0.18@;
    border-color: @edge@;
    color: @text@;
}
QPushButton[accent="true"],
QToolButton[accent="true"] {
    background: @accent@;
    border-color: @accent@;
    color: @on_accent@;
}
QPushButton[accent="true"]:hover,
QToolButton[accent="true"]:hover {
    background: @accent_hover@;
    border-color: @accent_hover@;
}
QPushButton[accent="true"]:pressed,
QToolButton[accent="true"]:pressed {
    background: @accent_pressed@;
    border-color: @accent_pressed@;
}
QPushButton:disabled,
QToolButton:disabled {
    background: @button_off@;
    border-color: @veil:0.10@;
    color: @off@;
}
QPushButton[danger="true"]:hover,
QToolButton[danger="true"]:hover {
    background: @danger_back@;
    border-color: @danger@;
}
QToolButton::menu-indicator {
    image: none;
}
QToolTip {
    background: @tip@;
    color: @text@;
    border: 1px solid @veil:0.24@;
    padding: 4px 6px;
}
QLineEdit,
QComboBox,
QDateEdit,
QTextEdit,
QPlainTextEdit,
QTableWidget,
QTabWidget::pane {
    background: @field@;
    border: 1px solid @veil:0.16@;
    border-radius: 10px;
    color: @text@;
    selection-background-color: @selected@;
    selection-color: @on_selected@;
}
QComboBox,
QDateEdit,
QLineEdit {
    min-height: 32px;
    padding: 0 10px;
}
QComboBox::drop-down,
QDateEdit::drop-down {
    border: none;
    background: transparent;
    width: 26px;
}
QComboBox::down-arrow,
QDateEdit::down-arrow {
    image: url("@ASSETS@/@chevron@");
    width: 12px;
    height: 12px;
}
QTextEdit,
QPlainTextEdit {
    padding: 8px 10px;
}
QLineEdit:focus,
QComboBox:focus,
QDateEdit:focus,
QTextEdit:focus,
QPlainTextEdit:focus {
    border: 1px solid @edge@;
}
QComboBox QAbstractItemView {
    background: @card@;
    border: 1px solid @veil:0.24@;
    color: @text@;
    selection-background-color: @selected@;
}
QTabBar::tab {
    background: @tab@;
    color: @tab_text@;
    border: 1px solid @veil:0.14@;
    border-radius: 10px;
    padding: 7px 10px;
    margin: 0 5px 6px 0;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: @tab_on@;
    color: @text@;
    border: 1px solid @edge@;
}
QTabBar::tab:hover:!selected {
    background: @button_hover@;
    color: @tab_over@;
    border-color: @veil:0.24@;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"] {
    background: @arrow@;
    border: 1px solid @arrow_edge@;
    border-radius: 14px;
    color: @text@;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    margin: 0 2px;
    padding: 0;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:hover {
    background: @arrow_hover@;
    border-color: @arrow_edge_hover@;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:pressed {
    background: @arrow_pressed@;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:disabled {
    background: @button_off@;
    border-color: @arrow_edge_off@;
    color: @off@;
}
QTabWidget::pane {
    background: transparent;
    border: none;
    margin-top: 2px;
}
QHeaderView::section {
    background: @row@;
    color: @head@;
    border: 0;
    border-right: 1px solid @veil:0.08@;
    border-bottom: 1px solid @veil:0.08@;
    padding: 8px 10px;
    font-weight: 700;
}
QTableCornerButton::section {
    background: @row@;
    border: 0;
    border-right: 1px solid @veil:0.08@;
    border-bottom: 1px solid @veil:0.08@;
}
QTableWidget {
    gridline-color: @veil:0.03@;
    alternate-background-color: @row@;
    border-radius: 14px;
}
QTableWidget::item:selected {
    background: @selected@;
    color: @on_selected@;
}
QMenu {
    background: @card@;
    border: 1px solid @veil:0.22@;
    color: @text@;
    border-radius: 10px;
}
QMenu::item {
    padding: 6px 14px;
    border-radius: 6px;
}
QMenu::item:selected {
    background: @edge:0.18@;
}
QCheckBox,
QRadioButton {
    color: @muted@;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    background: @field@;
    border: 1px solid @muted@;
    border-radius: 4px;
}
QCheckBox::indicator:hover {
    border-color: @edge@;
}
QCheckBox::indicator:checked {
    background: @accent@;
    border-color: @edge@;
    image: url("@ASSETS@/@check@");
}
QCheckBox::indicator:disabled {
    border-color: @off@;
}
QCheckBox::indicator:checked:disabled {
    background: @off@;
}
QScrollArea {
    background: transparent;
    border: none;
}
QMenuBar {
    background: @window@;
    color: @menu@;
    border: none;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 8px;
    border-radius: 6px;
}
QMenuBar::item:selected {
    background: @veil:0.08@;
}
QStatusBar {
    background: @window@;
    color: @soft@;
    border-top: 1px solid @veil:0.08@;
}
QProgressBar {
    background: @field@;
    border: 1px solid @veil:0.16@;
    border-radius: 9px;
    color: @text@;
    height: 18px;
    text-align: center;
}
QProgressBar::chunk {
    background: @accent@;
    border-radius: 8px;
}
QSplitter::handle {
    background: transparent;
}
QScrollBar:vertical,
QScrollBar:horizontal {
    background: transparent;
    border: none;
    margin: 2px;
}
QScrollBar::handle:vertical,
QScrollBar::handle:horizontal {
    background: @veil:0.12@;
    border-radius: 6px;
    min-height: 24px;
    min-width: 24px;
}
QScrollBar::handle:vertical:hover,
QScrollBar::handle:horizontal:hover {
    background: @veil:0.20@;
}
QScrollBar::add-line,
QScrollBar::sub-line,
QScrollBar::add-page,
QScrollBar::sub-page {
    background: transparent;
    border: none;
}
"""

DECISIONS = [
    "in_progress",
    "approved_a",
    "approved_b",
    "rejected_c",
]
