"""Light / dark themes: a Fusion palette plus a stylesheet generated from one colour table."""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

PALETTES: dict[str, dict[str, str]] = {
    "light": dict(bg="#f4f5f7", surface="#ffffff", surface2="#eceef2", border="#d9dce3", text="#1f2430",
                  muted="#667085", accent="#3b6ef6", accent_hover="#2f5ce0", on_accent="#ffffff",
                  danger="#d92d20", warn_bg="#fff4e5", warn_border="#f5c98a", warn_text="#8a4b00",
                  selection="#cfe0ff", toast="#1f2430", on_toast="#ffffff"),
    "dark": dict(bg="#14161a", surface="#1c1f26", surface2="#252932", border="#333844", text="#e6e8ee",
                 muted="#98a2b3", accent="#6c8dff", accent_hover="#839eff", on_accent="#0b1020",
                 danger="#f97066", warn_bg="#3a2a10", warn_border="#6b4a1a", warn_text="#ffd8a1",
                 selection="#2c3f78", toast="#e6e8ee", on_toast="#14161a"),
}


def resolve_theme(setting: str, app: QApplication | None = None) -> str:
    if setting in PALETTES:
        return setting
    app = app or QApplication.instance()
    try:
        from PySide6.QtCore import Qt
        return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    except Exception:
        return "light"


def build_stylesheet(c: dict[str, str]) -> str:
    return f"""
* {{ font-size: 13px; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QWidget {{ color: {c['text']}; }}
QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
#Sidebar {{ background: {c['surface']}; border-right: 1px solid {c['border']}; }}
#AppTitle {{ font-size: 16px; font-weight: 600; }}
#SectionLabel {{ color: {c['muted']}; font-size: 11px; font-weight: 600; }}
#Muted, QLabel[muted="true"] {{ color: {c['muted']}; }}
#Card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; }}
#CardHeader {{ border-bottom: 1px solid {c['border']}; }}
#CardTitle {{ font-weight: 600; }}
QPushButton, QToolButton {{ background: {c['surface2']}; border: 1px solid {c['border']}; border-radius: 8px;
    padding: 7px 12px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {c['accent']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['muted']}; background: {c['bg']}; border-color: {c['border']}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {c['accent']}; }}
QPushButton[variant="primary"] {{ background: {c['accent']}; color: {c['on_accent']}; border-color: {c['accent']};
    font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {c['accent_hover']}; }}
QPushButton[variant="primary"]:disabled {{ background: {c['surface2']}; color: {c['muted']}; }}
QPushButton[variant="nav"] {{ text-align: left; background: transparent; border: 1px solid transparent; }}
QPushButton[variant="nav"]:hover {{ background: {c['surface2']}; }}
QPushButton[variant="nav"]:checked {{ background: {c['selection']}; border-color: transparent; font-weight: 600; }}
QToolButton[variant="flat"] {{ background: transparent; border: 1px solid transparent; padding: 5px; }}
QToolButton[variant="flat"]:hover {{ background: {c['surface2']}; }}
QToolButton:checked {{ background: {c['selection']}; }}
QPlainTextEdit, QTextEdit, QLineEdit, QListWidget, QSpinBox, QKeySequenceEdit {{
    background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 6px;
    selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QPlainTextEdit:focus, QTextEdit:focus, QLineEdit:focus, QListWidget:focus, QSpinBox:focus {{ border-color: {c['accent']}; }}
QPlainTextEdit#Editor {{ border: none; border-radius: 0 0 10px 10px; padding: 12px; font-size: 14px; }}
QComboBox {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 5px 8px; }}
QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; selection-background-color: {c['selection']};
    selection-color: {c['text']}; border: 1px solid {c['border']}; }}
QListWidget::item {{ padding: 6px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {c['selection']}; color: {c['text']}; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 8px; background: {c['surface']}; top: -1px; }}
QTabBar::tab {{ padding: 8px 14px; border: 1px solid transparent; color: {c['muted']}; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QProgressBar {{ background: {c['surface2']}; border: none; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: transparent; }}
QStatusBar {{ background: {c['surface']}; border-top: 1px solid {c['border']}; }}
QStatusBar::item {{ border: none; }}
#Notice {{ background: {c['warn_bg']}; border: 1px solid {c['warn_border']}; border-radius: 8px; }}
#Notice QLabel {{ color: {c['warn_text']}; }}
#Toast {{ background: {c['toast']}; color: {c['on_toast']}; border-radius: 16px; padding: 8px 16px; font-weight: 600; }}
"""


def apply_theme(app: QApplication, setting: str) -> str:
    name = resolve_theme(setting, app)
    c = PALETTES[name]
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.ColorRole.Window, "bg"), (QPalette.ColorRole.Base, "surface"),
                      (QPalette.ColorRole.AlternateBase, "surface2"), (QPalette.ColorRole.Button, "surface2"),
                      (QPalette.ColorRole.Text, "text"), (QPalette.ColorRole.WindowText, "text"),
                      (QPalette.ColorRole.ButtonText, "text"), (QPalette.ColorRole.ToolTipBase, "surface"),
                      (QPalette.ColorRole.ToolTipText, "text"), (QPalette.ColorRole.Highlight, "selection"),
                      (QPalette.ColorRole.HighlightedText, "text"), (QPalette.ColorRole.Link, "accent"),
                      (QPalette.ColorRole.PlaceholderText, "muted"), (QPalette.ColorRole.Mid, "border")):
        pal.setColor(role, QColor(c[key]))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(build_stylesheet(c))
    return name
