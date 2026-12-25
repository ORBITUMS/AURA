import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import time

from PyQt6.QtCore import (
    Qt,
    QThread,
    pyqtSignal,
    QPoint,
    QPropertyAnimation,
    QEasingCurve,
    QTimer,
    QSize,
    QRectF,
)
from PyQt6.QtGui import (
    QPixmap,
    QImage,
    QAction,
    QActionGroup,
    QIcon,
    QPainter,
    QPen,
    QColor,
    QPainterPath,
)
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QMenu,
    QGraphicsOpacityEffect,
    QSizePolicy,
)

from config import (
    CHAT_URL_FILE,
    HEADLESS,
    LIVE_INTERVAL_MS,
    LIVE_MAX_CHECKS,
    SPRITES_DIR,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)
from core.deepseek_client import DeepSeekClient
from core.settings import load_settings
from core.tts import VoiceEngine


def _trim_bottom_alpha(pixmap: QPixmap) -> QPixmap:
    """Убирает пустую прозрачную полосу внизу PNG, чтобы тян сидела ровно на поле ввода."""
    img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = img.width(), img.height()
    bottom = h - 1
    while bottom > 0:
        has_pixel = False
        for x in range(0, w, 2):
            if img.pixelColor(x, bottom).alpha() > 12:
                has_pixel = True
                break
        if has_pixel:
            break
        bottom -= 1
    if bottom < h - 1:
        return pixmap.copy(0, 0, w, bottom + 1)
    return pixmap


def _make_eye_icon() -> QIcon:
    """Рисует аккуратную монохромную иконку глазика в стиле macOS."""
    pix = QPixmap(24, 24)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor("#E5E5EA"), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    path = QPainterPath()
    path.moveTo(2.5, 12.0)
    path.quadTo(12.0, 4.2, 21.5, 12.0)
    path.quadTo(12.0, 19.8, 2.5, 12.0)
    p.drawPath(path)

    p.drawEllipse(QRectF(9.0, 9.0, 6.0, 6.0))
    p.end()
    return QIcon(pix)


def _is_image_blank(pixmap: QPixmap) -> bool:
    """Проверяет, не вернул ли Wayland пустой чёрный кадр."""
    if pixmap.isNull() or pixmap.width() < 10 or pixmap.height() < 10:
        return True
    img = pixmap.toImage()
    w, h = img.width(), img.height()
    for fx in (0.2, 0.5, 0.8):
        for fy in (0.2, 0.5, 0.8):
            c = img.pixelColor(int(w * fx), int(h * fy))
            if c.red() > 5 or c.green() > 5 or c.blue() > 5:
                return False
    return True


class BrainWorker(QThread):
    reply_ready = pyqtSignal(str, str)
    status_changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._tts = VoiceEngine()
        self._client: DeepSeekClient | None = None
        self._busy = True  # True пока идёт стартовая инициализация

    def is_busy(self) -> bool:
        return self._busy or not self._queue.empty()

    def ask(self, text: str) -> None:
        self._queue.put(("ask", text))

    def ask_with_screen(self, text: str, image_path: str) -> None:
        self._queue.put(("ask_screen", (text, image_path)))

    def live_check(self, image_path: str) -> None:
        self._queue.put(("live_check", image_path))

    def reset_memory(self) -> None:
        self._queue.put(("reset", None))

    def open_telegram(self) -> None:
        self._queue.put(("open_tg", None))

    def set_tg_enabled(self, enabled: bool) -> None:
        self._queue.put(("set_tg_enabled", enabled))

    def set_tg_auto(self, enabled: bool) -> None:
        self._queue.put(("set_tg_auto", enabled))

    def set_show_browser(self, show: bool) -> None:
        self._queue.put(("set_show_browser", show))

    def set_muted(self, muted: bool) -> None:
        self._tts.set_muted(muted)

    def set_voice_preset(self, preset_key: str) -> None:
        self._tts.set_preset(preset_key)
        self._tts.speak("Приветик! Вот так звучит этот голос.")

    def get_voice_presets(self) -> list[tuple[str, str]]:
        return self._tts.get_presets()

    def stop(self) -> None:
        self._tts.stop()
        if self._client:
            self._client.abort()
        self._queue.put(("stop", None))

    def run(self) -> None:
        self._client = DeepSeekClient()
        try:
            self._busy = True
            self.status_changed.emit("Подключаюсь...")
            emotion, greeting = self._client.start()
            if self._client._aborted:
                return
            self.reply_ready.emit(emotion, greeting)
            self._tts.speak(greeting, emotion)
            self._busy = False

            while True:
                cmd, payload = self._queue.get()
                if cmd == "stop" or self._client._aborted:
                    break
                self._busy = True
                try:
                    if cmd == "reset":
                        self.status_changed.emit("Стираю память...")
                        emotion, reply = self._client.reset_memory()
                        if self._client._aborted:
                            break
                        self.reply_ready.emit(emotion, reply)
                        self._tts.speak(reply, emotion)
                    elif cmd == "ask" and isinstance(payload, str):
                        self.status_changed.emit("Печатает...")
                        emotion, reply = self._client.send_message(payload)
                        if self._client._aborted:
                            break
                        self.reply_ready.emit(emotion, reply)
                        self._tts.speak(reply, emotion)
                    elif cmd == "ask_screen" and isinstance(payload, tuple):
                        text, img_path = payload
                        self.status_changed.emit("Смотрит экран...")
                        emotion, reply = self._client.send_message(text, image_path=img_path)
                        if self._client._aborted:
                            break
                        self.reply_ready.emit(emotion, reply)
                        self._tts.speak(reply, emotion)
                    elif cmd == "live_check" and isinstance(payload, str):
                        emotion, reply = self._client.send_live_check(payload)
                        if self._client._aborted:
                            break
                        if emotion != "skip" and reply:
                            self.reply_ready.emit(emotion, reply)
                            self._tts.speak(reply, emotion)
                        else:
                            print("[Live] Ничего нового — молчит.")
                    elif cmd == "open_tg":
                        self._client.open_telegram()
                        self.status_changed.emit("Открыла Telegram Web в браузере.")
                    elif cmd == "set_tg_enabled":
                        self._client.set_tg_enabled(bool(payload))
                    elif cmd == "set_tg_auto":
                        self._client.set_tg_auto(bool(payload))
                    elif cmd == "set_show_browser":
                        show = bool(payload)
                        self.status_changed.emit("Переключаю браузер...")
                        self._client.set_headless(not show)
                        self.status_changed.emit(
                            "Браузер открыт." if show else "Браузер скрыт в фон."
                        )
                except Exception as e:
                    if not self._client._aborted:
                        if cmd == "live_check":
                            print(f"[Live] Ошибка проверки: {e}")
                        else:
                            self.reply_ready.emit("angry", f"Сбой: {e}")
                finally:
                    self._busy = False
        except Exception as e:
            if not (self._client and self._client._aborted):
                self.reply_ready.emit("angry", f"Ошибка: {e}")
        finally:
            self._busy = False
            try:
                self._client.close()
            except Exception:
                pass


class WaifuOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self._drag_pos: QPoint | None = None
        self._sprites: dict[str, QPixmap] = {}
        self._voice_muted = False
        self._current_preset = "raw"
        self._tg_enabled = True
        self._tg_auto = False
        self._show_browser = False
        self._live_active = False
        self._live_checks_done = 0
        self._exiting = False

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(LIVE_INTERVAL_MS)
        self._live_timer.timeout.connect(self._on_live_tick)

        self._load_sprites()
        self._init_ui()
        self._init_worker()

    def _load_sprites(self) -> None:
        for png in SPRITES_DIR.glob("*.png"):
            pix = QPixmap(str(png))
            if png.stem != "heart":
                pix = _trim_bottom_alpha(pix)
            self._sprites[png.stem] = pix

    def _init_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(WINDOW_WIDTH)
        self.setMinimumHeight(WINDOW_HEIGHT)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0)

        # 1. НАД НЕЙ: её реплика
        self.bot_bubble = QLabel("Загружаюсь...")
        self.bot_bubble.setWordWrap(True)
        self.bot_bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bot_bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.bot_bubble.setStyleSheet(
            """
            QLabel {
                background-color: rgba(28, 28, 30, 215);
                color: #F5F5F7;
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 16px;
                padding: 9px 14px;
                font-size: 13px;
                font-family: -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif;
            }
            """
        )
        layout.addWidget(self.bot_bubble)
        layout.addSpacing(8)

        # 2. В ЦЕНТРЕ: сама тян — прижата вплотную к полю ввода (0 px)
        self.sprite_label = QLabel()
        self.sprite_label.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom
        )
        self.sprite_label.setFixedHeight(300)
        self.sprite_label.setContentsMargins(0, 0, 0, 0)
        self.sprite_label.setStyleSheet("background: transparent; margin: 0px; padding: 0px;")
        layout.addWidget(self.sprite_label)
        self.set_emotion("neutral")

        # 3. ПОД НЕЙ: поле ввода + кнопка глазика справа
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(6)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Написать ей...")
        self.input_box.setStyleSheet(
            """
            QLineEdit {
                background-color: rgba(28, 28, 30, 225);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 16px;
                padding: 8px 14px;
                font-size: 13px;
                font-family: -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif;
            }
            QLineEdit:focus {
                border: 1px solid rgba(255, 255, 255, 110);
                background-color: rgba(38, 38, 42, 240);
            }
            """
        )
        self.input_box.returnPressed.connect(self._on_send)
        input_row.addWidget(self.input_box, stretch=1)

        self.eye_btn = QPushButton()
        self.eye_btn.setIcon(_make_eye_icon())
        self.eye_btn.setIconSize(QSize(18, 18))
        self.eye_btn.setFixedSize(36, 36)
        self.eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_btn.setToolTip("Показать ей текущий экран")
        self.eye_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(28, 28, 30, 225);
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 16px;
            }
            QPushButton:hover {
                background-color: rgba(48, 48, 52, 240);
                border: 1px solid rgba(255, 255, 255, 95);
            }
            QPushButton:pressed {
                background-color: rgba(65, 65, 70, 245);
            }
            """
        )
        self.eye_btn.clicked.connect(self._on_send_screen)
        input_row.addWidget(self.eye_btn)

        layout.addLayout(input_row)
        layout.addSpacing(6)

        # 4. ПОД ПОЛЕМ ВВОДА: твоё последнее сообщение (на всю ширину)
        self.user_bubble = QLabel("")
        self.user_bubble.setWordWrap(True)
        self.user_bubble.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.user_bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.user_bubble.setStyleSheet(
            """
            QLabel {
                background-color: rgba(58, 58, 62, 205);
                color: #D1D1D6;
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 14px;
                padding: 7px 14px;
                font-size: 12px;
                font-family: -apple-system, 'SF Pro Text', 'Inter', 'Ubuntu', sans-serif;
            }
            """
        )
        self.user_bubble.hide()
        layout.addWidget(self.user_bubble)
        layout.addStretch()

        # Сердечко поверх спрайта
        self.heart_label = QLabel(self)
        if "heart" in self._sprites:
            self.heart_label.setPixmap(
                self._sprites["heart"].scaled(
                    60, 60, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        else:
            self.heart_label.setText("❤️")
            self.heart_label.setStyleSheet("font-size: 38px; background: transparent;")
        self.heart_label.resize(60, 60)
        self.heart_label.hide()

        self._heart_opacity = QGraphicsOpacityEffect(self.heart_label)
        self.heart_label.setGraphicsEffect(self._heart_opacity)

    def _init_worker(self) -> None:
        self.worker = BrainWorker()
        self._current_preset = self.worker._tts.preset
        self._voice_muted = self.worker._tts.muted

        settings = load_settings()
        is_first_run = not CHAT_URL_FILE.exists() and "show_browser" not in settings
        self._tg_enabled = bool(settings.get("tg_enabled", True))
        self._tg_auto = bool(settings.get("tg_auto", False))
        self._show_browser = True if is_first_run else bool(settings.get("show_browser", not HEADLESS))

        self.worker.status_changed.connect(self._set_bot_text)
        self.worker.reply_ready.connect(self._on_reply)
        self.worker.start()

    def _set_bot_text(self, text: str) -> None:
        self.bot_bubble.setText(text)
        self.bot_bubble.adjustSize()
        self.adjustSize()

    def _capture_current_screen(self) -> Path | None:
        """Фоткает именно тот монитор, на котором сейчас находится окно оверлея."""
        out_path = Path(tempfile.gettempdir()) / "tyan_screen.jpg"
        raw_png = Path(tempfile.gettempdir()) / "tyan_screen_full.png"

        screen = (
            QApplication.screenAt(self.frameGeometry().center())
            or self.screen()
            or QApplication.primaryScreen()
        )
        if not screen:
            return None

        is_wayland = os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

        self.hide()
        QApplication.processEvents()
        time.sleep(0.15)

        try:
            pix = QPixmap()

            if not is_wayland:
                pix = screen.grabWindow(0)

            if _is_image_blank(pix):
                if raw_png.exists():
                    raw_png.unlink()

                if shutil.which("gnome-screenshot"):
                    subprocess.run(["gnome-screenshot", "-f", str(raw_png)], check=False)
                elif shutil.which("spectacle"):
                    subprocess.run(["spectacle", "-b", "-n", "-o", str(raw_png)], check=False)
                elif shutil.which("grim"):
                    subprocess.run(["grim", str(raw_png)], check=False)

                if raw_png.exists():
                    full_pix = QPixmap(str(raw_png))
                    if not full_pix.isNull():
                        screens = QApplication.screens()
                        if len(screens) <= 1:
                            pix = full_pix
                        else:
                            min_x = min(s.geometry().x() for s in screens)
                            min_y = min(s.geometry().y() for s in screens)
                            geo = screen.geometry()
                            dpr = screen.devicePixelRatio()
                            x = int((geo.x() - min_x) * dpr)
                            y = int((geo.y() - min_y) * dpr)
                            w = int(geo.width() * dpr)
                            h = int(geo.height() * dpr)
                            pix = full_pix.copy(x, y, w, h)

            if not _is_image_blank(pix):
                pix.save(str(out_path), "JPG", 85)
                return out_path
        finally:
            self.show()

        return None

    def set_emotion(self, emotion: str) -> None:
        pix = (
            self._sprites.get(emotion)
            or self._sprites.get("neutral")
            or self._sprites.get("happy")
        )
        if pix:
            scaled = pix.scaled(
                285, 300, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self.sprite_label.setPixmap(scaled)

    def show_heart(self) -> None:
        start_x = self.width() // 2 + 45
        start_y = self.sprite_label.y() + 60
        self.heart_label.move(start_x, start_y)
        self._heart_opacity.setOpacity(1.0)
        self.heart_label.show()

        self._pos_anim = QPropertyAnimation(self.heart_label, b"pos")
        self._pos_anim.setDuration(1100)
        self._pos_anim.setStartValue(QPoint(start_x, start_y))
        self._pos_anim.setEndValue(QPoint(start_x + 15, start_y - 90))
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_anim = QPropertyAnimation(self._heart_opacity, b"opacity")
        self._fade_anim.setDuration(1100)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)

        self._pos_anim.start()
        self._fade_anim.start()
        QTimer.singleShot(1150, self.heart_label.hide)

    def _toggle_voice(self) -> None:
        self._voice_muted = not self._voice_muted
        self.worker.set_muted(self._voice_muted)

    def _toggle_tg_enabled(self, checked: bool) -> None:
        self._tg_enabled = checked
        self.worker.set_tg_enabled(checked)

    def _toggle_tg_auto(self, checked: bool) -> None:
        self._tg_auto = checked
        self.worker.set_tg_auto(checked)

    def _toggle_show_browser(self, checked: bool) -> None:
        self._show_browser = checked
        self.worker.set_show_browser(checked)

    def _toggle_live_mode(self, checked: bool) -> None:
        self._live_active = checked
        if checked:
            self._live_checks_done = 0
            self._live_timer.start()
            print(f"[Live] Включён режим «Живая»: {LIVE_MAX_CHECKS} проверок каждые {LIVE_INTERVAL_MS // 1000} сек.")
            self._set_bot_text("Окей, побуду «живой» пару минут — буду посматривать на экран!")
        else:
            self._live_timer.stop()
            print("[Live] Режим «Живая» выключен вручную.")

    def _on_live_tick(self) -> None:
        if not self._live_active or self._exiting:
            self._live_timer.stop()
            return

        # Не мешаем, если тян сейчас занята другим ответом или пользователь двигает окно
        if self.worker.is_busy() or self._drag_pos is not None:
            print("[Live] Пропуск тика (занята или окно перетаскивается).")
            return

        self._live_checks_done += 1
        print(f"[Live] Проверка экрана {self._live_checks_done}/{LIVE_MAX_CHECKS}...")

        img_path = self._capture_current_screen()
        if img_path:
            self.worker.live_check(str(img_path))

        if self._live_checks_done >= LIVE_MAX_CHECKS:
            self._live_active = False
            self._live_timer.stop()
            print(f"[Live] Все {LIVE_MAX_CHECKS} проверок выполнены — режим автоматически выключен.")

    def _select_preset(self, preset_key: str) -> None:
        self._current_preset = preset_key
        self.worker.set_voice_preset(preset_key)

    def _on_reset_memory(self) -> None:
        self.user_bubble.clear()
        self.user_bubble.hide()
        self.set_emotion("neutral")
        self.adjustSize()
        self.worker.reset_memory()

    def _on_send(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.user_bubble.setText(text)
        self.user_bubble.show()
        self.user_bubble.adjustSize()
        self.adjustSize()
        self.worker.ask(text)

    def _on_send_screen(self) -> None:
        user_text = self.input_box.text().strip()
        self.input_box.clear()

        img_path = self._capture_current_screen()
        if not img_path:
            self._set_bot_text("Не получилось сделать скриншот экрана...")
            return

        prompt = user_text or "Посмотри, что у меня сейчас на экране, и прокомментируй."
        bubble_text = f"👁 {user_text}" if user_text else "👁 [Показал экран]"

        self.user_bubble.setText(bubble_text)
        self.user_bubble.show()
        self.user_bubble.adjustSize()
        self.adjustSize()
        self.worker.ask_with_screen(prompt, str(img_path))

    def _on_reply(self, emotion: str, text: str) -> None:
        self.set_emotion(emotion)
        self._set_bot_text(text)
        if emotion == "love":
            self.show_heart()

    def _on_quit(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        self._live_active = False
        self._live_timer.stop()
        self.hide()
        self.worker.stop()
        self.worker.wait(2500)
        QApplication.quit()
        os._exit(0)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    def contextMenuEvent(self, event) -> None:
        menu_style = """
            QMenu {
                background-color: rgba(38, 38, 42, 242);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 35);
                border-radius: 10px;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 18px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: rgba(255, 255, 255, 40);
            }
            QMenu::separator {
                height: 1px;
                background: rgba(255, 255, 255, 25);
                margin: 4px 10px;
            }
        """

        menu = QMenu(self)
        menu.setStyleSheet(menu_style)

        heart_action = QAction("Показать сердечко", self)
        heart_action.triggered.connect(self.show_heart)
        menu.addAction(heart_action)

        settings_menu = QMenu("Настройки", self)
        settings_menu.setStyleSheet(menu_style)

        voice_label = "Включить голос" if self._voice_muted else "Выключить голос"
        voice_action = QAction(voice_label, self)
        voice_action.triggered.connect(self._toggle_voice)
        settings_menu.addAction(voice_action)

        preset_menu = QMenu("Голос (пресет)", self)
        preset_menu.setStyleSheet(menu_style)
        preset_group = QActionGroup(self)
        preset_group.setExclusive(True)

        for key, label in self.worker.get_voice_presets():
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(key == self._current_preset)
            act.triggered.connect(lambda checked, k=key: self._select_preset(k))
            preset_group.addAction(act)
            preset_menu.addAction(act)

        settings_menu.addMenu(preset_menu)
        settings_menu.addSeparator()

        # Настройки Telegram
        tg_toggle_action = QAction("Разрешить писать в Telegram", self)
        tg_toggle_action.setCheckable(True)
        tg_toggle_action.setChecked(self._tg_enabled)
        tg_toggle_action.triggered.connect(self._toggle_tg_enabled)
        settings_menu.addAction(tg_toggle_action)

        tg_auto_action = QAction("Автономно писать в Telegram (без спроса)", self)
        tg_auto_action.setCheckable(True)
        tg_auto_action.setChecked(self._tg_auto)
        tg_auto_action.setEnabled(self._tg_enabled)
        tg_auto_action.triggered.connect(self._toggle_tg_auto)
        settings_menu.addAction(tg_auto_action)

        tg_open_action = QAction("Открыть Telegram Web", self)
        tg_open_action.triggered.connect(self.worker.open_telegram)
        settings_menu.addAction(tg_open_action)

        settings_menu.addSeparator()

        # Экспериментальный режим «Живая»
        if self._live_active:
            rem = max(0, LIVE_MAX_CHECKS - self._live_checks_done)
            live_label = f"Режим «Живая» (эксп., осталось {rem}/{LIVE_MAX_CHECKS})"
        else:
            live_label = "Режим «Живая» (эксп., 2 мин)"
        live_action = QAction(live_label, self)
        live_action.setCheckable(True)
        live_action.setChecked(self._live_active)
        live_action.triggered.connect(self._toggle_live_mode)
        settings_menu.addAction(live_action)

        # Видимость Chromium
        browser_toggle_action = QAction("Показывать браузер (Chromium)", self)
        browser_toggle_action.setCheckable(True)
        browser_toggle_action.setChecked(self._show_browser)
        browser_toggle_action.triggered.connect(self._toggle_show_browser)
        settings_menu.addAction(browser_toggle_action)

        settings_menu.addSeparator()

        reset_action = QAction("Стереть память (новый чат)", self)
        reset_action.triggered.connect(self._on_reset_memory)
        settings_menu.addAction(reset_action)

        menu.addMenu(settings_menu)
        menu.addSeparator()

        quit_action = QAction("Выход", self)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        menu.exec(event.globalPos())

    def closeEvent(self, event) -> None:
        event.accept()
        self._on_quit()