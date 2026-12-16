"""Custom widgets: drop zone, preview, controls."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QPixmap, QImage, QFont
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QSlider,
    QSpinBox,
    QComboBox,
    QCheckBox,
    QColorDialog,
    QTextEdit,
    QGroupBox,
    QFileDialog,
    QProgressBar,
    QFrame,
)

from core.converter import COLOR_CUSTOM, COLOR_MONO, COLOR_ORIGINAL
from utils.helpers import ascii_to_html


class DropZone(QLabel):
    """Area that accepts drag-and-drop of image/video files."""

    file_dropped = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumHeight(140)
        self.setStyleSheet(
            """
            DropZone {
                border: 2px dashed #555;
                border-radius: 12px;
                background-color: #1e1e1e;
                color: #aaa;
                font-size: 14px;
            }
            DropZone:hover {
                border-color: #0a84ff;
                background-color: #252525;
            }
            """
        )
        self.setText("Перетащите изображение или видео сюда\nили нажмите «Открыть файл»")
        self.setWordWrap(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(
                """
                DropZone {
                    border: 2px solid #0a84ff;
                    border-radius: 12px;
                    background-color: #1a2a3a;
                    color: #fff;
                    font-size: 14px;
                }
                """
            )
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setStyleSheet(
            """
            DropZone {
                border: 2px dashed #555;
                border-radius: 12px;
                background-color: #1e1e1e;
                color: #aaa;
                font-size: 14px;
            }
            DropZone:hover {
                border-color: #0a84ff;
                background-color: #252525;
            }
            """
        )

    def dropEvent(self, event: QDropEvent) -> None:
        self.dragLeaveEvent(event)
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.file_dropped.emit(path)


class ImagePreview(QLabel):
    """Shows a scaled pixmap preview of the source or result image."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 150)
        self.setStyleSheet(
            """
            ImagePreview {
                background-color: #111;
                border: 1px solid #333;
                border-radius: 6px;
            }
            """
        )
        self.setText("Превью")
        self._pixmap: Optional[QPixmap] = None

    def set_image(self, qimage: QImage) -> None:
        self._pixmap = QPixmap.fromImage(qimage)
        self._update_scaled()

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._update_scaled()

    def clear_preview(self) -> None:
        self._pixmap = None
        self.setText("Превью")
        self.setPixmap(QPixmap())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_scaled()

    def _update_scaled(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        scaled = self._pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)


class AsciiTextPreview(QTextEdit):
    """Monospace text area for ASCII art preview."""

    _STYLE = """
        AsciiTextPreview {
            background-color: #0a0a0a;
            color: rgb(%d, %d, %d);
            border: 1px solid #333;
            border-radius: 6px;
            padding: 6px;
        }
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setReadOnly(True)
        # ASCII-арт нельзя переносить по ширине окна — рисунок развалится
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        font = QFont("Courier New")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(8)
        self.setFont(font)
        self._apply_color((0, 255, 102))
        self.setPlaceholderText("Здесь появится ASCII-арт…")

    def _apply_color(self, fg) -> None:
        self.setStyleSheet(self._STYLE % tuple(fg))

    def set_ascii(self, ascii_str: str, colors=None, fg=(0, 255, 102)) -> None:
        """
        Show ASCII art.

        If ``colors`` (array rows×cols×3) is given, every character gets its
        own colour; otherwise the whole text is drawn in ``fg``.
        """
        if not ascii_str:
            self.clear()
            return
        if colors is None:
            self._apply_color(fg)
            self.setPlainText(ascii_str)
        else:
            self.setHtml(ascii_to_html(ascii_str, colors))


class ControlsPanel(QWidget):
    """Settings: width, charset, colour, invert, etc."""

    # Ширина / набор символов / инверсия: нужна повторная конвертация
    settings_changed = Signal()
    # Цвет: достаточно перерисовать уже готовый результат
    color_changed = Signal()

    COLOR_MODES = [
        ("Оригинал", COLOR_ORIGINAL),
        ("Чёрно-белый", COLOR_MONO),
        ("Свой цвет", COLOR_CUSTOM),
    ]

    CHARSETS = {
        "Стандартный": "@%#*+=-:. ",
        "Плотный": "$@B%8&WM#*oahkbdpqwmZO0QLCJUYXzcvunxrjft/\\|()1{}[]?-_+~<>i!lI;:,\"^`'. ",
        "Простой": "#@%=+*:-. ",
        "Блоки": "█▓▒░ ",
        "Точки": "●◉○•· ",
        "Минимальный": "# ",
    }

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._custom_color = (0, 255, 102)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        group = QGroupBox("Параметры")
        g_layout = QVBoxLayout(group)

        # Width
        w_row = QHBoxLayout()
        w_row.addWidget(QLabel("Ширина (символов):"))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(20, 300)
        self.width_spin.setValue(100)
        self.width_spin.setSingleStep(10)
        self.width_spin.valueChanged.connect(self._emit_changed)
        w_row.addWidget(self.width_spin)
        g_layout.addLayout(w_row)

        # Charset
        c_row = QHBoxLayout()
        c_row.addWidget(QLabel("Набор символов:"))
        self.charset_combo = QComboBox()
        for name in self.CHARSETS:
            self.charset_combo.addItem(name)
        self.charset_combo.currentIndexChanged.connect(self._emit_changed)
        c_row.addWidget(self.charset_combo)
        g_layout.addLayout(c_row)

        # Color mode
        col_row = QHBoxLayout()
        col_row.addWidget(QLabel("Цвет:"))
        self.color_combo = QComboBox()
        for title, _mode in self.COLOR_MODES:
            self.color_combo.addItem(title)
        self.color_combo.setCurrentIndex(self._mode_index(COLOR_CUSTOM))
        self.color_combo.currentIndexChanged.connect(self._emit_color_changed)
        col_row.addWidget(self.color_combo)

        self.color_btn = QPushButton()
        self.color_btn.setToolTip("Выбрать свой цвет")
        self.color_btn.clicked.connect(self._pick_color)
        col_row.addWidget(self.color_btn)
        g_layout.addLayout(col_row)
        self._update_color_button()

        # Invert
        self.invert_check = QCheckBox("Инвертировать яркость")
        self.invert_check.stateChanged.connect(self._emit_changed)
        g_layout.addWidget(self.invert_check)

        layout.addWidget(group)

    def _emit_changed(self) -> None:
        self.settings_changed.emit()

    def _emit_color_changed(self) -> None:
        self.color_changed.emit()

    def _mode_index(self, mode: str) -> int:
        return next(i for i, (_t, m) in enumerate(self.COLOR_MODES) if m == mode)

    def _pick_color(self) -> None:
        r, g, b = self._custom_color
        color = QColorDialog.getColor(QColor(r, g, b), self, "Цвет ASCII")
        if not color.isValid():  # диалог закрыт без выбора
            return
        self._custom_color = (color.red(), color.green(), color.blue())
        self._update_color_button()

        # Выбор цвета сразу включает режим «Свой цвет»
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentIndex(self._mode_index(COLOR_CUSTOM))
        self.color_combo.blockSignals(False)
        self.color_changed.emit()

    def _update_color_button(self) -> None:
        r, g, b = self._custom_color
        text_color = "#000000" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#ffffff"
        self.color_btn.setText("#%02x%02x%02x" % (r, g, b))
        self.color_btn.setStyleSheet(
            "QPushButton { background-color: rgb(%d, %d, %d); color: %s;"
            " border: 1px solid #666; border-radius: 6px;"
            " padding: 4px 12px; min-width: 70px; }"
            "QPushButton:hover { border-color: #0a84ff; }" % (r, g, b, text_color)
        )

    def get_width(self) -> int:
        return self.width_spin.value()

    def get_chars(self) -> str:
        name = self.charset_combo.currentText()
        return self.CHARSETS.get(name, "@%#*+=-:. ")

    def get_invert(self) -> bool:
        return self.invert_check.isChecked()

    def get_color_mode(self) -> str:
        return self.COLOR_MODES[self.color_combo.currentIndex()][1]

    def get_custom_color(self) -> tuple[int, int, int]:
        return self._custom_color
