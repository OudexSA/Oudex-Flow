from __future__ import annotations

APP_TITLE = "Oudex Flow"
APP_VERSION = "1.1.0"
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

APP_STYLESHEET = """
QWidget {
    background: transparent;
    color: #F3F6FB;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QMainWindow,
QDialog,
QWidget#CentralRoot {
    background: #1A2740;
}
QLabel {
    background: transparent;
}
QLabel#AppTitle {
    color: #F3F6FB;
    font-family: "Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI";
    font-size: 17pt;
    font-weight: 800;
}
QLabel#SubTitle {
    color: #A7B4C8;
    font-size: 9.2pt;
    font-weight: 600;
}
QLabel#HeaderMeta,
QLabel#MutedLabel {
    color: #9AAAC0;
    font-size: 8.3pt;
    font-weight: 600;
}
QLabel#SectionTitle {
    color: #F3F6FB;
    font-size: 11.2pt;
    font-weight: 700;
}
QFrame#PanelCard,
QFrame#DialogCard,
QFrame#ToolbarFrame,
QFrame#HeaderCard,
QFrame#ActionCard,
QFrame#BrandCard {
    background: #1A2540;
    border: 1px solid rgba(255,255,255,0.09);
    border-radius: 14px;
}
QFrame#PanelCard:hover,
QFrame#ToolbarFrame:hover {
    border-color: rgba(255,255,255,0.16);
}
QPushButton,
QToolButton {
    background: #253454;
    border: 1px solid rgba(255,255,255,0.26);
    border-radius: 10px;
    color: #F3F6FB;
    font-size: 8.8pt;
    font-weight: 600;
    min-height: 32px;
    max-height: 32px;
    padding: 0 12px;
}
QPushButton:hover,
QToolButton:hover {
    background: #2A3B5F;
    border-color: #0F6CBD;
}
QPushButton:pressed,
QToolButton:pressed {
    background: #1E2A44;
}
QPushButton:checked,
QToolButton:checked {
    background: rgba(15,108,189,0.18);
    border-color: #0F6CBD;
    color: #F3F6FB;
}
QPushButton[accent="true"],
QToolButton[accent="true"] {
    background: #0F6CBD;
    border-color: #0F6CBD;
    color: white;
}
QPushButton[accent="true"]:hover,
QToolButton[accent="true"]:hover {
    background: #115EA3;
    border-color: #115EA3;
}
QPushButton[accent="true"]:pressed,
QToolButton[accent="true"]:pressed {
    background: #0E538F;
    border-color: #0E538F;
}
QPushButton:disabled,
QToolButton:disabled {
    background: #1B2942;
    border-color: rgba(255,255,255,0.10);
    color: #71819A;
}
QPushButton[danger="true"]:hover,
QToolButton[danger="true"]:hover {
    background: #5B2733;
    border-color: #f87171;
}
QToolButton::menu-indicator {
    image: none;
}
QToolTip {
    background: #0F1A2E;
    color: #F3F6FB;
    border: 1px solid rgba(255,255,255,0.24);
    padding: 4px 6px;
}
QLineEdit,
QComboBox,
QDateEdit,
QTextEdit,
QPlainTextEdit,
QTableWidget,
QTabWidget::pane {
    background: #16233A;
    border: 1px solid rgba(255,255,255,0.16);
    border-radius: 10px;
    color: #F3F6FB;
    selection-background-color: rgba(15,108,189,0.26);
    selection-color: #ffffff;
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
    image: url("@ASSETS@/chevron.png");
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
    border: 1px solid #0F6CBD;
}
QComboBox QAbstractItemView {
    background: #1A2540;
    border: 1px solid rgba(255,255,255,0.24);
    color: #F3F6FB;
    selection-background-color: rgba(15,108,189,0.24);
}
QTabBar::tab {
    background: #223252;
    color: #C9D5E8;
    border: 1px solid rgba(255,255,255,0.14);
    border-radius: 10px;
    padding: 7px 10px;
    margin: 0 5px 6px 0;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: #27416d;
    color: #F3F6FB;
    border: 1px solid #0F6CBD;
}
QTabBar::tab:hover:!selected {
    background: #2A3B5F;
    color: #E3EDF9;
    border-color: rgba(255,255,255,0.24);
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"] {
    background: #27416D;
    border: 1px solid #5D84B5;
    border-radius: 14px;
    color: #F3F6FB;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    margin: 0 2px;
    padding: 0;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:hover {
    background: #31527F;
    border-color: #8FB3E3;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:pressed {
    background: #1D3558;
}
QTabBar#PrimaryTabBar QToolButton[tabNavigation="true"]:disabled {
    background: #1B2942;
    border-color: #3B4F6B;
    color: #71819A;
}
QTabWidget::pane {
    background: transparent;
    border: none;
    margin-top: 2px;
}
QHeaderView::section {
    background: #1E2B47;
    color: #C7D5EA;
    border: 0;
    border-right: 1px solid rgba(255,255,255,0.08);
    border-bottom: 1px solid rgba(255,255,255,0.08);
    padding: 8px 10px;
    font-weight: 700;
}
QTableCornerButton::section {
    background: #1E2B47;
    border: 0;
    border-right: 1px solid rgba(255,255,255,0.08);
    border-bottom: 1px solid rgba(255,255,255,0.08);
}
QTableWidget {
    gridline-color: rgba(255,255,255,0.03);
    alternate-background-color: #1E2B47;
    border-radius: 14px;
}
QTableWidget::item:selected {
    background: rgba(15,108,189,0.28);
    color: #ffffff;
}
QMenu {
    background: #1A2540;
    border: 1px solid rgba(255,255,255,0.22);
    color: #F3F6FB;
    border-radius: 10px;
}
QMenu::item {
    padding: 6px 14px;
    border-radius: 6px;
}
QMenu::item:selected {
    background: rgba(15,108,189,0.18);
}
QCheckBox,
QRadioButton {
    color: #A7B4C8;
}
QMenuBar {
    background: #1A2740;
    color: #DCE7F5;
    border: none;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 8px;
    border-radius: 6px;
}
QMenuBar::item:selected {
    background: rgba(255,255,255,0.08);
}
QStatusBar {
    background: #1A2740;
    color: #9AAAC0;
    border-top: 1px solid rgba(255,255,255,0.08);
}
QProgressBar {
    background: #16233A;
    border: 1px solid rgba(255,255,255,0.16);
    border-radius: 9px;
    color: #F3F6FB;
    height: 18px;
    text-align: center;
}
QProgressBar::chunk {
    background: #0F6CBD;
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
    background: rgba(255,255,255,0.12);
    border-radius: 6px;
    min-height: 24px;
    min-width: 24px;
}
QScrollBar::handle:vertical:hover,
QScrollBar::handle:horizontal:hover {
    background: rgba(255,255,255,0.20);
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
