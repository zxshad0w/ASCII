"""Main application window."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QImage, QPixmap, QAction, QFont, QIcon, QPainter, QColor
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QFileDialog,
    QMessageBox,
    QSplitter,
    QProgressBar,
    QStatusBar,
    QToolBar,
    QTabWidget,
    QApplication,
)

from core.converter import (
    image_to_ascii_with_colors,
    image_to_ascii_image,
    ascii_string_to_image,
    resolve_color_style,
    DEFAULT_CHARS,
)
from core.video_converter import process_video_to_ascii, get_video_info
from utils.helpers import (
    is_image_file,
    is_video_file,
    save_ascii_text,
    save_ascii_image,
    get_supported_image_extensions,
    get_supported_video_extensions,
)
from .widgets import DropZone, ImagePreview, AsciiTextPreview, ControlsPanel


class ConvertWorker(QThread):
    """Background worker for image conversion."""

    finished = Signal(str, object)  # ascii_str, colors (ndarray rows×cols×3)
    error = Signal(str)

    def __init__(
        self,
        path: str,
        width: int,
        chars: str,
        invert: bool,
        parent=None,
    ):
        super().__init__(parent)
        self.path = path
        self.width = width
        self.chars = chars
        self.invert = invert

    def run(self) -> None:
        try:
            ascii_str, colors = image_to_ascii_with_colors(
                self.path, self.width, self.chars, self.invert
            )
            self.finished.emit(ascii_str, colors)
        except Exception as e:
            self.error.emit(str(e))


class VideoWorker(QThread):
    """Background worker for video conversion."""

    progress = Signal(int, int)
    finished = Signal(str)
    error = Signal(str)

    def __init__(
        self,
        path: str,
        output: str,
        width: int,
        chars: str,
        invert: bool,
        color_mode: str,
        custom_color,
        parent=None,
    ):
        super().__init__(parent)
        self.path = path
        self.output = output
        self.width = width
        self.chars = chars
        self.invert = invert
        self.color_mode = color_mode
        self.custom_color = custom_color

    def run(self) -> None:
        try:
            process_video_to_ascii(
                self.path,
                self.output,
                width=self.width,
                chars=self.chars,
                invert=self.invert,
                font_size=9,
                color_mode=self.color_mode,
                custom_color=self.custom_color,
                progress_callback=lambda c, t: self.progress.emit(c, t),
            )
            self.finished.emit(self.output)
        except Exception as e:
            self.error.emit(str(e))


class VideoPreviewWorker(QThread):
    """Fast first-frame preview; does not create or save a video."""
    preview_ready = Signal(str, object)
    error = Signal(str)

    def __init__(self, path, width, chars, invert, parent=None):
        super().__init__(parent)
        self.path, self.width, self.chars, self.invert = path, width, chars, invert

    def run(self):
        try:
            import cv2
            from PIL import Image
            cap = cv2.VideoCapture(self.path)
            try:
                ok, frame = cap.read()
            finally:
                cap.release()
            if not ok:
                raise ValueError("Не удалось прочитать первый кадр видео")
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            from core.converter import convert_image_object
            ascii_str, colors = convert_image_object(
                Image.fromarray(rgb), self.width, self.chars, self.invert,
                with_colors=True
            )
            self.preview_ready.emit(ascii_str, colors)
        except Exception as exc:
            self.error.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ASCII Converter")
        self.resize(1100, 720)
        self.setMinimumSize(800, 500)

        self._current_path: Optional[str] = None
        self._current_ascii: Optional[str] = None
        self._current_colors = None  # цвета символов исходника (rows×cols×3)
        self._is_video: bool = False
        self._worker: Optional[QThread] = None
        self._preview_worker: Optional[QThread] = None

        self._build_ui()
        self._apply_dark_style()
        self._set_app_icon()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Compact brand header
        header = QHBoxLayout()
        brand_icon = QLabel("✳")
        brand_icon.setObjectName("brandIcon")
        brand_icon.setFixedSize(38, 38)
        brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_name = QLabel("ASCII <span style='color:#9aa8ff'>STUDIO</span>")
        brand_name.setObjectName("brandName")
        header.addWidget(brand_icon)
        header.addWidget(brand_name)
        header.addStretch()
        header.addWidget(QLabel("IMAGE  •  VIDEO  •  TEXT"))
        root.addLayout(header)

        # Top: drop zone + open button
        top_row = QHBoxLayout()
        self.drop_zone = DropZone()
        self.drop_zone.file_dropped.connect(self.load_file)
        top_row.addWidget(self.drop_zone, stretch=1)

        btn_col = QVBoxLayout()
        self.open_btn = QPushButton("Открыть файл…")
        self.open_btn.clicked.connect(self._on_open)
        self.open_btn.setMinimumHeight(40)
        btn_col.addWidget(self.open_btn)

        self.convert_btn = QPushButton("Конвертировать")
        self.convert_btn.clicked.connect(self._on_convert)
        self.convert_btn.setEnabled(False)
        self.convert_btn.setMinimumHeight(40)
        self.convert_btn.setStyleSheet(
            "QPushButton { background-color: #7c8cff; color: white; font-weight: bold; }"
            "QPushButton:disabled { background-color: #333; color: #777; }"
        )
        btn_col.addWidget(self.convert_btn)

        self.save_txt_btn = QPushButton("Сохранить .txt")
        self.save_txt_btn.clicked.connect(self._on_save_txt)
        self.save_txt_btn.setEnabled(False)
        btn_col.addWidget(self.save_txt_btn)

        self.save_img_btn = QPushButton("Сохранить .png")
        self.save_img_btn.clicked.connect(self._on_save_img)
        self.save_img_btn.setEnabled(False)
        btn_col.addWidget(self.save_img_btn)

        self.copy_tg_btn = QPushButton("Копировать для TG")
        self.copy_tg_btn.setEnabled(False)
        self.copy_tg_btn.clicked.connect(self._copy_telegram)
        btn_col.addWidget(self.copy_tg_btn)

        btn_col.addStretch()
        top_row.addLayout(btn_col)
        root.addLayout(top_row)

        # Controls
        self.controls = ControlsPanel()
        self.controls.settings_changed.connect(self._on_settings_changed)
        self.controls.color_changed.connect(self._on_color_changed)
        root.addWidget(self.controls)

        # Progress
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setTextVisible(True)
        root.addWidget(self.progress)

        # Splitter: source preview | ASCII preview
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(0, 0, 0, 0)
        left_l.addWidget(QLabel("Исходник"))
        self.source_preview = ImagePreview()
        left_l.addWidget(self.source_preview)
        splitter.addWidget(left)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.ascii_text = AsciiTextPreview()
        self.tabs.addTab(self.ascii_text, "ASCII-текст")
        self.telegram_text = AsciiTextPreview()
        self.telegram_text.setPlaceholderText("Компактный ASCII для Telegram появится здесь…")
        self.tabs.addTab(self.telegram_text, "Telegram")

        self.result_preview = ImagePreview()
        self.tabs.addTab(self.result_preview, "Изображение")
        right_l.addWidget(self.tabs)
        splitter.addWidget(right)

        splitter.setSizes([400, 600])
        root.addWidget(splitter, stretch=1)

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("Готов. Откройте изображение или видео.")

        # Toolbar
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        act_open = QAction("Открыть", self)
        act_open.triggered.connect(self._on_open)
        tb.addAction(act_open)

    def _apply_dark_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background-color: #11131b;
                color: #e0e0e0;
            }
            QGroupBox {
                border: 1px solid #343b50;
                border-radius: 6px;
                margin-top: 8px;
                padding-top: 12px;
                font-weight: bold;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            QPushButton {
                background-color: #202433;
                border: 1px solid #343b50;
                border-radius: 6px;
                padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #3a3a3a;
                border-color: #7c8cff;
            }
            QPushButton:pressed {
                background-color: #7c8cff;
            }
            QSpinBox, QComboBox {
                background-color: #202433;
                border: 1px solid #343b50;
                border-radius: 4px;
                padding: 4px;
            }
            QTabWidget::pane {
                border: 1px solid #333;
            }
            QTabBar::tab {
                background: #202433;
                padding: 6px 14px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }
            QTabBar::tab:selected {
                background: #7c8cff;
                color: white;
            }
            QProgressBar {
                border: 1px solid #343b50;
                border-radius: 4px;
                text-align: center;
                background: #222;
            }
            QProgressBar::chunk {
                background-color: #7c8cff;
            }
            QStatusBar { background: #0d1018; color: #9aa3bb; padding: 4px; }
            QLabel#brandIcon { background: #7c8cff; color: white; border-radius: 10px; font-size: 24px; font-weight: bold; }
            QLabel#brandName { font-size: 18px; font-weight: 800; letter-spacing: 1px; }
            QTabBar::tab { padding: 9px 18px; margin-right: 3px; }
            QPushButton { padding: 8px 14px; min-height: 20px; }
            QProgressBar { min-height: 12px; }
            QToolBar { border: none; spacing: 8px; padding: 4px; }
            """
        )

    def _set_app_icon(self) -> None:
        pix = QPixmap(64, 64)
        pix.fill(QColor("#7c8cff"))
        painter = QPainter(pix)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", 30, QFont.Weight.Bold))
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "#")
        painter.end()
        self.setWindowIcon(QIcon(pix))

    def _on_open(self) -> None:
        img_ext = " ".join(f"*{e}" for e in sorted(get_supported_image_extensions()))
        vid_ext = " ".join(f"*{e}" for e in sorted(get_supported_video_extensions()))
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть файл",
            "",
            f"Медиа ({img_ext} {vid_ext});;Изображения ({img_ext});;Видео ({vid_ext});;Все файлы (*)",
        )
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> None:
        path = str(Path(path).resolve())
        if not Path(path).is_file():
            QMessageBox.warning(self, "Ошибка", f"Файл не найден:\n{path}")
            return

        if is_image_file(path):
            self._load_image(path)
        elif is_video_file(path):
            self._load_video(path)
        else:
            QMessageBox.warning(
                self,
                "Неподдерживаемый формат",
                "Поддерживаются изображения (PNG, JPG, …) и видео (MP4, AVI, …).",
            )

    def _load_image(self, path: str) -> None:
        self._current_path = path
        self._is_video = False
        self._current_ascii = None
        self._current_colors = None
        self.save_txt_btn.setEnabled(False)
        self.save_img_btn.setEnabled(False)
        self.convert_btn.setEnabled(True)
        self.drop_zone.setText(Path(path).name)

        # Source preview
        pix = QPixmap(path)
        if not pix.isNull():
            self.source_preview.set_pixmap(pix)
        self.status.showMessage(f"Изображение: {path}")
        # Auto-convert
        self._on_convert()

    def _load_video(self, path: str) -> None:
        self._current_path = path
        self._is_video = True
        self._current_ascii = None
        self._current_colors = None
        self.save_txt_btn.setEnabled(False)
        self.save_img_btn.setEnabled(False)
        self.convert_btn.setEnabled(True)
        self.drop_zone.setText(Path(path).name + " (видео)")

        try:
            info = get_video_info(path)
            self.status.showMessage(
                f"Видео: {path} | "
                f"{info['width']}x{info['height']} | "
                f"{info['fps']:.1f} fps | "
                f"{info['frame_count']} кадров | "
                f"{info['duration_sec']:.1f} с"
            )
        except Exception as e:
            self.status.showMessage(f"Видео: {path} ({e})")

        # Try to show first frame as preview
        try:
            import cv2
            from PIL import Image
            import numpy as np

            cap = cv2.VideoCapture(path)
            ret, frame = cap.read()
            cap.release()
            if ret:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, ch = rgb.shape
                qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
                self.source_preview.set_image(qimg)
        except Exception:
            self.source_preview.clear_preview()

        # Preview the converted first frame immediately, before asking for an output path.
        self._start_video_preview()

    def _start_video_preview(self) -> None:
        if not self._current_path or not self._is_video:
            return
        if self._preview_worker and self._preview_worker.isRunning():
            return
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.showMessage("Подготавливаем предпросмотр первого кадра…")
        self._preview_worker = VideoPreviewWorker(
            self._current_path, self.controls.get_width(),
            self.controls.get_chars(), self.controls.get_invert(), parent=self
        )
        self._preview_worker.preview_ready.connect(self._on_video_preview_done)
        self._preview_worker.error.connect(self._on_error)
        self._preview_worker.start()

    @Slot(str, object)
    def _on_video_preview_done(self, ascii_str, colors) -> None:
        self._current_ascii, self._current_colors = ascii_str, colors
        self._render_result()
        self.progress.setVisible(False)
        self.convert_btn.setEnabled(True)
        self.copy_tg_btn.setEnabled(True)
        self.status.showMessage("Предпросмотр готов. Нажмите «Конвертировать», чтобы сохранить MP4.")

    def _on_settings_changed(self) -> None:
        # Re-convert only for images when settings change
        if self._current_path and not self._is_video and self.convert_btn.isEnabled():
            self._on_convert()
        elif self._current_path and self._is_video:
            self._start_video_preview()

    def _on_convert(self) -> None:
        if not self._current_path:
            return

        if self._worker and self._worker.isRunning():
            return

        width = self.controls.get_width()
        chars = self.controls.get_chars()
        invert = self.controls.get_invert()

        if self._is_video:
            self._convert_video(
                width,
                chars,
                invert,
                self.controls.get_color_mode(),
                self.controls.get_custom_color(),
            )
        else:
            self._convert_image(width, chars, invert)

    def _convert_image(self, width: int, chars: str, invert: bool) -> None:
        self.convert_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)  # indeterminate
        self.status.showMessage("Конвертация изображения…")

        self._worker = ConvertWorker(
            self._current_path, width, chars, invert, parent=self
        )
        self._worker.finished.connect(self._on_image_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _convert_video(
        self,
        width: int,
        chars: str,
        invert: bool,
        color_mode: str,
        custom_color,
    ) -> None:
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить ASCII-видео",
            str(Path(self._current_path).with_suffix(".ascii.mp4")),
            "MP4 (*.mp4)",
        )
        if not out_path:
            return

        self.convert_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status.showMessage("Конвертация видео… это может занять время")

        self._worker = VideoWorker(
            self._current_path,
            out_path,
            width,
            chars,
            invert,
            color_mode,
            custom_color,
            parent=self,
        )
        self._worker.progress.connect(self._on_video_progress)
        self._worker.finished.connect(self._on_video_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    @Slot(str, object)
    def _on_image_done(self, ascii_str: str, colors) -> None:
        self._current_ascii = ascii_str
        self._current_colors = colors
        self._render_result()

        self.save_txt_btn.setEnabled(True)
        self.save_img_btn.setEnabled(True)
        self.copy_tg_btn.setEnabled(True)
        self.convert_btn.setEnabled(True)
        self.progress.setVisible(False)
        lines = ascii_str.count("\n") + 1
        cols = max(len(l) for l in ascii_str.splitlines()) if ascii_str else 0
        self.status.showMessage(f"Готово: {cols}×{lines} символов")

    def _on_color_changed(self) -> None:
        # Для видео цвет применяется при конвертации; у изображения
        # достаточно перерисовать готовый результат.
        if self._current_ascii and not self._is_video:
            self._render_result()

    def _render_result(self) -> None:
        """Draw text and image previews using the current colour settings."""
        if not self._current_ascii:
            return

        colors, fg = resolve_color_style(
            self.controls.get_color_mode(),
            self.controls.get_custom_color(),
            self._current_colors,
        )
        self.ascii_text.set_ascii(self._current_ascii, colors=colors, fg=fg)

        pil_img = ascii_string_to_image(
            self._current_ascii, font_size=10, fg_color=fg, colors=colors
        )
        # PIL -> QImage
        data = pil_img.convert("RGB").tobytes("raw", "RGB")
        qimg = QImage(
            data,
            pil_img.width,
            pil_img.height,
            pil_img.width * 3,
            QImage.Format.Format_RGB888,
        ).copy()
        self.result_preview.set_image(qimg)
        self._update_telegram_preview()

    def _update_telegram_preview(self) -> None:
        if not self._current_ascii:
            return
        compact = self._compact_ascii(self._current_ascii)
        self.telegram_text.set_ascii(compact, colors=None, fg=(190, 198, 255))
        self.copy_tg_btn.setEnabled(bool(compact))

    @staticmethod
    def _compact_ascii(source: str) -> str:
        if not source:
            return ""
        lines = source.splitlines()
        step = max(1, (max(map(len, lines)) + 41) // 42)
        row_step = max(1, (len(lines) + 35) // 36)
        return "\\n".join(line[::step][:42] for line in lines[::row_step])

    def _copy_telegram(self) -> None:
        text = self.telegram_text.toPlainText()
        if text.strip():
            QApplication.clipboard().setText(text)
            self.status.showMessage("Компактный ASCII скопирован — можно вставлять в Telegram.")

    @Slot(int, int)
    def _on_video_progress(self, current: int, total: int) -> None:
        if total > 0:
            pct = int(current / total * 100)
            self.progress.setValue(pct)
            self.status.showMessage(f"Кадр {current}/{total} ({pct}%)")

    @Slot(str)
    def _on_video_done(self, output_path: str) -> None:
        self.convert_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.status.showMessage(f"Видео сохранено: {output_path}")
        QMessageBox.information(
            self,
            "Готово",
            f"ASCII-видео успешно сохранено:\n{output_path}",
        )

    @Slot(str)
    def _on_error(self, msg: str) -> None:
        self.convert_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.status.showMessage("Ошибка")
        QMessageBox.critical(self, "Ошибка конвертации", msg)

    def _on_save_txt(self) -> None:
        if not self._current_ascii:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить как текст",
            "ascii_art.txt",
            "Текстовые файлы (*.txt);;Все файлы (*)",
        )
        if path:
            try:
                save_ascii_text(self._current_ascii, path)
                self.status.showMessage(f"Сохранено: {path}")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", str(e))

    def _on_save_img(self) -> None:
        if not self._current_ascii:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить как изображение",
            "ascii_art.png",
            "PNG (*.png);;JPEG (*.jpg);;Все файлы (*)",
        )
        if path:
            try:
                colors, fg = resolve_color_style(
                    self.controls.get_color_mode(),
                    self.controls.get_custom_color(),
                    self._current_colors,
                )
                img = ascii_string_to_image(
                    self._current_ascii, font_size=12, fg_color=fg, colors=colors
                )
                save_ascii_image(img, path)
                self.status.showMessage(f"Сохранено: {path}")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", str(e))
