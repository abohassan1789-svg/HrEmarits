"""المظهر الموحَّد — الألوان والخطوط وأزرار شريط الأدوات كلّها في ملف واحد (مظهر Itec نفسه، وألوانه
من عائلة ألوان مرجع الشاشات ``D:\\PHASEINV2`` نفسها — القسم 2 في الخطة).

تأخذ كلّ شاشة ألوانها من هنا فقط، ليبقى التصميم موحَّدًا في البرنامج كلّه.
قواعد المشروع:
* **كلّ شيء بخطّ عريض (Bold)** ← خطّ البرنامج نفسه عريض، والعناوين أثقل (800–900).
* **التسمية على يمين الحقل** ← :func:`form_layout` (البرنامج كلّه RTL، فتأتي التسمية على يمين الحقل).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QFormLayout, QWidget

# ---- الخط ------------------------------------------------------------------
FONT_FAMILY = "Segoe UI"
FONT_FALLBACKS = "'Segoe UI', 'Tahoma', 'Arial'"
BASE_FONT_PT = 12  # = 16px
FONT_SCALE = BASE_FONT_PT / 10


def scaled(size: float) -> int:
    """مقاس مضبوط على خطّ 10 ← المقاس المكافئ على خطّ 12."""
    return int(round(size * FONT_SCALE))


# ---- الألوان ---------------------------------------------------------------
GREEN = "#137A38"            # الأساسي: العناوين، ورؤوس الجداول، والأزرار الأساسية
GREEN_DARK = "#0F6B30"       # الشريط الجانبي، hover
TEXT = "#111827"
TEXT_MUTED = "#64748B"
BORDER = "#D9E2EC"
BORDER_CARD = "#E2E8F0"
BORDER_INPUT = "#CBD5E1"
BG_CONTENT = "#F1F5F9"
BG_CARD = "#FFFFFF"
BG_READONLY = "#F4F6F9"      # حقل للقراءة فقط
ROW_ALT = "#F8FAFC"
ROW_SELECTED = "#DDF3E6"
FIRST_COLUMN = "#ECFDF3"
RED = "#DC2626"
RED_DARK = "#B91C1C"
BADGE_BG = "#ECFDF3"
BADGE_TEXT = "#087443"
BADGE_BORDER = "#B7E4C7"
TOTAL_BG = "#E8F5EC"         # صندوق الإجمالي
TOTAL_BORDER = "#BFE6CF"
DISABLED = "#CBD5E1"
WARNING_BG = "#FFF7ED"
WARNING_TEXT = "#9A3412"

# ---- ألوان أزرار شريط الأدوات (ثابتة في كلّ الشاشات) -------------------------
BUTTON_COLORS: dict[str, tuple[str, str]] = {
    "new": ("#1A7A3C", "#166534"),
    "edit": ("#64748B", "#475569"),
    "save": ("#2563EB", "#1D4ED8"),
    "delete": ("#DC2626", "#B91C1C"),
    "cancel": ("#6B7280", "#4B5563"),
    "exit": ("#374151", "#1F2937"),
    "delete_all": ("#991B1B", "#7F1D1D"),
    "print": ("#0F766E", "#115E59"),
    "export": ("#0E7490", "#155E75"),
    "toggle": ("#B45309", "#92400E"),               # إيقاف / تفعيل (من Itec)
    "login_log": ("#0F766E", "#115E59"),            # سجلّ الدخول
    "preview_permissions": ("#6D28D9", "#5B21B6"),  # معاينة الصلاحيات
    "primary": (GREEN, GREEN_DARK),
}


def button_style(bg: str, hover: str, fg: str = "#FFFFFF") -> str:
    return (
        f"QPushButton {{ background:{bg}; color:{fg}; border:none; border-radius:6px; "
        "font-weight:800; padding:7px 14px; min-height:24px; }"
        f"QPushButton:hover {{ background:{hover}; }}"
        f"QPushButton:disabled {{ background:{DISABLED}; color:#FFFFFF; }}"
    )


def toolbar_button_style(kind: str) -> str:
    if kind == "refresh":  # تحديث: أبيض بحدّ رمادي
        return (
            f"QPushButton {{ background:#FFFFFF; color:{TEXT}; border:1px solid {BORDER_INPUT}; "
            "border-radius:6px; font-weight:800; padding:7px 14px; min-height:24px; }"
            "QPushButton:hover { background:#F3F4F6; }"
            f"QPushButton:disabled {{ color:{DISABLED}; }}"
        )
    bg, hover = BUTTON_COLORS.get(kind, BUTTON_COLORS["primary"])
    return button_style(bg, hover)


def form_layout(parent: QWidget | None = None) -> QFormLayout:
    """نموذج حقول: التسمية على يمين الحقل (RTL) وبخطّ عريض، ويأخذ الحقل بقيّة العرض."""
    form = QFormLayout(parent)
    form.setLabelAlignment(Qt.AlignLeading | Qt.AlignVCenter)   # Leading في RTL = يمين
    form.setFormAlignment(Qt.AlignLeading | Qt.AlignTop)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.DontWrapRows)
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(10)
    return form


def app_stylesheet() -> str:
    """التنسيق العام للبرنامج (الحقول، والمجموعات، والجداول، والرسائل)."""
    return f"""
    QWidget {{ font-family: {FONT_FALLBACKS}; color:{TEXT}; font-weight:700; }}
    QMainWindow, QDialog {{ background:{BG_CONTENT}; }}
    QLabel {{ font-weight:800; }}
    QGroupBox {{
        background:{BG_CARD}; border:1px solid {BORDER_CARD}; border-radius:8px;
        margin-top:14px; padding:14px 10px 10px 10px; font-weight:800;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin; subcontrol-position: top right;
        padding:0 8px; color:{GREEN}; font-weight:900;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit, QPlainTextEdit {{
        background:#FFFFFF; border:1px solid {BORDER_INPUT}; border-radius:7px;
        padding:6px 8px; min-height:26px; font-weight:700;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QDateEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{ border:1px solid {GREEN}; }}
    QLineEdit:read-only {{ background:{BG_READONLY}; }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled,
    QTextEdit:disabled, QPlainTextEdit:disabled {{ background:{ROW_ALT}; color:{TEXT_MUTED}; }}
    QTableView, QTableWidget {{
        background:#FFFFFF; alternate-background-color:{ROW_ALT};
        border:1px solid {BORDER_CARD}; gridline-color:{BORDER_CARD};
        selection-background-color:{ROW_SELECTED}; selection-color:{TEXT}; font-weight:700;
    }}
    QHeaderView::section {{
        background:{GREEN}; color:#FFFFFF; font-weight:900; padding:10px 8px; border:none;
        border-left:1px solid {GREEN_DARK};
    }}
    QToolTip {{ background:#FFFFFF; color:{TEXT}; border:1px solid {BORDER_INPUT}; font-weight:700; }}
    QMessageBox QLabel {{ font-size:16px; font-weight:800; }}
    QMessageBox QPushButton {{ font-weight:800; min-width:84px; padding:6px 14px; }}
    """


def apply_app_theme(app: QApplication) -> None:
    app.setLayoutDirection(Qt.RightToLeft)
    app.setStyle("Fusion")
    font = QFont(FONT_FAMILY, BASE_FONT_PT)
    font.setBold(True)
    app.setFont(font)
    app.setStyleSheet(app_stylesheet())
