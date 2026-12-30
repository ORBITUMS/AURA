"""[Расширенный модуль] 2D-стол «Двадцать одно» (21) с Аурой: плавная раздача, пошаговое раскрытие карт и пиксельный выбор правил."""

import random

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.module_manager import get_assistant_name
from ui.setup_wizard import PinkComboBox

MODULE_META = {
    "id": "game_blackjack",
    "title": "Двадцать одно (21) с Аурой",
    "description": "2D-стол с картами: плавная раздача, пошаговое раскрытие карт оппонента (Русское 21 / Блэкджек).",
    "category": "paid",
    "default_enabled": False,
    "is_stub": False,
    "guide_title": "Двадцать одно (21)",
    "guide_body": (
        "Настоящий 2D-стол для игры в 21 против помощницы: карты плавно вылетают из колоды, "
        "а в конце раунда карты Ауры раскрываются и добираются по одной. Сверху можно переключать правила: "
        "«Русское 21» (В=2, Д=3, К=4, Т=11) или «Блэкджек» (J/Q/K=10, A=1 или 11)."
    ),
}

_FONT_STACK = "'SF Pro Text', 'Segoe UI', -apple-system, 'Inter', 'Ubuntu', sans-serif"
_SUITS = ("♠", "♥", "♦", "♣")
_RANKS_RUS21 = (
    ("6", 6), ("7", 7), ("8", 8), ("9", 9), ("10", 10),
    ("J", 2), ("Q", 3), ("K", 4), ("A", 11),
)
_RANKS_BJ = (
    ("2", 2), ("3", 3), ("4", 4), ("5", 5), ("6", 6), ("7", 7), ("8", 8), ("9", 9),
    ("10", 10), ("J", 10), ("Q", 10), ("K", 10), ("A", 11),
)


def _hand_value_info(cards: list[tuple[str, str, int]], rules: str = "rus21") -> tuple[int, bool]:
    total = sum(c[2] for c in cards)
    aces_as_11 = sum(1 for c in cards if c[0] == "A")
    if rules == "rus21" and len(cards) == 2 and aces_as_11 == 2:
        return 21, False
    while total > 21 and aces_as_11 > 0:
        total -= 10
        aces_as_11 -= 1
    return total, (aces_as_11 > 0 and total <= 21 and total - 10 > 0)


def _format_hand_pts(cards: list[tuple[str, str, int]], rules: str = "rus21") -> str:
    if not cards:
        return "0"
    val, is_soft = _hand_value_info(cards, rules=rules)
    if is_soft and val < 21:
        return f"{val - 10} / {val} (туз 1 или 11)"
    return str(val)


class _BlackjackTableCanvas(QWidget):
    """2D-стол с сукном, колодой и плавной, неторопливой анимацией полёта карт."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 390)
        self.rules = "rus21"
        self.player_cards: list[dict] = []
        self.aura_cards: list[dict] = []
        self.reveal_aura = False
        self.result_banner = ""

        # CoarseTimer + запуск только во время полёта карт: 0 спама precise timer на Windows
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._anim_timer.setInterval(20)
        self._anim_timer.timeout.connect(self._step_anim)

    def _deck_pos(self) -> tuple[float, float]:
        return float(self.width()) - 108.0, float(self.height()) / 2.0 - 48.0

    def _slot_pos(self, is_player: bool, idx: int, total: int) -> tuple[float, float]:
        card_w = 72.0
        gap = 14.0
        total_w = total * card_w + max(0, total - 1) * gap
        cx = (float(self.width()) - 90.0) / 2.0
        tx = cx - total_w / 2.0 + idx * (card_w + gap)
        ty = (float(self.height()) - 126.0) if is_player else 36.0
        return tx, ty

    def clear_table(self) -> None:
        self._anim_timer.stop()
        self.player_cards.clear()
        self.aura_cards.clear()
        self.reveal_aura = False
        self.result_banner = ""
        self.update()

    def add_card_animated(self, card: tuple[str, str, int], is_player: bool) -> None:
        dx, dy = self._deck_pos()
        target_list = self.player_cards if is_player else self.aura_cards
        target_list.append({
            "card": card,
            "x": dx,
            "y": dy,
            "tx": dx,
            "ty": dy,
        })
        self._recompute_targets()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _recompute_targets(self) -> None:
        for is_pl, lst in ((True, self.player_cards), (False, self.aura_cards)):
            n = len(lst)
            for i, item in enumerate(lst):
                tx, ty = self._slot_pos(is_pl, i, n)
                item["tx"] = tx
                item["ty"] = ty

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._recompute_targets()
        if self.player_cards or self.aura_cards:
            if not self._anim_timer.isActive():
                self._anim_timer.start()

    def hideEvent(self, event) -> None:
        self._anim_timer.stop()
        super().hideEvent(event)

    def _step_anim(self) -> None:
        if not self.isVisible():
            self._anim_timer.stop()
            return
        moved = False
        for lst in (self.player_cards, self.aura_cards):
            for item in lst:
                dx = item["tx"] - item["x"]
                dy = item["ty"] - item["y"]
                if abs(dx) > 0.5 or abs(dy) > 0.5:
                    item["x"] += dx * 0.13
                    item["y"] += dy * 0.13
                    moved = True
                else:
                    item["x"] = item["tx"]
                    item["y"] = item["ty"]
        if moved:
            self.update()
        else:
            self._anim_timer.stop()
            self.update()

    def _draw_card(self, p: QPainter, x: float, y: float, card: tuple[str, str, int], face_down: bool = False) -> None:
        cw, ch = 72.0, 102.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 95))
        p.drawRoundedRect(QRectF(x + 4, y + 6, cw, ch), 9, 9)

        rect = QRectF(x, y, cw, ch)
        if face_down:
            bg = QLinearGradient(x, y, x + cw, y + ch)
            bg.setColorAt(0.0, QColor("#FF5498"))
            bg.setColorAt(1.0, QColor("#8E2C5E"))
            p.setBrush(bg)
            p.setPen(QPen(QColor("#FFE4F0"), 2.0))
            p.drawRoundedRect(rect, 9, 9)
            p.setPen(QPen(QColor(255, 228, 240, 130), 1.2))
            p.drawRoundedRect(rect.adjusted(6, 6, -6, -6), 6, 6)
            p.setPen(QColor("#FFF0F7"))
            p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "♡")
            return

        rank, suit, _val = card
        is_red = suit in ("♥", "♦")
        ink = QColor("#E0315A") if is_red else QColor("#1F1A24")

        p.setBrush(QColor("#FFFDFB"))
        p.setPen(QPen(QColor("#E6D5DF"), 1.5))
        p.drawRoundedRect(rect, 9, 9)

        p.setPen(ink)
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        p.drawText(QRectF(x + 6, y + 4, 28, 20), Qt.AlignmentFlag.AlignLeft, rank)
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(QRectF(x + 6, y + 20, 24, 18), Qt.AlignmentFlag.AlignLeft, suit)

        p.setFont(QFont("Segoe UI", 28, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, suit)

        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        p.drawText(QRectF(x + cw - 34, y + ch - 24, 28, 20), Qt.AlignmentFlag.AlignRight, rank)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        p.setPen(QPen(QColor(255, 174, 212, 120), 2.5))
        rim_grad = QLinearGradient(0, 0, w, h)
        rim_grad.setColorAt(0.0, QColor("#2D1D2C"))
        rim_grad.setColorAt(1.0, QColor("#1E1420"))
        p.setBrush(rim_grad)
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 22, 22)

        felt_rect = QRectF(14, 14, w - 28, h - 28)
        felt = QRadialGradient(QPointF(w * 0.45, h * 0.5), max(w, h) * 0.6)
        felt.setColorAt(0.0, QColor("#1F5A45"))
        felt.setColorAt(0.7, QColor("#143E30"))
        felt.setColorAt(1.0, QColor("#0D2B21"))
        p.setPen(QPen(QColor(255, 198, 224, 90), 1.5))
        p.setBrush(felt)
        p.drawRoundedRect(felt_rect, 16, 16)

        p.setPen(QPen(QColor(255, 220, 238, 45), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(w * 0.14, -h * 0.35, w * 0.62, h * 0.9), 200 * 16, 140 * 16)

        p.setPen(QColor(255, 224, 240, 215))
        # Фикс Windows/PyQt6: QFont принимает int, дробный размер задаётся через setPointSizeF
        lbl_font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        lbl_font.setPointSizeF(10.5)
        p.setFont(lbl_font)
        a_pts = _format_hand_pts([c["card"] for c in self.aura_cards], self.rules) if self.reveal_aura else "?"
        p_pts = _format_hand_pts([c["card"] for c in self.player_cards], self.rules)
        p.drawText(QRectF(24, 16, 360, 22), Qt.AlignmentFlag.AlignLeft, f"Оппонент ({get_assistant_name()}): {a_pts}")
        p.drawText(QRectF(24, h - 32, 360, 22), Qt.AlignmentFlag.AlignLeft, f"Ты: {p_pts}")

        dx, dy = self._deck_pos()
        for off in (6, 3, 0):
            self._draw_card(p, dx - off, dy - off, ("A", "♥", 11), face_down=True)

        for i, item in enumerate(self.aura_cards):
            hide = (not self.reveal_aura) and (i == 1)
            self._draw_card(p, item["x"], item["y"], item["card"], face_down=hide)

        for item in self.player_cards:
            self._draw_card(p, item["x"], item["y"], item["card"], face_down=False)

        if self.result_banner:
            box = QRectF(w * 0.5 - 235, h * 0.5 - 28, 430, 56)
            p.setPen(QPen(QColor("#FF85B6"), 2.0))
            p.setBrush(QColor(26, 18, 30, 236))
            p.drawRoundedRect(box, 14, 14)
            p.setPen(QColor("#FFE4F0"))
            p.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.result_banner)

        p.end()


class BlackjackWindow(QWidget):
    """Окно 2D-стола «Двадцать одно» с Аурой (плавный темп, пошаговое раскрытие, пиксельный PinkComboBox)."""

    def __init__(self, parent=None, on_reaction=None):
        super().__init__(parent)
        self._on_reaction = on_reaction
        self._rules = "rus21"
        self._deck: list[tuple[str, str, int]] = []
        self._player: list[tuple[str, str, int]] = []
        self._aura: list[tuple[str, str, int]] = []
        self._finished = False
        self._busy_turn = False
        self._round_id = 0
        self._wins = 0
        self._losses = 0

        self.setWindowTitle(f"Двадцать одно (21) с {get_assistant_name()} ♡")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(720, 520)
        self.setStyleSheet(
            f"""
            QWidget {{
                background-color: #1A181E;
                color: #F5F5F7;
                font-family: {_FONT_STACK};
            }}
            QPushButton#PinkBtn {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF4F94, stop:1 #FF85B8);
                color: #FFFFFF;
                border: 2px solid rgba(255, 230, 244, 210);
                border-radius: 12px;
                padding: 10px 18px;
                font-size: 13.5px;
                font-weight: 700;
            }}
            QPushButton#PinkBtn:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF69A6, stop:1 #FFA3CB);
                border: 2px solid #FFFFFF;
            }}
            QPushButton#PinkBtn:disabled {{
                background: rgba(110, 48, 82, 130);
                color: rgba(255, 224, 240, 130);
                border: 1.5px solid rgba(255, 160, 204, 70);
            }}
            QPushButton#SecBtn {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #C83D7C, stop:1 #EB639F);
                color: #FFFFFF;
                border: 1.5px solid rgba(255, 214, 234, 185);
                border-radius: 12px;
                padding: 10px 18px;
                font-size: 13.5px;
                font-weight: 700;
            }}
            QPushButton#SecBtn:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #DF4D90, stop:1 #FF82B8);
                border: 1.5px solid #FFFFFF;
            }}
            QPushButton#SecBtn:disabled {{
                background: rgba(110, 48, 82, 130);
                color: rgba(255, 224, 240, 130);
                border: 1.5px solid rgba(255, 160, 204, 70);
            }}
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(10)

        top_bar = QHBoxLayout()
        self._score_lbl = QLabel("Побед: 0  •  Поражений: 0")
        self._score_lbl.setStyleSheet("font-size: 13px; color: #FFB3D4; font-weight: 700;")
        top_bar.addWidget(self._score_lbl)
        top_bar.addStretch(1)

        self._rules_cb = PinkComboBox(self)
        self._rules_cb.addItem("Русское 21 (В=2, Д=3, К=4, Т=11)", "rus21")
        self._rules_cb.addItem("Блэкджек (J/Q/K=10, A=1/11)", "bj")
        self._rules_cb.currentIndexChanged.connect(self._on_rules_changed)
        top_bar.addWidget(self._rules_cb)
        lay.addLayout(top_bar)

        self._table = _BlackjackTableCanvas(self)
        lay.addWidget(self._table, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._hit_btn = QPushButton("Взять карту")
        self._hit_btn.setObjectName("PinkBtn")
        self._hit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hit_btn.clicked.connect(self._on_hit)
        btn_row.addWidget(self._hit_btn, stretch=1)

        self._stand_btn = QPushButton("Хватит")
        self._stand_btn.setObjectName("SecBtn")
        self._stand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stand_btn.clicked.connect(self._on_stand)
        btn_row.addWidget(self._stand_btn, stretch=1)

        self._new_btn = QPushButton("Новая раздача")
        self._new_btn.setObjectName("SecBtn")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.clicked.connect(self._new_game)
        btn_row.addWidget(self._new_btn, stretch=1)
        lay.addLayout(btn_row)

        QTimer.singleShot(140, self._new_game)

    def _on_rules_changed(self) -> None:
        self._rules = str(self._rules_cb.currentData() or "rus21")
        self._table.rules = self._rules
        self._new_game()

    def _deal_one(self, is_player: bool) -> None:
        if not self._deck:
            return
        c = self._deck.pop()
        if is_player:
            self._player.append(c)
        else:
            self._aura.append(c)
        self._table.add_card_animated(c, is_player=is_player)

    def _new_game(self) -> None:
        self._round_id += 1
        rid = self._round_id
        ranks = _RANKS_RUS21 if self._rules == "rus21" else _RANKS_BJ
        self._deck = [(r, s, v) for s in _SUITS for r, v in ranks]
        random.shuffle(self._deck)
        self._player = []
        self._aura = []
        self._finished = False
        self._busy_turn = True
        self._hit_btn.setEnabled(False)
        self._stand_btn.setEnabled(False)
        self._table.rules = self._rules
        self._table.clear_table()
        self._score_lbl.setText(f"Побед: {self._wins}  •  Поражений: {self._losses}")

        self._deal_one(True)
        QTimer.singleShot(340, lambda: rid == self._round_id and self._deal_one(False))
        QTimer.singleShot(680, lambda: rid == self._round_id and self._deal_one(True))
        QTimer.singleShot(1020, lambda: rid == self._round_id and self._deal_one(False))
        QTimer.singleShot(1480, lambda: self._on_initial_deal_done(rid))

    def _on_initial_deal_done(self, rid: int) -> None:
        if rid != self._round_id or self._finished:
            return
        self._busy_turn = False
        if _hand_value_info(self._player, self._rules)[0] == 21:
            self._on_stand()
        else:
            self._hit_btn.setEnabled(True)
            self._stand_btn.setEnabled(True)

    def _finish(self, msg: str, emo: str) -> None:
        self._finished = True
        self._busy_turn = False
        self._table.reveal_aura = True
        self._table.result_banner = msg
        self._table.update()
        self._hit_btn.setEnabled(False)
        self._stand_btn.setEnabled(False)
        self._score_lbl.setText(f"Побед: {self._wins}  •  Поражений: {self._losses}")
        if self._on_reaction:
            self._on_reaction(emo, msg)

    def _on_hit(self) -> None:
        if self._finished or self._busy_turn:
            return
        rid = self._round_id
        self._busy_turn = True
        self._hit_btn.setEnabled(False)
        self._stand_btn.setEnabled(False)
        self._deal_one(True)
        QTimer.singleShot(560, lambda: self._after_player_hit(rid))

    def _after_player_hit(self, rid: int) -> None:
        if rid != self._round_id or self._finished:
            return
        p_val, _ = _hand_value_info(self._player, self._rules)
        if p_val > 21:
            self._losses += 1
            self._table.reveal_aura = True
            self._table.update()
            QTimer.singleShot(520, lambda: rid == self._round_id and self._finish(f"Перебор ({p_val})! Я выиграла, хи-хи ♡", "smug"))
        elif p_val == 21:
            self._busy_turn = False
            self._on_stand()
        else:
            self._busy_turn = False
            self._hit_btn.setEnabled(True)
            self._stand_btn.setEnabled(True)

    def _on_stand(self) -> None:
        if self._finished or self._busy_turn:
            return
        rid = self._round_id
        self._busy_turn = True
        self._hit_btn.setEnabled(False)
        self._stand_btn.setEnabled(False)
        self._table.reveal_aura = True
        self._table.update()
        QTimer.singleShot(680, lambda: self._dealer_step(rid))

    def _dealer_step(self, rid: int) -> None:
        if rid != self._round_id or self._finished:
            return
        a_val, _ = _hand_value_info(self._aura, self._rules)
        if a_val < 17 and self._deck:
            self._deal_one(False)
            QTimer.singleShot(650, lambda: self._dealer_step(rid))
        else:
            QTimer.singleShot(550, lambda: self._resolve_winner(rid))

    def _resolve_winner(self, rid: int) -> None:
        if rid != self._round_id or self._finished:
            return
        p_val, _ = _hand_value_info(self._player, self._rules)
        a_val, _ = _hand_value_info(self._aura, self._rules)
        if a_val > 21 or p_val > a_val:
            self._wins += 1
            self._finish(f"Ты выиграл ({p_val} против {a_val})! ♡", "happy")
        elif p_val < a_val:
            self._losses += 1
            self._finish(f"Я выиграла ({a_val} против {p_val}), хи-хи!", "wink")
        else:
            self._finish(f"Ничья ({p_val} : {a_val})!", "surprised")
