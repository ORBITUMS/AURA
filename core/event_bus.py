"""Единая шина событий (EventBus) AURA для слабой связности UI, ядра и пользовательских модулей."""

from PyQt6.QtCore import QObject, pyqtSignal


class EventBus(QObject):
    """Глобальная шина сигналов: любой модуль (включая modules/custom/) может подписаться на события."""

    on_user_message = pyqtSignal(str)
    on_reply = pyqtSignal(str, str)               # (emotion, text)
    on_setting_changed = pyqtSignal(str, object)  # (key, value)
    on_module_toggled = pyqtSignal(str, bool)     # (module_id, enabled)
    on_memory_slot_changed = pyqtSignal(int)      # (slot_index: 1..3)
    on_ui_action = pyqtSignal(str, object)        # (action_name, payload)
    on_music_volume_changed = pyqtSignal(int)     # (volume: 0..100)
    on_voice_synth_changed = pyqtSignal(bool)     # (synthesizing: True/False)


event_bus = EventBus()
