"""Единый исполнитель команд и тегов AURA 6.0 (CommandExecutor).

Устраняет дублирование между основным чатом (_handle_reply) и режимом общения Telegram Web
(reply_in_tg_chat): обе ветки передают сырой ответ LLM в CommandExecutor.execute(raw_text, ctx)
с единым ExecutionContext. Любая новая команда или тег автоматически работает везде.
"""

from dataclasses import dataclass, field
from pathlib import Path
import random
import time
from typing import Any

from config import RESTART_RESUME_FILE
from core.logger import log_cmd, log_info, log_tg, log_warn
from core.memory import (
    add_fact,
    add_global_fact,
    delete_facts,
    delete_global_fact,
    edit_fact,
)
from core.module_manager import is_module_enabled, is_paid_unlocked, is_tool_available
from core.settings import apply_agent_setting
from core.tag_parser import (
    PLACEHOLDER_CHATS,
    RE_QUOTED,
    has_promise_check,
    parse_all_tags,
)
from modules.file_manager import (
    create_directory,
    is_self_mod_enabled,
    read_file_for_llm,
    remember_file_path,
    request_file_move,
    request_file_replace,
    request_file_write,
)
from modules.obsidian_sync import append_or_create_note, open_note_in_obsidian, read_note
from modules.screen_control import is_mouse_available
from modules.tg_files import format_candidates_for_llm, search_files_on_pc
from modules.tg_full_history import format_full_history_prompt
from modules.timers_notes import (
    add_note,
    add_timer,
    complete_note,
    delete_note,
    format_notes_block,
)

# Опасные системные команды, которые НИКОГДА не выполняются по просьбе чужих собеседников
STRANGER_BLOCKED_ACTIONS: set[str] = {
    "app_exit",
    "exit",
    "shutdown",
    "app_restart",
    "restart",
    "open_vscode",
    "mouse_click",
    "mouse_double",
    "mouse_right",
    "click_text",
    "type_text",
    "key_press",
    "screen_grid",
    "screen_zoom",
    "open_file",
    "close_window",
    "shell_run",
    "pc_power",
    "pc_radio",
    "pc_wallpaper",
    "sort_downloads",
    "dev_git_push",
    "dev_tunnel_start",
    "dev_tunnel_stop",
}

_GENERIC_FILE_STEMS: set[str] = {
    "txt", "text", "file", "doc", "document", "файл", "текст", "ткст",
    "документ", "скрин", "photo", "image", "последний", "любой",
}


@dataclass
class ExecutionContext:
    """Контекст исполнения ответа LLM (единый для desktop, tg_web и tg_bot)."""

    source: str = "desktop"          # "desktop" | "tg_web" | "tg_bot"
    chat_name: str = ""              # имя активного чата (для tg_web)
    from_owner: bool = True          # получено ли сообщение от хозяина
    allow_commands: bool = True      # разрешены ли системные команды
    allow_dangerous: bool = True     # разрешены ли опасные действия (обычно == from_owner)
    steps_left: int = 5
    allow_more_retry: bool = True
    incoming_messages: list[str] | None = None
    history: list[str] = field(default_factory=list)
    extra_context: str = ""


@dataclass
class ExecutionResult:
    """Результат единого исполнения тегов: либо готовый ответ, либо запрос на следующий шаг LLM."""

    emotion: str = "neutral"
    reply_text: str = ""
    is_silent: bool = False
    is_skip: bool = False

    # Если нужен следующий шаг (рекурсивный запрос к LLM)
    followup_kind: str = ""          # "" | "desktop_prompt" | "tg_followup"
    followup_prompt: str = ""
    followup_image: str | None = None
    followup_steps_left: int = 0
    followup_allow_more_retry: bool = True
    followup_include_hints: bool = True
    followup_history: list[str] | None = None
    followup_extra_context: str = ""

    sent_summaries: list[str] = field(default_factory=list)
    step_notes: list[str] = field(default_factory=list)


def _list_recent_files_in_dir(folder: Path, limit: int = 10) -> list[Path]:
    if not folder.is_dir():
        return []
    try:
        items = [p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")]
        items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return items[:limit]
    except Exception:
        return []


def resolve_tg_file_honest(
    file_query: str,
    created_files: dict[str, Path] | None = None,
) -> tuple[Path | None, list[tuple[Path, int]], str]:
    """Честно ищет файл для отправки в Telegram.

    Правило AURA 6.0 (анти-галлюцинация):
    - Если файл только что создан в этом же ответе через [FILE_WRITE] — берёт его сразу.
    - Если указан точный существующий путь — берёт его.
    - Если найден через search_files_on_pc с уверенным совпадением — возвращает кандидатов.
    - НИКОГДА не подставляет случайный чужой файл другого имени: вместо этого возвращает
      честный список реальных файлов в папке, чтобы модель выбрала точный файл.
    """
    q = (file_query or "").strip().strip("«»\"'")
    if not q:
        return None, [], "Не указано имя файла."

    # 1. Только что созданный файл в рамках этого же хода
    if created_files:
        q_low = q.lower()
        q_name = Path(q).name.lower()
        if q_low in created_files and created_files[q_low].is_file():
            p = created_files[q_low].resolve()
            return p, [(p, 100)], ""
        if q_name in created_files and created_files[q_name].is_file():
            p = created_files[q_name].resolve()
            return p, [(p, 100)], ""

    # 2. Точный путь на диске
    direct = Path(q).expanduser()
    if direct.is_file():
        p = direct.resolve()
        return p, [(p, 100)], ""

    # 3. Точное совпадение имени в Загрузках / Рабочем столе
    q_name = direct.name.lower()
    if q_name:
        for folder_name in ("Загрузки", "Downloads", "Desktop", "Рабочий стол"):
            cand = Path.home() / folder_name / direct.name
            if cand.is_file():
                p = cand.resolve()
                return p, [(p, 95)], ""

    # 4. Поиск по ПК (с фильтром от слабых ложных совпадений)
    candidates = search_files_on_pc(q, max_results=6)
    if candidates:
        best_path, best_score = candidates[0]
        stem_low = direct.stem.lower()
        # Если запрошено конкретное имя файла с расширением, а лучший кандидат имеет совсем другое имя
        # и слабый score (<18, например совпало только расширение .py/.txt) — НЕ подставляем чужой файл!
        if direct.suffix and stem_low and stem_low not in _GENERIC_FILE_STEMS and best_score < 18:
            pass
        else:
            return best_path, candidates, ""

    # 5. Честный список реальных файлов в целевой папке / Загрузках
    search_folder: Path | None = None
    if direct.parent != Path(".") and direct.parent.is_dir():
        search_folder = direct.parent
    else:
        for dname in ("Загрузки", "Downloads"):
            dp = Path.home() / dname
            if dp.is_dir():
                search_folder = dp
                break

    real_files = _list_recent_files_in_dir(search_folder, limit=10) if search_folder else []
    if real_files and search_folder:
        listing = ", ".join(f.name for f in real_files)
        hint = (
            f"Файл «{q}» не найден на диске. "
            f"Реальные файлы в «{search_folder}»: {listing}."
        )
    else:
        hint = f"Файл «{q}» не найден на диске."
    return None, [], hint


class CommandExecutor:
    """Единый движок выполнения тегов и команд AURA 6.0."""

    def __init__(self, host: Any):
        self._host = host
        self._pending_zoom_cell: str | None = None

    # --- Применение локальных тегов (память, настройки, таймеры, заметки) ---

    def _apply_memory_ops(self, parsed) -> None:
        if not self._host.memory_enabled:
            return
        for idx in sorted(set(parsed.mem_global_dels), reverse=True):
            delete_global_fact(idx)
        for gf in parsed.mem_global_adds:
            add_global_fact(gf)
        for idx, val in parsed.mem_edits:
            edit_fact(idx, val)
        if parsed.mem_dels:
            delete_facts(parsed.mem_dels)
        for fact in parsed.mem_adds:
            add_fact(fact)

    def _apply_setting_ops(self, opts: list[tuple[str, str]]) -> list[tuple[bool, str]]:
        results: list[tuple[bool, str]] = []
        for k, v in opts:
            ok, msg, saved_key, saved_val = apply_agent_setting(k, v)
            results.append((ok, msg))
            if ok and saved_key is not None:
                self._host._sync_local_setting(saved_key, saved_val)
                cb = getattr(self._host, "_setting_changed_cb", None)
                if cb:
                    try:
                        cb(saved_key, saved_val)
                    except Exception:
                        pass
        return results

    def _apply_timers_notes_ops(self, parsed) -> tuple[list[tuple[bool, str]], bool]:
        if not is_module_enabled("timers_notes"):
            return [], False
        results: list[tuple[bool, str]] = []
        for dur, lbl in parsed.timers:
            results.append(add_timer(dur, lbl))
        for n in parsed.note_adds:
            results.append(add_note(n))
        for idx in parsed.note_dones:
            results.append(complete_note(idx))
        for idx in sorted(set(parsed.note_dels), reverse=True):
            results.append(delete_note(idx))
        return results, bool(parsed.wants_note_list)

    # --- Выполнение [SYS_CMD: ...] ---

    def run_sys_commands(
        self,
        sys_cmds: list[str],
        allow_dangerous: bool = True,
    ) -> tuple[list[tuple[bool, str]], bool, bool, bool, str | None]:
        """Возвращает (results, wants_screen, wants_grid, did_input_action, next_hint)."""
        results: list[tuple[bool, str]] = []
        wants_screen = False
        wants_grid = False
        did_input_action = False
        next_hint: str | None = None
        self._pending_zoom_cell = None
        host = self._host

        for cmd in sys_cmds:
            parts = [p.strip() for p in cmd.split("|", 1)]
            action = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""

            if not allow_dangerous and action in STRANGER_BLOCKED_ACTIONS:
                log_warn("Security", f"Заблокирована системная команда «{action}» от чужого собеседника.")
                continue

            if action == "look_screen":
                wants_screen = True
                log_cmd("look_screen -> Запрошен просмотр экрана")
                continue
            if action == "screen_grid":
                wants_grid = True
                log_cmd("screen_grid -> Запрошен скриншот с сеткой 16x10 (A1..P10)")
                continue
            if action == "screen_zoom":
                self._pending_zoom_cell = arg.strip() or "H5"
                wants_grid = True
                log_cmd(f"screen_zoom -> Приближение области {self._pending_zoom_cell}")
                continue
            if action == "click_text":
                if not is_module_enabled("screen_control"):
                    results.append((False, "Включи модуль «Управление мышью по экрану» в Настройках → Модули."))
                    continue
                raw_img = host._capture_screen()
                if not raw_img:
                    results.append((False, "Не удалось сделать скриншот для поиска текста кнопки."))
                    continue
                ok, msg = host._screen_ctrl.click_text_on_image(raw_img, arg)
                results.append((ok, msg))
                if ok:
                    did_input_action = True
                continue
            if action == "next":
                next_hint = arg
                log_cmd(f"next -> Повторный шаг ({arg or 'продолжение'})")
                continue
            if action in ("app_exit", "exit", "shutdown"):
                host.pending_shutdown = True
                host.stop_tg_chat_mode()
                results.append((True, "Выключаюсь..."))
                continue
            if action in ("app_restart", "restart"):
                import json as _json
                note = arg or "Перезапустила себя после обновления и готова продолжить."
                try:
                    RESTART_RESUME_FILE.parent.mkdir(parents=True, exist_ok=True)
                    RESTART_RESUME_FILE.write_text(
                        _json.dumps({"task": note, "ts": time.time()}, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception as e_r:
                    log_warn("Restart", f"Не удалось сохранить restart_resume.json: {e_r}")
                host.pending_restart = note
                host.stop_tg_chat_mode()
                results.append((True, "Перезапускаюсь, через пару секунд вернусь и продолжу!"))
                continue
            if action in ("tg_chat_stop", "tg_stop", "stop_tg", "stop_chat", "chat_stop"):
                host.pending_stop_tg = True
                host.stop_tg_chat_mode()
                results.append((True, "Вышла из режима общения в Telegram."))
                continue
            if action == "google_search":
                if not is_module_enabled("google_search"):
                    results.append((False, "Модуль «Поиск в Google (AI Mode)» выключен в настройках."))
                    continue
                ok, msg = host._sys.execute(cmd)
                log_cmd(f"{cmd} -> {msg}")
                results.append((ok, msg))
                continue
            if action in ("mouse_click", "mouse_double", "mouse_right", "type_text", "key_press"):
                if not is_module_enabled("screen_control"):
                    results.append((False, "Включи модуль «Управление мышью по экрану» в Настройках → Модули."))
                    continue
                if not (is_mouse_available() or is_tool_available("screen_click")):
                    results.append((False, "Библиотека pyautogui не установлена (pip install pyautogui)."))
                    continue
                if action == "mouse_click":
                    ok, msg = host._screen_ctrl.click(arg, button="left", clicks=1)
                elif action == "mouse_double":
                    ok, msg = host._screen_ctrl.click(arg, button="left", clicks=2)
                elif action == "mouse_right":
                    ok, msg = host._screen_ctrl.click(arg, button="right", clicks=1)
                elif action == "type_text":
                    ok, msg = host._screen_ctrl.type_text(arg)
                else:
                    ok, msg = host._screen_ctrl.press_key(arg)
                results.append((ok, msg))
                if ok:
                    did_input_action = True
                continue
            if action == "open_settings":
                host.pending_ui_action = "open_settings"
                results.append((True, "Открываю окно настроек!"))
                continue
            if action == "open_guide":
                host.pending_ui_action = "open_guide"
                results.append((True, "Открываю инструкцию!"))
                continue
            if action == "start_game":
                low_g = arg.strip().lower()
                if any(k in low_g for k in ("пинг", "ping", "pong")):
                    if is_paid_unlocked("game_pingpong"):
                        host.pending_ui_action = "start_game:game_pingpong"
                        results.append((True, "Запускаю Пинг-Понг 90-х!"))
                    else:
                        host.pending_ui_action = "open_settings"
                        results.append((False, "Пинг-Понг ещё не разблокирован — открой Настройки → Модули → Расширенные модули."))
                elif any(k in low_g for k in ("21", "двадцат", "блэк", "блек", "black", "jack")):
                    if is_paid_unlocked("game_blackjack"):
                        host.pending_ui_action = "start_game:game_blackjack"
                        results.append((True, "Запускаю Двадцать одно (21)!"))
                    else:
                        host.pending_ui_action = "open_settings"
                        results.append((False, "Игра «21» ещё не разблокирована — открой Настройки → Модули → Расширенные модули."))
                else:
                    results.append((False, f"Неизвестная мини-игра: {arg}. Доступны: pingpong и blackjack (21)."))
                continue
            if action == "sc_likes":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                lim = int(arg) if arg.isdigit() else 25
                ok_l, err_l, tracks_l, src_l = host._get_sc_likes_tracks(limit=lim)
                if not ok_l:
                    results.append((False, err_l))
                else:
                    listing = "\n".join(f"{i + 1}. {t}" for i, (t, _u) in enumerate(tracks_l[:20]))
                    results.append((True, f"__SC_LIKES_LIST__({src_l}, {len(tracks_l)} треков):\n{listing}"))
                continue
            if action == "sc_play_likes":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                ok_l, err_l, tracks_l, _src_l = host._get_sc_likes_tracks(limit=40)
                if not ok_l:
                    results.append((False, err_l))
                    continue
                idx_match = 0
                if arg:
                    needle = arg.strip().lower()
                    for idx_t, (t_name, _t_url) in enumerate(tracks_l):
                        if needle in t_name.lower():
                            idx_match = idx_t
                            break
                if host._sys.sc_player == "chromium" and host._sc_web is not None:
                    t_name, t_url = tracks_l[idx_match]
                    ok_p, msg_p = host._sc_web.play_url(t_url, title=t_name)
                    results.append((ok_p, msg_p))
                else:
                    ok_p, msg_p = host._sys.play_sc_track_list(tracks_l, start_index=idx_match)
                    results.append((ok_p, msg_p))
                continue
            if action == "sc_play" and getattr(host._sys, "sc_player", "auto") == "chromium":
                if not is_module_enabled("soundcloud"):
                    results.append((False, "Модуль SoundCloud выключен в настройках."))
                    continue
                if host._ensure_browser_for_tg():
                    if host._sc_web is None and host._context is not None:
                        from modules.soundcloud import SoundCloudWebClient
                        host._sc_web = SoundCloudWebClient(host._context)
                    from modules.soundcloud import search_soundcloud
                    title_s, web_url, _stream = search_soundcloud(arg)
                    if web_url and host._sc_web:
                        ok_p, msg_p = host._sc_web.play_url(web_url, title=title_s or arg)
                        results.append((ok_p, msg_p))
                        continue
            if (
                action in ("music_pause", "music_play", "music_next", "music_prev", "music_stop")
                and getattr(host._sys, "sc_player", "auto") == "chromium"
                and host._sc_web is not None
                and host._sc_web._page is not None
                and not host._sc_web._page.is_closed()
            ):
                act_short = action.removeprefix("music_")
                ok_c, msg_c = host._sc_web.control_playback(act_short)
                if ok_c:
                    results.append((True, msg_c))
                    continue
            if action == "shell_run":
                try:
                    from modules.shell_agent import request_shell_command
                    ok_s, msg_s, executed_s = request_shell_command(arg)
                    if executed_s:
                        results.append((True, f"__LLM_FEEDBACK__{msg_s}"))
                    elif ok_s:
                        results.append((True, f"__SHOW_ALWAYS__{msg_s}"))
                    else:
                        results.append((False, msg_s))
                except Exception as e_sh:
                    log_warn("ShellAgent", f"Ошибка выполнения shell_run: {e_sh}")
                    results.append((False, f"Ошибка терминала: {e_sh}"))
                continue
            if action in ("pc_brightness", "pc_audio_switch", "pc_radio", "pc_power", "workspace", "sort_downloads", "pc_wallpaper"):
                from modules.pc_control import execute_pc_command
                ok_p, msg_p = execute_pc_command(action, arg, sys_ctrl=host._sys)
                results.append((ok_p, msg_p))
                continue
            if action in (
                "dev_log_watch", "dev_git_diff", "dev_git_push", "dev_github",
                "dev_code_search", "dev_ports", "dev_tunnel_start", "dev_tunnel_stop",
            ):
                from modules.dev_copilot import execute_dev_command
                ok_d, msg_d, clip_d = execute_dev_command(action, arg)
                if clip_d:
                    host.pending_ui_action = f"copy_text:{clip_d}"
                if ok_d and action in ("dev_git_diff", "dev_code_search"):
                    results.append((True, f"__LLM_FEEDBACK__{msg_d}"))
                else:
                    results.append((ok_d, msg_d))
                continue
            if action in ("briefing", "timeline_query", "cron_add", "cron_list", "cron_del"):
                from modules.proactive_brain import execute_proactive_command
                ok_pr, msg_pr = execute_proactive_command(action, arg)
                results.append((ok_pr, msg_pr))
                continue
            if action == "semantic_search":
                from modules.semantic_memory import execute_semantic_search
                ok_sm, msg_sm = execute_semantic_search(arg)
                results.append((ok_sm, f"__LLM_FEEDBACK__{msg_sm}" if ok_sm else msg_sm))
                continue
            if action == "handsfree_start":
                host.pending_ui_action = "handsfree:start"
                results.append((True, "Включаю Hands-Free голосовой режим!"))
                continue
            if action == "handsfree_stop":
                host.pending_ui_action = "handsfree:stop"
                results.append((True, "Выключаю Hands-Free голосовой режим."))
                continue
            if action == "region_capture":
                mode_rc = arg.strip().lower() if arg.strip().lower() in ("ask", "ocr", "translate") else "ask"
                host.pending_ui_action = f"region_capture:{mode_rc}"
                results.append((True, "Выдели нужную область экрана мышкой!"))
                continue
            if action == "quick_translate":
                from modules.screen_ocr_tools import quick_translate_text
                ok_tr, msg_tr = quick_translate_text(arg)
                results.append((ok_tr, msg_tr))
                continue
            if action == "summarize_url":
                from modules.web_summarizer import extract_url_content_for_summary
                ok_su, msg_su = extract_url_content_for_summary(arg)
                results.append((ok_su, msg_su))
                continue
            if action in ("calendar_check", "mail_check", "tg_rule_set", "tg_rule_list"):
                from modules.comm_hub import execute_comm_command
                ok_cm, msg_cm = execute_comm_command(action, arg)
                results.append((ok_cm, msg_cm))
                continue
            if action == "hud_toggle":
                low_h = arg.strip().lower()
                act_h = "hud:hide" if low_h in ("off", "0", "false", "выкл", "скрой") else "hud:show"
                host.pending_ui_action = act_h
                results.append((True, "Скрыла JARVIS HUD." if act_h == "hud:hide" else "Включила JARVIS HUD!"))
                continue
            if action in ("browser_open", "browser_search", "browser_tab", "browser_read"):
                from modules.browser_agent import execute_browser_command
                ok_br, msg_br = execute_browser_command(action, arg)
                if ok_br and action == "browser_read":
                    results.append((True, f"__LLM_FEEDBACK__{msg_br}"))
                else:
                    results.append((ok_br, msg_br))
                continue
            try:
                from modules.agent_planner import tool_registry
                if tool_registry.has_tool(action):
                    ok_dt, msg_dt = tool_registry.execute_tool(action, arg)
                    results.append((ok_dt, msg_dt))
                    continue
            except Exception:
                pass

            if action == "sc_play" and not is_module_enabled("soundcloud"):
                results.append((False, "Модуль SoundCloud выключен в настройках."))
                continue
            if action == "open_vscode" and not is_tool_available("vscode"):
                results.append((False, "VS Code отключён в настройках ПК."))
                continue

            try:
                ok, msg = host._sys.execute(cmd)
            except Exception as e_sys:
                ok, msg = False, f"Ошибка системной команды ({action}): {e_sys}"
            log_cmd(f"{cmd} -> {msg}")
            results.append((ok, msg))

        return results, wants_screen, wants_grid, did_input_action, next_hint

    # --- Единое выполнение файловых и Obsidian операций ---

    def _run_file_mutations(
        self,
        parsed,
        ctx: ExecutionContext,
    ) -> tuple[list[str], dict[str, Path]]:
        """Выполняет DIR_CREATE, FILE_WRITE, FILE_REPLACE, FILE_MOVE и возвращает (notes, created_files)."""
        notes: list[str] = []
        created_files: dict[str, Path] = {}
        if not ctx.from_owner or not is_module_enabled("file_manager"):
            return notes, created_files

        for dir_arg in parsed.dir_creates:
            _ok_d, msg_d = create_directory(dir_arg)
            notes.append(msg_d)

        for f_path_raw, f_content in parsed.file_writes:
            clean_p = f_path_raw.strip().strip("«»\"'")
            if ctx.source == "tg_web":
                # В режиме Telegram Web пишем напрямую без интерактивного подтверждения на ПК,
                # чтобы следующий тег [TG_FILE] мог сразу отправить созданный файл.
                target = Path(clean_p).expanduser()
                if not target.is_absolute():
                    dl_d = Path.home() / ("Загрузки" if (Path.home() / "Загрузки").is_dir() else "Downloads")
                    target = dl_d / target
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(f_content, encoding="utf-8")
                    resolved = target.resolve()
                    remember_file_path(resolved, resolved.name, also_memory=False)
                    created_files[resolved.name.lower()] = resolved
                    created_files[str(resolved).lower()] = resolved
                    created_files[clean_p.lower()] = resolved
                    log_tg(f"FileWrite/{ctx.chat_name}: создан {resolved}")
                    notes.append(f"Создала файл «{resolved.name}» ({resolved}).")
                except Exception as e_fw:
                    notes.append(f"Ошибка записи файла «{clean_p}»: {e_fw}")
            else:
                ok_w, msg_w = request_file_write(clean_p, f_content)
                notes.append(msg_w)
                if ok_w:
                    cand = Path(clean_p).expanduser()
                    if not cand.is_absolute():
                        cand = Path.home() / "Desktop" / cand
                    if cand.is_file():
                        resolved = cand.resolve()
                        created_files[resolved.name.lower()] = resolved
                        created_files[str(resolved).lower()] = resolved
                        created_files[clean_p.lower()] = resolved

        for f_target, old_s, new_s in parsed.file_replaces:
            _ok_r, msg_r = request_file_replace(f_target, old_s, new_s)
            notes.append(msg_r)

        for f_target, f_dst in parsed.file_moves:
            _ok_m, msg_m = request_file_move(f_target, f_dst)
            notes.append(msg_m)

        return notes, created_files

    def _run_obsidian_mutations(self, parsed, ctx: ExecutionContext) -> list[str]:
        notes: list[str] = []
        if not ctx.from_owner or not is_module_enabled("obsidian_sync"):
            return notes
        for title_o, body_o in parsed.obs_adds:
            _ok_o, msg_o = append_or_create_note(title_o, body_o)
            notes.append(f"({msg_o})")
        for title_o in parsed.obs_opens:
            _ok_o, msg_o = open_note_in_obsidian(title_o)
            notes.append(f"({msg_o})")
        return notes

    def _run_planner_and_tools(self, parsed, ctx: ExecutionContext) -> list[str]:
        notes: list[str] = []
        if not ctx.allow_commands:
            return notes
        interim_cb = getattr(self._host, "_interim_cb", None)

        for p_steps in parsed.plan_starts:
            try:
                from modules.agent_planner import agent_planner
                _ok_p, st_p = agent_planner.start_plan(p_steps)
                if interim_cb and ctx.source == "desktop":
                    interim_cb("idea", st_p)
                else:
                    notes.append(st_p)
            except Exception:
                pass

        for p_num, p_note in parsed.plan_dones:
            try:
                from modules.agent_planner import agent_planner
                _ok_d, st_d, done = agent_planner.mark_step_done(p_num, p_note)
                if interim_cb and not done and ctx.source == "desktop":
                    interim_cb("wink", st_d)
                elif not done:
                    notes.append(st_d)
            except Exception:
                pass

        if ctx.from_owner:
            for t_name, t_desc, t_code in parsed.tool_creates:
                try:
                    from modules.agent_planner import tool_registry
                    _ok_t, msg_t = tool_registry.register_generated_tool(t_name, t_desc, t_code)
                    notes.append(f"({msg_t})")
                except Exception as e_t:
                    notes.append(f"(Ошибка создания инструмента: {e_t})")
        return notes

    # --- Главная точка входа ---

    def execute(self, raw_text: str, ctx: ExecutionContext) -> ExecutionResult:
        """Единое исполнение всех тегов из raw_text согласно ExecutionContext."""
        parsed = parse_all_tags(raw_text)
        res = ExecutionResult(
            emotion=parsed.emotion,
            is_silent=parsed.is_silent,
            is_skip=parsed.is_skip,
        )
        if parsed.is_skip:
            return res

        host = self._host
        is_tg = ctx.source == "tg_web"

        # 1. Память, настройки, таймеры, заметки, SYS_CMD (с учётом прав доступа)
        if ctx.allow_commands:
            if ctx.from_owner:
                self._apply_memory_ops(parsed)
                opt_results = self._apply_setting_ops(parsed.set_opts)
            else:
                opt_results = []
            tn_results, wants_note_list = self._apply_timers_notes_ops(parsed)
            if parsed.sys_cmds:
                log_cmd(f"[{ctx.source}] SYS_CMD -> {parsed.sys_cmds}")
            sys_results, wants_screen, wants_grid, did_input_action, next_hint = self.run_sys_commands(
                parsed.sys_cmds,
                allow_dangerous=ctx.allow_dangerous,
            )
        else:
            if parsed.sys_cmds:
                log_warn("Security", f"Режим «Только хозяин»: проигнорированы команды {parsed.sys_cmds}.")
            opt_results, tn_results, wants_note_list = [], [], False
            sys_results, wants_screen, wants_grid, did_input_action, next_hint = [], False, False, False, None

        if did_input_action and (wants_screen or wants_grid):
            time.sleep(0.9)

        all_results = opt_results + tn_results + sys_results
        plan_notes = self._run_planner_and_tools(parsed, ctx)

        # 2. Сначала файловые и Obsidian мутации (чтобы [FILE_WRITE] успел создать файл до [TG_FILE]!)
        file_notes, created_files = self._run_file_mutations(parsed, ctx)
        obs_notes = self._run_obsidian_mutations(parsed, ctx)

        if is_tg:
            return self._finish_tg_web(
                parsed=parsed,
                ctx=ctx,
                res=res,
                all_results=all_results,
                sys_results=sys_results,
                wants_note_list=wants_note_list,
                wants_screen=wants_screen,
                wants_grid=wants_grid,
                next_hint=next_hint,
                extra_notes=plan_notes + file_notes + obs_notes,
                created_files=created_files,
            )

        return self._finish_desktop(
            parsed=parsed,
            ctx=ctx,
            res=res,
            all_results=all_results,
            sys_results=sys_results,
            wants_note_list=wants_note_list,
            wants_screen=wants_screen,
            wants_grid=wants_grid,
            next_hint=next_hint,
            extra_notes=plan_notes + file_notes + obs_notes,
            created_files=created_files,
        )

    # --- Завершение для основного чата (Desktop) ---

    def _finish_desktop(
        self,
        parsed,
        ctx: ExecutionContext,
        res: ExecutionResult,
        all_results: list[tuple[bool, str]],
        sys_results: list[tuple[bool, str]],
        wants_note_list: bool,
        wants_screen: bool,
        wants_grid: bool,
        next_hint: str | None,
        extra_notes: list[str],
        created_files: dict[str, Path],
    ) -> ExecutionResult:
        host = self._host
        clean_text = parsed.clean_text
        for n in extra_notes:
            if n:
                clean_text = f"{clean_text}\n{n}" if clean_text else n

        # Feedback-результаты на осмысление в LLM (суммаризатор, git diff, поиск кода, семантика, SC лайки)
        for ok_r, msg_r in sys_results:
            if ok_r and msg_r.startswith("__SUMMARY_READY__") and ctx.steps_left > 0:
                body_s = msg_r.removeprefix("__SUMMARY_READY__")
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = (
                    "[СИСТЕМА — Извлечённый текст для выжимки. Поставь [EXPLAIN] и сделай чёткую "
                    f"структурированную выжимку главных тезисов на русском]:\n{body_s}"
                )
                res.followup_steps_left = ctx.steps_left - 1
                return res
            if ok_r and msg_r.startswith("__LLM_FEEDBACK__") and ctx.steps_left > 0:
                body_f = msg_r.removeprefix("__LLM_FEEDBACK__")
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = (
                    f"[СИСТЕМА — Результат инструмента]:\n{body_f}\n"
                    "Ответь пользователю по этим данным (используй [EXPLAIN] для подробного разбора)."
                )
                res.followup_steps_left = ctx.steps_left - 1
                return res
            if ok_r and msg_r.startswith("__SC_LIKES_LIST__") and ctx.steps_left > 0:
                clean_listing = msg_r.removeprefix("__SC_LIKES_LIST__")
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = (
                    f"[СИСТЕМА — Избранное (лайки) пользователя в SoundCloud {clean_listing}\n"
                    "Расскажи пользователю, какие треки ты видишь в его Избранном, или включи нужный "
                    "через [SYS_CMD: sc_play_likes | название].]"
                )
                res.followup_steps_left = ctx.steps_left - 1
                return res

        if wants_note_list and ctx.steps_left > 0:
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА — Актуальные заметки]:\n{format_notes_block(only_active=False)}\n"
                "Ответь пользователю по этому списку."
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        if wants_grid and ctx.steps_left > 0:
            if parsed.clean_text and getattr(host, "_interim_cb", None):
                host._interim_cb(parsed.emotion, parsed.clean_text)
            raw_img = host._capture_screen()
            zoom_cell = self._pending_zoom_cell
            self._pending_zoom_cell = None
            if zoom_cell and raw_img:
                grid_img, z_msg = host._screen_ctrl.draw_zoom_on_image(raw_img, zoom_cell)
                if not grid_img:
                    res.emotion, res.reply_text = "sad", z_msg
                    return res
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = (
                    f"[СИСТЕМА: {z_msg} Микросетка Z:A1..Z:H6 прикреплена. "
                    "Кликни точно по нужной микроячейке: [SYS_CMD: mouse_click | Z:D3] и добавь [SYS_CMD: look_screen].]"
                )
                res.followup_image = str(grid_img)
                res.followup_steps_left = ctx.steps_left - 1
                return res
            grid_img = host._screen_ctrl.draw_grid_on_image(raw_img) if raw_img else None
            if not grid_img:
                res.emotion, res.reply_text = "sad", "Не получилось сделать скриншот с сеткой..."
                return res
            action_report = "; ".join(msg for _, msg in sys_results)
            prefix = f"Выполнено: {action_report}. " if action_report else ""
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА: {prefix}Скриншот с точной сеткой 16×10 (A1..P10, шкала 0..1000 по краям) прикреплён. "
                "Если на кнопке есть чёткая надпись — лучше используй [SYS_CMD: click_text | надпись]. "
                "Для мелкой кнопки сначала приблизь область: [SYS_CMD: screen_zoom | ячейка], либо укажи ячейку с подзоной "
                "(E4.1..E4.9, где 1=верх-лево, 5=центр, 9=низ-право) или координаты 0..1000: [SYS_CMD: mouse_click | 520, 340]. "
                "Добавь [SYS_CMD: look_screen], чтобы проверить результат (красный крестик покажет точку клика).]"
            )
            res.followup_image = str(grid_img)
            res.followup_steps_left = ctx.steps_left - 1
            return res

        if wants_screen and ctx.steps_left > 0:
            if parsed.clean_text and getattr(host, "_interim_cb", None):
                host._interim_cb(parsed.emotion, parsed.clean_text)
            img_path = host._capture_screen()
            if not img_path:
                res.emotion, res.reply_text = "sad", "Не получилось сделать скриншот экрана..."
                return res
            action_report = "; ".join(msg for _, msg in sys_results)
            prefix = f"После действия ({action_report}) сделан контрольный скриншот. " if action_report else ""
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА: {prefix}Скриншот прикреплён. Проверь результат на экране: "
                "если всё получилось — ответь пользователю; если нужно кликнуть ещё раз — вызови [SYS_CMD: screen_grid].]"
            )
            res.followup_image = str(img_path)
            res.followup_steps_left = ctx.steps_left - 1
            return res

        # Полная переписка Telegram
        if parsed.tg_history and ctx.steps_left > 0:
            chat_name, hist_limit, hist_task = parsed.tg_history
            if not (host.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_full_history")):
                res.emotion, res.reply_text = "shy", "Включи модули Telegram и «Анализ всей переписки Telegram» в настройках!"
                return res
            if host._ensure_browser_for_tg() and not host._aborted and not host._cancel_current:
                log_cmd(f"TG_HISTORY -> «{chat_name}» (лимит={hist_limit or 'все'})")
                ok, err, lines = host._tg.read_full_chat_history(
                    chat_name,
                    limit=hist_limit,
                    cancel_check=lambda: host._aborted or host._cancel_current,
                )
                if not ok:
                    res.emotion, res.reply_text = "sad", err
                    return res
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = format_full_history_prompt(chat_name, lines, user_task=hist_task)
                res.followup_steps_left = ctx.steps_left - 1
                res.followup_include_hints = False
                return res

        # Чтение чата Telegram ([TG_READ] или [TG_MORE])
        tg_read = parsed.tg_read
        if not tg_read and parsed.tg_more and ctx.steps_left > 0:
            quoted = RE_QUOTED.search(parsed.clean_text)
            if quoted:
                tg_read = (quoted.group(1).strip(), parsed.tg_more)
            elif ctx.allow_more_retry:
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = "[СИСТЕМА: Укажи чат строго как [TG_READ: Название чата | кол-во].]"
                res.followup_steps_left = ctx.steps_left
                res.followup_allow_more_retry = False
                return res

        if tg_read and ctx.steps_left > 0:
            chat_name, limit = tg_read
            if not (host.tg_enabled and is_module_enabled("telegram")):
                res.emotion, res.reply_text = "shy", "У меня сейчас выключен модуль Telegram — включи его в настройках!"
                return res
            if host._ensure_browser_for_tg() and host._tg and not host._aborted and not host._cancel_current:
                ok, err, lines = host._tg.read_chat_messages(chat_name, limit=limit)
                if not ok:
                    res.emotion, res.reply_text = "sad", err
                    return res
                history_block = "\n".join(lines) if lines else "(нет текстовых сообщений)"
                res.followup_kind = "desktop_prompt"
                res.followup_prompt = (
                    f"[Чат «{chat_name}», {len(lines)} сообщ.]:\n{history_block}\n"
                    "Выполни следующий шаг или ответь пользователю."
                )
                res.followup_steps_left = ctx.steps_left - 1
                return res

        # Результаты команд / подтверждений
        for ok, msg in all_results:
            if isinstance(msg, str) and msg.startswith("__SHOW_ALWAYS__"):
                shown_m = msg.removeprefix("__SHOW_ALWAYS__").strip()
                if shown_m:
                    clean_text = f"{clean_text}\n\n{shown_m}" if clean_text else shown_m
            elif not ok:
                clean_text = f"{clean_text}\n({msg})" if clean_text else msg
            elif not clean_text:
                clean_text = msg

        # Запуск режима общения в Telegram
        if parsed.tg_chat_start:
            host.pending_chat_start = parsed.tg_chat_start

        # Прямые [TG_SAY] / [TG_SAY_RAW] из основного чата
        if (parsed.tg_says or parsed.tg_says_raw) and host._tg and host.tg_enabled and is_module_enabled("telegram"):
            host._emit_lamp("red")
            for s_txt in parsed.tg_says_raw:
                ok_s, err_s = host._tg.send_to_current_chat(s_txt.strip())
                if not ok_s:
                    clean_text = f"{clean_text}\n({err_s})" if clean_text else err_s
            for s_txt in parsed.tg_says:
                ok_s, err_s = host._tg.send_to_current_chat(host._format_tg_text(s_txt))
                if not ok_s:
                    clean_text = f"{clean_text}\n({err_s})" if clean_text else err_s

        # Серийная и одиночная отправка в Telegram ([TG_SEND] / [TG_SEND_RAW])
        if parsed.tg_sends and not parsed.tg_chat_start:
            if not (host.tg_enabled and is_module_enabled("telegram")):
                res.emotion, res.reply_text = "shy", "У меня сейчас выключен модуль Telegram — включи его в настройках!"
                return res
            if host._ensure_browser_for_tg():
                host._emit_lamp("red")
                sent_cnt = 0
                last_chat = ""
                last_msg = ""
                is_multi = len(parsed.tg_sends) > 1
                for idx_m, (chat_name, msg_text, is_raw) in enumerate(parsed.tg_sends):
                    if host._aborted or host._cancel_current:
                        break
                    outgoing = msg_text.strip() if is_raw else host._format_tg_text(msg_text)
                    if idx_m > 0 and chat_name.lower() == last_chat.lower():
                        ok, status_msg = host._tg.send_to_current_chat(outgoing, human_typing=is_multi)
                    else:
                        ok, status_msg = host._tg.send_message(chat_name, outgoing, human_typing=is_multi)
                    log_tg(status_msg)
                    if not ok:
                        res.emotion, res.reply_text = "sad", status_msg
                        return res
                    sent_cnt += 1
                    last_chat = chat_name
                    last_msg = msg_text
                    if is_multi and idx_m < len(parsed.tg_sends) - 1:
                        pause = random.uniform(3.8, 6.2) if ((idx_m + 1) % 5 == 0) else random.uniform(1.6, 3.4)
                        time.sleep(pause)
                report = (
                    f"(Написала в ТГ → {last_chat}: «{last_msg}»)"
                    if sent_cnt == 1
                    else f"(Отправила {sent_cnt} сообщ. в ТГ → {last_chat})"
                )
                if not clean_text:
                    clean_text = report
                elif last_chat.lower() not in clean_text.lower():
                    clean_text = f"{clean_text}\n{report}"

        # Чтение файла с ПК ([FILE_READ])
        if parsed.file_read and ctx.steps_left > 0:
            host._emit_lamp("red")
            ok_fr, content_fr, _fpath = read_file_for_llm(parsed.file_read)
            if not ok_fr:
                res.emotion, res.reply_text = "sad", content_fr
                return res
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА — Содержимое файла с ПК]:\n{content_fr}\n"
                "Проанализируй файл и ответь пользователю."
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        # Поиск файлов ([FILE_FIND])
        if parsed.file_find and ctx.steps_left > 0:
            cands = search_files_on_pc(parsed.file_find, max_results=6)
            for p_f, _sc in cands[:3]:
                remember_file_path(p_f, p_f.name, also_memory=False)
            listing = format_candidates_for_llm(parsed.file_find, cands)
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА — Поиск файлов]:\n{listing}\n"
                "Ответь пользователю или выполни нужную команду."
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        # Самосоздание модуля ([SELF_MOD_REQUEST])
        if parsed.self_mod_request and ctx.steps_left > 0:
            if not is_self_mod_enabled():
                res.emotion, res.reply_text = "shy", "Создание собственных модулей выключено в Настройках → Файлы и пути."
                return res
            ok_sm, msg_sm = host._run_self_mod_generation(parsed.self_mod_request)
            res.emotion = "happy" if ok_sm else "sad"
            res.reply_text = msg_sm
            return res

        # Чтение заметки Obsidian ([OBS_READ])
        if parsed.obs_read and ctx.steps_left > 0:
            ok_r, content_r = read_note(parsed.obs_read)
            if not ok_r:
                res.emotion, res.reply_text = "sad", content_r
                return res
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА — Заметка из Obsidian]:\n{content_r}\n"
                "Ответь пользователю на основе этой заметки."
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        # Голосовое в Telegram ([TG_VOICE])
        if parsed.tg_voice:
            chat_name, voice_text = parsed.tg_voice
            if not (host.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_voice")):
                res.emotion, res.reply_text = "shy", "Включи модули Telegram и «Голосовые в Telegram (MP3)» в настройках!"
                return res
            if host._ensure_browser_for_tg() and host._tg and host._voice_synth_cb:
                mp3_path, synth_msg = host._voice_synth_cb(voice_text, parsed.emotion)
                if not mp3_path:
                    res.emotion, res.reply_text = "sad", synth_msg
                    return res
                ok, status_msg = host._tg.send_audio_file(mp3_path, chat_name=chat_name)
                try:
                    mp3_path.unlink(missing_ok=True)
                except Exception:
                    pass
                if not ok:
                    res.emotion, res.reply_text = "sad", status_msg
                    return res
                report = f"(Отправила голосовое MP3 → {chat_name})"
                clean_text = f"{clean_text}\n{report}" if clean_text else report

        # Поиск файлов для отправки в Telegram ([TG_FILE_FIND])
        if parsed.tg_file_find and ctx.steps_left > 0:
            if not (host.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_files")):
                res.emotion, res.reply_text = "shy", "Включи модули Telegram и «Отправка файлов в Telegram» в настройках!"
                return res
            log_cmd(f"TG_FILE_FIND -> «{parsed.tg_file_find}»")
            candidates = search_files_on_pc(parsed.tg_file_find, max_results=8)
            listing = format_candidates_for_llm(parsed.tg_file_find, candidates)
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[СИСТЕМА — Поиск файлов на ПК]:\n{listing}\n"
                "Выбери подходящий файл и отправь его командой [TG_FILE: ИмяЧата | полный_путь] "
                "(или уточни у пользователя, если ничего подходящего нет)."
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        # Нативный скриншот в Telegram ([TG_SCREEN] / [TG_SCREEN_SAY])
        if parsed.tg_screen_targets or parsed.tg_screen_say:
            if not (host.tg_enabled and is_module_enabled("telegram")):
                res.emotion, res.reply_text = "shy", "Включи модуль Telegram в настройках, чтобы я могла отправлять скриншоты!"
                return res
            if host._ensure_browser_for_tg() and host._tg:
                host._emit_lamp("red")
                img_path = host._capture_screen()
                if not img_path or not img_path.is_file():
                    res.emotion, res.reply_text = "sad", "Не получилось сделать свежий скриншот экрана…"
                    return res
                target_chat_s = parsed.tg_screen_targets[0] if parsed.tg_screen_targets else None
                ok_sc, msg_sc = host._tg.send_file(img_path, chat_name=target_chat_s)
                if not ok_sc:
                    res.emotion, res.reply_text = "sad", msg_sc
                    return res
                lbl_sc = f"→ {target_chat_s}" if target_chat_s else "в текущий чат"
                report_sc = f"(Сделала свежий скриншот и отправила в ТГ {lbl_sc})"
                clean_text = f"{clean_text}\n{report_sc}" if clean_text else report_sc

        # Отправка 1..10 файлов с ПК в Telegram ([TG_FILE]) — с анти-галлюцинацией!
        if parsed.tg_files:
            if not (host.tg_enabled and is_module_enabled("telegram") and is_module_enabled("tg_files")):
                res.emotion, res.reply_text = "shy", "Включи модули Telegram и «Отправка файлов в Telegram» в настройках!"
                return res
            if host._ensure_browser_for_tg() and host._tg:
                host._emit_lamp("red")
                sent_names: list[str] = []
                last_chat_f = ""
                for idx_f, (chat_name, file_query) in enumerate(parsed.tg_files):
                    if host._aborted or host._cancel_current:
                        break
                    log_cmd(f"TG_FILE ({idx_f + 1}/{len(parsed.tg_files)}) -> чат «{chat_name}», запрос «{file_query}»")
                    best_p, candidates, honest_hint = resolve_tg_file_honest(file_query, created_files=created_files)
                    if not best_p or not candidates:
                        if ctx.steps_left > 0:
                            res.followup_kind = "desktop_prompt"
                            res.followup_prompt = (
                                f"[СИСТЕМА — Ошибка отправки файла в «{chat_name}»]: {honest_hint} "
                                "Если нужный файл есть в списке выше — отправь его точным именем через [TG_FILE: ИмяЧата | точный_путь]. "
                                "Если файла нет — честно скажи об этом пользователю."
                            )
                            res.followup_steps_left = ctx.steps_left - 1
                            return res
                        res.emotion, res.reply_text = "sad", honest_hint
                        return res
                    best_path, best_score = candidates[0]
                    ambiguous = (
                        len(parsed.tg_files) == 1
                        and len(candidates) > 1
                        and best_score < 50
                        and (best_score - candidates[1][1]) < 8
                        and ctx.steps_left > 0
                    )
                    if ambiguous:
                        listing = format_candidates_for_llm(file_query, candidates)
                        res.followup_kind = "desktop_prompt"
                        res.followup_prompt = (
                            f"[СИСТЕМА — Найдено несколько файлов для чата «{chat_name}»]:\n{listing}\n"
                            f"Выбери самый подходящий и отправь строго командой [TG_FILE: {chat_name} | полный_путь]."
                        )
                        res.followup_steps_left = ctx.steps_left - 1
                        return res
                    target_ch = None if (idx_f > 0 and chat_name.lower() == last_chat_f.lower()) else chat_name
                    ok, status_msg = host._tg.send_file(best_path, chat_name=target_ch)
                    if not ok:
                        res.emotion, res.reply_text = "sad", status_msg
                        return res
                    sent_names.append(best_path.name)
                    last_chat_f = chat_name
                    if idx_f < len(parsed.tg_files) - 1:
                        time.sleep(1.2)
                if sent_names:
                    report = (
                        f"(Отправила файл «{sent_names[0]}» → {last_chat_f})"
                        if len(sent_names) == 1
                        else f"(Отправила {len(sent_names)} файла в {last_chat_f}: {', '.join(sent_names)})"
                    )
                    clean_text = f"{clean_text}\n{report}" if clean_text else report

        # Повторный шаг ([SYS_CMD: next])
        if next_hint is not None and ctx.steps_left > 0 and not host._aborted and not host._cancel_current:
            host._emit_lamp("yellow")
            if clean_text and getattr(host, "_interim_cb", None):
                host._interim_cb(parsed.emotion, clean_text)
            res.followup_kind = "desktop_prompt"
            res.followup_prompt = (
                f"[Следующий шаг: {next_hint}]"
                if next_hint
                else "[Следующий шаг: продолжи мысль, проверь результат или выполни действие.]"
            )
            res.followup_steps_left = ctx.steps_left - 1
            return res

        res.reply_text = "" if parsed.is_silent else clean_text
        return res

    # --- Завершение для режима общения Telegram Web (tg_web) ---

    def _finish_tg_web(
        self,
        parsed,
        ctx: ExecutionContext,
        res: ExecutionResult,
        all_results: list[tuple[bool, str]],
        sys_results: list[tuple[bool, str]],
        wants_note_list: bool,
        wants_screen: bool,
        wants_grid: bool,
        next_hint: str | None,
        extra_notes: list[str],
        created_files: dict[str, Path],
    ) -> ExecutionResult:
        host = self._host
        chat_name = ctx.chat_name
        step_notes: list[str] = []
        llm_feedbacks: list[str] = []

        for ok_r, msg_r in all_results:
            if isinstance(msg_r, str) and msg_r.startswith("__LLM_FEEDBACK__"):
                llm_feedbacks.append(msg_r.removeprefix("__LLM_FEEDBACK__"))
            elif isinstance(msg_r, str) and msg_r.startswith("__SUMMARY_READY__"):
                llm_feedbacks.append(msg_r.removeprefix("__SUMMARY_READY__"))
            elif isinstance(msg_r, str) and msg_r.startswith("__SC_LIKES_LIST__"):
                llm_feedbacks.append(msg_r.removeprefix("__SC_LIKES_LIST__"))
            elif isinstance(msg_r, str) and msg_r.startswith("__SHOW_ALWAYS__"):
                step_notes.append(msg_r.removeprefix("__SHOW_ALWAYS__"))
            else:
                step_notes.append(f"Команда: {msg_r}")

        step_notes.extend(n for n in extra_notes if n)
        if wants_note_list:
            step_notes.append(format_notes_block(only_active=False))

        # Продление таймера режима общения прямо из чата
        if parsed.tg_chat_start and ctx.allow_commands:
            ext_chat, ext_min = parsed.tg_chat_start
            host.pending_chat_start = (ext_chat or chat_name, ext_min or 10)
            step_notes.append(f"Таймер общения в «{ext_chat or chat_name}» установлен на {ext_min or 10} мин.")
            log_tg(f"Продление режима общения -> «{ext_chat or chat_name}» на {ext_min or 10} мин")

        tg_read = parsed.tg_read
        if not tg_read and parsed.tg_more:
            tg_read = (chat_name, max(10, min(500, parsed.tg_more)))

        sent_summaries: list[str] = []
        missing_file_feedback: list[str] = []
        will_fetch_more = bool(
            ctx.steps_left > 0
            and (
                parsed.tg_history
                or tg_read
                or parsed.tg_file_find
                or parsed.file_read
                or parsed.file_find
                or parsed.obs_read
                or wants_screen
                or wants_grid
                or wants_note_list
                or bool(llm_feedbacks)
            )
        )

        # 1. [TG_SEND] / [TG_SEND_RAW] (в другой чат с возвратом обратно, или в текущий)
        if parsed.tg_sends and host._tg and not host._aborted and not host._cancel_current:
            for target_send, msg_text, is_raw in parsed.tg_sends:
                outgoing = msg_text.strip() if is_raw else host._format_tg_text(msg_text)
                if target_send.lower() != chat_name.lower():
                    if ctx.from_owner:
                        ok, status_msg = host._tg.send_message(target_send, outgoing, return_to=chat_name)
                        log_tg(status_msg)
                        step_notes.append(f"Отправка в «{target_send}»: {status_msg}")
                        time.sleep(0.4)
                else:
                    ok, _ = host._tg.send_to_current_chat(outgoing)
                    if ok:
                        sent_summaries.append(msg_text)

        # 2. [TG_SAY] и [TG_SAY_RAW] в текущий чат (не отправляем до промежуточной выгрузки, чтобы не было двойного ответа)
        if parsed.tg_says and not will_fetch_more and host._tg and not host._aborted and not host._cancel_current:
            merged_say = "\n".join(s.strip() for s in parsed.tg_says if s.strip())
            if merged_say:
                time.sleep(random.uniform(0.7, 1.5))
                r_mid = getattr(host._tg, "_reply_target_mid", 0)
                ok, err = host._tg.send_to_current_chat(host._format_tg_text(merged_say), reply_to_mid=r_mid)
                if ok:
                    host._tg._reply_target_mid = 0
                    log_tg(f"Out/{chat_name}: {merged_say}")
                    sent_summaries.append(merged_say)
                    step_notes.append(f"Отправлено в чат: «{merged_say}».")
                else:
                    step_notes.append(f"Ошибка отправки: {err}")

        if parsed.tg_says_raw and not will_fetch_more and host._tg and not host._aborted and not host._cancel_current:
            merged_raw = "\n".join(s.strip() for s in parsed.tg_says_raw if s.strip())
            if merged_raw:
                time.sleep(random.uniform(0.6, 1.2))
                r_mid = getattr(host._tg, "_reply_target_mid", 0)
                ok, err = host._tg.send_to_current_chat(merged_raw, reply_to_mid=r_mid)
                if ok:
                    host._tg._reply_target_mid = 0
                    sent_summaries.append(merged_raw)
                    step_notes.append(f"Отправлено без тега: «{merged_raw}».")
                else:
                    step_notes.append(f"Ошибка отправки: {err}")

        # 3. Нативный скриншот в чат ([TG_SCREEN] / [TG_SCREEN_SAY]) — только от хозяина
        if (
            (parsed.tg_screen_say or parsed.tg_screen_targets)
            and ctx.from_owner
            and host._tg
            and not host._aborted
            and not host._cancel_current
        ):
            img_p = host._capture_screen()
            if img_p and img_p.is_file():
                t_ch = parsed.tg_screen_targets[0] if parsed.tg_screen_targets else None
                if t_ch and (t_ch.lower() in PLACEHOLDER_CHATS or t_ch.lower() == chat_name.lower()):
                    t_ch = None
                ok_s, msg_s = host._tg.send_file(img_p, chat_name=t_ch, return_to=chat_name if t_ch else None)
                step_notes.append(msg_s)
                if ok_s:
                    sent_summaries.append("[Скриншот экрана]")
            else:
                step_notes.append("Не удалось сделать свежий скриншот экрана.")

        # 4. Отправка файлов с ПК в чат ([TG_FILE]) — строго честно, без подстановки случайного файла!
        if (
            parsed.tg_files
            and ctx.from_owner
            and is_module_enabled("tg_files")
            and host._tg
            and not host._aborted
            and not host._cancel_current
        ):
            for f_chat, f_query in parsed.tg_files:
                if host._aborted or host._cancel_current:
                    break
                best_path, _cands, honest_hint = resolve_tg_file_honest(f_query, created_files=created_files)
                if not best_path or not best_path.is_file():
                    log_tg(f"File/{chat_name}: {honest_hint}")
                    step_notes.append(honest_hint)
                    missing_file_feedback.append(honest_hint)
                    continue
                t_ch = (
                    None
                    if (not f_chat or f_chat.lower() == chat_name.lower() or f_chat.lower() in PLACEHOLDER_CHATS)
                    else f_chat
                )
                ok_f, msg_f = host._tg.send_file(best_path, chat_name=t_ch, return_to=chat_name if t_ch else None)
                log_tg(f"File/{chat_name}: {msg_f}")
                step_notes.append(msg_f)
                if ok_f:
                    sent_summaries.append(f"[Файл: {best_path.name}]")

        # 5. Inline-боты (@gif/@pic/@vid/@sticker/@wiki)
        if parsed.tg_inlines and host._tg and not host._aborted and not host._cancel_current:
            for inline_cmd in parsed.tg_inlines:
                ok, msg = host._tg.send_inline_query(inline_cmd)
                step_notes.append(msg)
                if ok:
                    sent_summaries.append(f"[{inline_cmd}]")

        # 6. Голосовые MP3 ([TG_VOICE_SAY] и [TG_VOICE])
        if (
            parsed.tg_voice_says
            and is_module_enabled("tg_voice")
            and host._tg
            and host._voice_synth_cb
            and not host._aborted
            and not host._cancel_current
        ):
            for v_text in parsed.tg_voice_says:
                mp3_path, synth_msg = host._voice_synth_cb(v_text, parsed.emotion)
                if mp3_path:
                    ok, msg = host._tg.send_audio_file(mp3_path)
                    try:
                        mp3_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    step_notes.append(msg)
                    if ok:
                        sent_summaries.append("[Голосовое MP3]")
                else:
                    step_notes.append(synth_msg)

        if (
            parsed.tg_voice
            and ctx.from_owner
            and is_module_enabled("tg_voice")
            and host._tg
            and host._voice_synth_cb
            and not host._aborted
            and not host._cancel_current
        ):
            v_chat, v_text = parsed.tg_voice
            mp3_path, synth_msg = host._voice_synth_cb(v_text, parsed.emotion)
            if mp3_path:
                t_ch = None if v_chat.lower() == chat_name.lower() else v_chat
                ok, msg = host._tg.send_audio_file(mp3_path, chat_name=t_ch, return_to=chat_name if t_ch else None)
                try:
                    mp3_path.unlink(missing_ok=True)
                except Exception:
                    pass
                step_notes.append(msg)
                if ok:
                    sent_summaries.append("[Голосовое MP3]")
            else:
                step_notes.append(synth_msg)

        # Авто-next при обещании проверить/глянуть
        if (
            next_hint is None
            and not will_fetch_more
            and ctx.steps_left > 0
            and parsed.tg_says
            and any(has_promise_check(s) for s in parsed.tg_says)
        ):
            next_hint = "Ты только что пообещала уточнить/проверить информацию — дай точный ответ в чат через [TG_SAY: ...]."
            log_tg("Авто-next: обнаружено обещание уточнить информацию.")

        # Анти-дубль: если ответ уже улетел в чат и нет промежуточной выгрузки — отменяем лишний next
        if (
            sent_summaries
            and next_hint is not None
            and not will_fetch_more
            and not missing_file_feedback
            and not any(has_promise_check(s) for s in sent_summaries)
        ):
            log_tg(f"Отменён лишний next ({next_hint}) — ответ в чат уже отправлен.")
            next_hint = None

        stopping = bool(host.pending_stop_tg or host.pending_shutdown)

        def _make_tg_followup(extra_parts: list[str], history_ov: list[str] | None = None, img: str | None = None) -> ExecutionResult:
            merged = "\n\n".join(p for p in (ctx.extra_context, *extra_parts) if p).strip()
            res.followup_kind = "tg_followup"
            res.followup_history = history_ov if history_ov is not None else ctx.history
            res.followup_extra_context = merged
            res.followup_image = img
            res.followup_steps_left = ctx.steps_left - 1
            res.sent_summaries = sent_summaries
            res.step_notes = step_notes
            return res

        # 7. Followup-ветки для tg_web
        if not stopping and ctx.steps_left > 0:
            if ctx.allow_commands and (wants_screen or wants_grid):
                time.sleep(0.3)
                img_path = host._capture_screen()
                if wants_grid and img_path:
                    zoom_cell = self._pending_zoom_cell
                    self._pending_zoom_cell = None
                    if zoom_cell:
                        img_path, z_msg = host._screen_ctrl.draw_zoom_on_image(img_path, zoom_cell)
                        step_notes.append(z_msg)
                    else:
                        img_path = host._screen_ctrl.draw_grid_on_image(img_path)
                if img_path:
                    return _make_tg_followup(step_notes, img=str(img_path))

            if missing_file_feedback:
                return _make_tg_followup(
                    step_notes
                    + [
                        "Файл не был отправлен (см. выше). Если нужный файл есть в реальном списке — отправь его "
                        "точным именем через [TG_FILE: ...], иначе честно сообщи об этом через [TG_SAY: ...]."
                    ]
                )

            if parsed.tg_file_find and ctx.from_owner and host._tg and is_module_enabled("tg_files"):
                log_tg(f"TG_FILE_FIND -> «{parsed.tg_file_find}»")
                cands_ff = search_files_on_pc(parsed.tg_file_find, max_results=8)
                step_notes.append(format_candidates_for_llm(parsed.tg_file_find, cands_ff))
                return _make_tg_followup(step_notes)

            if parsed.file_read and ctx.from_owner:
                ok_fr, content_fr, _fp = read_file_for_llm(parsed.file_read)
                step_notes.append(content_fr)
                return _make_tg_followup(step_notes)

            if parsed.file_find and ctx.from_owner:
                cands_ff = search_files_on_pc(parsed.file_find, max_results=6)
                step_notes.append(format_candidates_for_llm(parsed.file_find, cands_ff))
                return _make_tg_followup(step_notes)

            if parsed.obs_read and ctx.from_owner:
                _ok_or, content_or = read_note(parsed.obs_read)
                step_notes.append(content_or)
                return _make_tg_followup(step_notes)

            if llm_feedbacks:
                return _make_tg_followup(step_notes + llm_feedbacks)

            if parsed.tg_history and host._tg and is_module_enabled("tg_full_history"):
                target_chat, hist_limit, hist_task = parsed.tg_history
                same_chat = target_chat.lower() == chat_name.lower()
                if same_chat or ctx.from_owner:
                    log_tg(f"TG_HISTORY -> «{target_chat}» (лимит={hist_limit or 'все'})")
                    ok, err, lines = host._tg.read_full_chat_history(
                        target_chat,
                        limit=hist_limit,
                        return_to=None if same_chat else chat_name,
                        scroll_back_to_bottom=True,
                    )
                    if ok:
                        step_notes.append(format_full_history_prompt(target_chat, lines, user_task=hist_task))
                    else:
                        step_notes.append(f"Не удалось выгрузить переписку «{target_chat}»: {err}")
                    return _make_tg_followup(step_notes)

            if tg_read and host._tg:
                target_chat, limit = tg_read
                if target_chat.lower() == chat_name.lower():
                    if limit > 30:
                        ok, err, deeper = host._tg.read_full_chat_history(
                            chat_name, limit=limit, scroll_back_to_bottom=True
                        )
                        if not ok:
                            deeper = host._tg.get_recent_history(limit=30)
                            step_notes.append(err)
                    else:
                        deeper = host._tg.get_recent_history(limit=max(10, limit))
                        if len(deeper) < limit:
                            ok, _err, scrolled = host._tg.read_full_chat_history(
                                chat_name, limit=limit, scroll_back_to_bottom=True
                            )
                            if ok and len(scrolled) > len(deeper):
                                deeper = scrolled
                    return _make_tg_followup(step_notes, history_ov=deeper)

                if ctx.from_owner:
                    ok, err, lines = host._tg.read_chat_messages(target_chat, limit=limit, return_to=chat_name)
                    if ok:
                        block = "\n".join(lines) if lines else "(нет текстовых сообщений)"
                        step_notes.append(f"Чат «{target_chat}» ({len(lines)} сообщ.):\n{block}")
                    else:
                        step_notes.append(f"Не удалось прочитать «{target_chat}»: {err}")
                    return _make_tg_followup(step_notes)

            if ctx.allow_commands and (next_hint is not None or wants_note_list):
                host._emit_lamp("yellow")
                if next_hint is not None:
                    step_notes.append(f"Следующий шаг: {next_hint or 'продолжи/дай другой вариант'}.")
                return _make_tg_followup(step_notes)

        res.sent_summaries = sent_summaries
        res.step_notes = step_notes
        if sent_summaries:
            res.reply_text = f"[{chat_name}] {' '.join(sent_summaries)}"
        elif step_notes:
            res.reply_text = f"[{chat_name}] {step_notes[-1]}"
        else:
            res.emotion = "neutral"
            res.reply_text = ""
        return res
