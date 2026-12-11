"""شاشة «إنشاء المدير» عند أوّل تشغيل — شاشة جديدة (ليست في Itec) بشكل شاشة الدخول نفسه («نصفان»).

بقرار المستخدم (2026-12-01): **لا يوجد مدير افتراضي بكلمة مرور ثابتة**. فإذا كانت القاعدة بلا أيّ مستخدم
تظهر هذه الشاشة قبل شاشة الدخول، فيُدخل المستخدم بنفسه: اسم المستخدم، والاسم الكامل، والوظيفة،
وكلمة المرور وتأكيدها. ويُنشأ المدير (مدير + صلاحية كاملة) بـ ``AuthService.create_first_admin``،
ثم تُفتح شاشة الدخول ليدخل به.

* Enter ينقل من حقل إلى الذي يليه، وEnter في «تأكيد كلمة المرور» يُنشئ المدير.
* هذه الشاشة واجهة فقط، وكلّ التحقّق في الخدمة (ولا تعمل إلا إذا لم يوجد أيّ مستخدم).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.config.db_errors import describe_db_error
from app.services.auth_service import MAX_USERNAME, AuthService
from app.services.errors import BusinessError
from app.ui.common import messages
from app.ui.common.theme import BORDER_INPUT, GREEN, GREEN_DARK, RED, TEXT, TEXT_MUTED
from app.ui.screens.login_screen import brand_panel

FIRST_ADMIN_SIZE = (780, 640)
DONE_TITLE = "إنشاء المدير"
DONE_TEXT = "تمّ إنشاء المدير بنجاح.\nسجِّل الدخول الآن باسم المستخدم وكلمة المرور اللذين أدخلتهما."


class FirstAdminWindow(QDialog):
    def __init__(self, auth_service: AuthService | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.auth_service = auth_service or AuthService()
        self.created_username: str | None = None
        self.setWindowTitle(f"إنشاء المدير - {APP_NAME}")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedSize(*FIRST_ADMIN_SIZE)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui()

    # ---- الواجهة -----------------------------------------------------------
    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(brand_panel())          # من اليمين: العنصر الأوّل = اليمين

        form = QFrame()
        form.setObjectName("adminForm")
        form.setStyleSheet("QFrame#adminForm { background:#FFFFFF; }")
        root.addWidget(form, 1)

        layout = QVBoxLayout(form)
        layout.setContentsMargins(42, 30, 42, 26)
        layout.setSpacing(6)

        heading = QLabel("إنشاء المدير")
        heading.setStyleSheet(f"color:{GREEN}; font-size:24px; font-weight:900; background:transparent;")
        hint = QLabel("هذا أوّل تشغيل للبرنامج على هذه القاعدة، ولا يوجد أيّ مستخدم بعد.\n"
                      "أنشئ حساب المدير (له كلّ الصلاحيات)، ثم سجِّل الدخول به.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px; font-weight:700; background:transparent;")
        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addSpacing(8)

        self.username = self._field(layout, "اسم المستخدم", "username", max_length=MAX_USERNAME)
        self.full_name = self._field(layout, "الاسم الكامل (اختياري)", "fullName", max_length=120)
        self.job_title = self._field(layout, "الوظيفة (اختياري)", "jobTitle", max_length=120)
        self.password = self._field(layout, "كلمة المرور", "password", secret=True)
        self.confirm = self._field(layout, "تأكيد كلمة المرور", "confirm", secret=True)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setMinimumHeight(24)
        self.error_label.setStyleSheet(f"color:{RED}; font-weight:800; background:transparent;")
        layout.addWidget(self.error_label)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.create_button = QPushButton("إنشاء المدير")
        self.create_button.setFixedHeight(44)
        self.create_button.setCursor(Qt.PointingHandCursor)
        self.create_button.setDefault(True)
        self.create_button.setStyleSheet(
            f"QPushButton {{ background:{GREEN}; color:#FFFFFF; border:none; border-radius:8px; "
            "font-size:16px; font-weight:900; }"
            f"QPushButton:hover {{ background:{GREEN_DARK}; }}"
            "QPushButton:disabled { background:#CBD5E1; }"
        )
        self.exit_button = QPushButton("خروج")
        self.exit_button.setFixedHeight(44)
        self.exit_button.setCursor(Qt.PointingHandCursor)
        self.exit_button.setAutoDefault(False)
        self.exit_button.setStyleSheet(
            f"QPushButton {{ background:#FFFFFF; color:#374151; border:1px solid {BORDER_INPUT}; "
            "border-radius:8px; font-size:15px; font-weight:800; }"
            "QPushButton:hover { background:#F3F4F6; }"
        )
        buttons.addWidget(self.create_button, 1)
        buttons.addWidget(self.exit_button, 1)
        layout.addLayout(buttons)

        chain = (self.username, self.full_name, self.job_title, self.password, self.confirm)
        for current, following in zip(chain, chain[1:]):
            current.returnPressed.connect(following.setFocus)
        self.confirm.returnPressed.connect(self.attempt_create)
        self.create_button.clicked.connect(self.attempt_create)
        self.exit_button.clicked.connect(self.reject)
        for field in chain:
            field.textEdited.connect(self._clear_error)
        self.username.setFocus()

    def _field(self, layout: QVBoxLayout, title: str, name: str, *, secret: bool = False,
               max_length: int = 0) -> QLineEdit:
        label = QLabel(title)
        label.setStyleSheet(f"color:{TEXT}; font-size:15px; font-weight:800; background:transparent;")
        layout.addWidget(label)
        field = QLineEdit()
        field.setObjectName(name)
        field.setPlaceholderText(title)
        if max_length:
            field.setMaxLength(max_length)
        if secret:
            field.setEchoMode(QLineEdit.Password)
        field.setFixedHeight(40)
        field.setStyleSheet(
            f"QLineEdit {{ background:#FFFFFF; border:1px solid {GREEN}; border-radius:8px; "
            f"padding:6px 12px; font-size:16px; font-weight:700; color:{TEXT}; }}"
            f"QLineEdit:focus {{ border:2px solid {GREEN_DARK}; }}"
        )
        layout.addWidget(field)
        return field

    def _clear_error(self) -> None:
        self.error_label.setText("")

    def _fail(self, text: str, field: QLineEdit) -> None:
        self.error_label.setText(text)
        field.setFocus()

    # ---- الإنشاء -----------------------------------------------------------
    def attempt_create(self) -> None:
        if not self.username.text().strip():
            self._fail("اكتب اسم المستخدم", self.username)
            return
        if not self.password.text():
            self._fail("اكتب كلمة المرور", self.password)
            return
        if self.confirm.text() != self.password.text():
            self.confirm.clear()
            self._fail("كلمة المرور وتأكيدها غير متطابقتين", self.confirm)
            return
        self.create_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.auth_service.create_first_admin(self.username.text(), self.password.text(),
                                                 self.full_name.text(), self.job_title.text())
        except BusinessError as exc:
            self.error_label.setText(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 — مشكلة اتصال: رسالة عربية بدل أن يتوقّف البرنامج
            profile = self.auth_service.db.profile
            self.error_label.setText(describe_db_error(exc, password=profile.db_password))
            return
        finally:
            QApplication.restoreOverrideCursor()
            self.create_button.setEnabled(True)
        self.created_username = self.username.text().strip()
        self.password.clear()
        self.confirm.clear()
        messages.info(self, DONE_TITLE, DONE_TEXT)
        self.accept()
