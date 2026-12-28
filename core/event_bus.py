"""Единая шина событий (EventBus) AURA 5.7 для слабой связности UI, ядра и пользовательских модулей."""

from PyQt6.QtCore import QObject, pyqtSignal


class EventBus(QObject):
    """Глобальная шина сигналов: любой модуль (включая modules/custom/) может подписаться на события."""

    on_user_message = pyqtSignal(str)
    on_reply = pyqtSignal(str, str)               # (emotion, text)
    on_setting_changed = pyqtSignal(str, object)  # (key, value)
    on_module_toggled = pyqtSignal(str, bool)     # (module_id, enabled)
    on_memory_slot_changed = pyqtSignal(int)      # (slot_index: 1..3)
    on_ui_action = pyqtSignal(str, object)        # (action_name, payload)


event_bus = EventBus()
