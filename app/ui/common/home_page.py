"""الصفحة الرئيسية (بشكل Itec نفسه): شعار الشركة في الوسط يتمدّد مع النافذة، و«AH-CODE HR / للحلول
البرمجية» + رقم التواصل في كبسولة خضراء بحجم صغير في الأسفل على اليسار. لا تقرأ الصفحة أيّ بيانات.

الشعار: النموذج 9 الذي اختاره المستخدم (2026-12-02، القرار 5) — للواجهة الرئيسية فقط (لا أيقونة نافذة).
الملف ``app/assets/home/company_logo.png`` مصدَّر من ``company_logo.svg`` بكثافة ×3 (``LOGO_DENSITY``) فيبقى حادًّا
على الشاشات عالية الدقّة؛ وحجمه الطبيعي = أبعاده ÷ 3. وإن لم يوجد الملف يُرسَم مكانه إطار مؤقت «شعار الشركة».
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.config.paths import resource_root
from app.ui.common.theme import BG_CONTENT, FONT_FAMILY, GREEN, TEXT_MUTED

COMPANY_LOGO = resource_root() / "app" / "assets" / "home" / "company_logo.png"
LOGO_PLACEHOLDER_TEXT = "شعار الشركة"
BRAND = "AH-CODE HR"
TAGLINE = "للحلول البرمجية"
PHONE = "01123746868"
LOGO_DENSITY = 3          # ملف الشعار مصدَّر بثلاثة أضعاف حجمه الطبيعي (للشاشات عالية الدقّة)


class LogoView(QWidget):
    """يصغُر الشعار ويكبُر مع النافذة محافظًا على نِسَبه، وأقصى حجم له هو حجمه الأصلي × 1.25.

    بلا صورة ← إطار مؤقت بالسلوك نفسه.
    """

    MAX_SCALE = 1.25
    PLACEHOLDER_SIZE = QSize(420, 300)

    def __init__(self, pixmap: QPixmap | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self._scaled: QPixmap | None = None
        self.setObjectName("homeLogo")
        self.setMinimumSize(120, 100)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    @property
    def is_placeholder(self) -> bool:
        return self._pixmap is None

    def _natural_size(self) -> QSize:
        if self._pixmap is None:
            return self.PLACEHOLDER_SIZE
        return self._pixmap.deviceIndependentSize().toSize()

    def target_rect(self) -> QRect:
        natural = self._natural_size()
        size = natural.scaled(self.size(), Qt.KeepAspectRatio)
        max_w = int(natural.width() * self.MAX_SCALE)
        if size.width() > max_w:
            size = natural * self.MAX_SCALE
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        rect = self.target_rect()
        painter = QPainter(self)
        if self._pixmap is None:
            self._paint_placeholder(painter, rect)
            return
        ratio = self.devicePixelRatioF()
        pixels = rect.size() * ratio
        if self._scaled is None or self._scaled.size() != pixels:
            self._scaled = self._pixmap.scaled(pixels, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._scaled.setDevicePixelRatio(ratio)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(rect.topLeft(), self._scaled)

    @staticmethod
    def _paint_placeholder(painter: QPainter, rect: QRect) -> None:
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(rect).adjusted(2, 2, -2, -2)
        painter.setBrush(QColor("#FFFFFF"))
        pen = QPen(QColor(GREEN), 3, Qt.DashLine)
        painter.setPen(pen)
        painter.drawRoundedRect(box, 22, 22)
        font = QFont(FONT_FAMILY)
        font.setPixelSize(max(18, int(rect.height() * 0.16)))
        font.setWeight(QFont.Black)
        painter.setFont(font)
        painter.setPen(QColor(GREEN))
        painter.drawText(box, Qt.AlignCenter, LOGO_PLACEHOLDER_TEXT)


class HomePage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homePage")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#homePage {{ background:{BG_CONTENT}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 18)
        outer.setSpacing(8)

        pixmap = QPixmap(str(COMPANY_LOGO)) if COMPANY_LOGO.exists() else None
        if pixmap is not None and not pixmap.isNull():
            pixmap.setDevicePixelRatio(LOGO_DENSITY)
        self.logo_view = LogoView(pixmap)
        outer.addWidget(self.logo_view, 1)

        # «AH-CODE HR» بحجم صغير في الأسفل على اليسار (اليسار الحقيقي حتى مع RTL ← AlignAbsolute).
        self.brand_block = QWidget()
        self.brand_block.setObjectName("brandBlock")
        block = QVBoxLayout(self.brand_block)
        block.setContentsMargins(0, 0, 0, 0)
        block.setSpacing(4)
        title = QLabel(BRAND)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("color:#0F172A; font-size:18px; font-weight:900; letter-spacing:2px; background:transparent;")
        tagline = QLabel(TAGLINE)
        tagline.setAlignment(Qt.AlignCenter)
        tagline.setStyleSheet(f"color:{TEXT_MUTED}; font-size:16px; font-weight:800; background:transparent;")
        block.addWidget(title)
        block.addWidget(tagline)
        block.addWidget(self._phone_pill(), 0, Qt.AlignHCenter)
        outer.addWidget(self.brand_block, 0, Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignBottom)

    @staticmethod
    def _phone_pill() -> QWidget:
        pill = QFrame()
        pill.setObjectName("phonePill")
        pill.setStyleSheet(f"QFrame#phonePill {{ background:{GREEN}; border-radius:14px; }}")
        pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        pill.setLayoutDirection(Qt.LeftToRight)       # الأيقونة ثم الرقم من اليسار إلى اليمين
        row = QHBoxLayout(pill)
        row.setContentsMargins(12, 5, 12, 5)
        row.setSpacing(6)
        row.setDirection(QBoxLayout.LeftToRight)
        for text in ("📞", PHONE):
            label = QLabel(text)
            label.setStyleSheet("color:#FFFFFF; font-size:16px; font-weight:800; background:transparent;")
            row.addWidget(label)
        return pill
