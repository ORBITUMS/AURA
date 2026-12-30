"""[Модуль] Семантический поиск по памяти и Obsidian (Semantic Memory) — AURA 5.9.1:
- Zero-dependency TF-IDF + символьные триграммы + мягкий русский стеммер (работает мгновенно на CPU без моделей).
- Ищет по смыслу и морфологии 5–10 самых релевантных фактов из memory.json, global_memory.json
  и заметок Obsidian Vault (.md), экономя токены и не забывая старые детали."""

import math
from pathlib import Path
import re

from core.memory import load_global_memory, load_memory
from core.module_manager import is_module_enabled
from core.settings import load_settings

MODULE_META = {
    "id": "semantic_memory",
    "title": "Семантический поиск по памяти + Obsidian",
    "description": "Подбирает по смыслу самые релевантные факты из memory.json, global_memory.json и Obsidian Vault, экономя токены.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Семантический поиск по памяти и Obsidian",
    "guide_body": (
        "Вместо того чтобы загружать всю память и все заметки целиком, модуль автоматически находит 5–8 самых подходящих фактов "
        "из memory.json, global_memory.json и твоего Obsidian Vault под текущий вопрос.\n"
        "• Учитывает русские окончания и опечатки (через триграммы и стемминг).\n"
        "• Можно также спросить напрямую: «найди в памяти и обсидиане всё про ...»."
    ),
    "prompt_hint": (
        "Семантический поиск по всей памяти и Obsidian: [SYS_CMD: semantic_search | поисковый запрос]."
    ),
    "settings": [
        {
            "key": "sem_mem_top_k",
            "label": "Сколько релевантных фрагментов подмешивать в контекст",
            "type": "choice",
            "default": 6,
            "options": [(4, "4 (экономно)"), (6, "6 (стандарт)"), (10, "10 (подробно)")],
        },
        {
            "key": "sem_mem_include_obsidian",
            "label": "Искать также по заметкам Obsidian Vault",
            "type": "bool",
            "default": True,
        },
    ],
}

_STOP_WORDS = {
    "что", "как", "где", "когда", "почему", "зачем", "это", "вот", "для", "или", "под", "над",
    "про", "при", "без", "уже", "еще", "ещё", "там", "тут", "здесь", "меня", "тебя", "мне",
    "мой", "моя", "моё", "мои", "твой", "наш", "ваш", "его", "она", "они", "мы", "вы",
    "the", "and", "for", "with", "that", "this", "from", "have", "are", "was",
}
_RU_ENDINGS = (
    "иями", "ями", "ами", "ого", "его", "ому", "ему", "ыми", "ими", "ость", "ение", "ание",
    "ов", "ев", "ей", "ой", "ий", "ый", "ая", "яя", "ое", "ее", "ые", "ие", "ам", "ям",
    "ом", "ем", "ах", "ях", "ую", "юю", "ть", "ся", "сь", "а", "я", "о", "е", "и", "ы", "у", "ю",
)


def _stem_word(word: str) -> str:
    w = word.lower().replace("ё", "е")
    if len(w) <= 3:
        return w
    for end in _RU_ENDINGS:
        if len(w) - len(end) >= 3 and w.endswith(end):
            return w[: -len(end)]
    return w


def _extract_features(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-zа-яё0-9_]{2,}", (text or "").lower()) if w not in _STOP_WORDS]
    feats: list[str] = []
    for w in words:
        st = _stem_word(w)
        feats.append(f"w:{st}")
        if len(st) >= 4:
            for i in range(len(st) - 2):
                feats.append(f"g:{st[i:i+3]}")
    return feats


def _collect_obsidian_chunks(max_files: int = 120) -> list[tuple[str, str]]:
    """Собирает пары (source_label, text_chunk) из Obsidian Vault, если путь настроен."""
    try:
        from modules.obsidian_sync import get_obsidian_config

        cfg = get_obsidian_config()
        vpath = Path(str(cfg.get("vault_path") or "")).expanduser()
        if not vpath.is_dir():
            return []
    except Exception:
        return []

    chunks: list[tuple[str, str]] = []
    count = 0
    for md in vpath.rglob("*.md"):
        if count >= max_files:
            break
        if any(part.startswith(".") for part in md.parts):
            continue
        try:
            if md.stat().st_size > 120_000:
                continue
            raw = md.read_text(encoding="utf-8", errors="ignore").strip()
            if not raw:
                continue
            count += 1
            rel = md.relative_to(vpath)
            # Режем по заголовкам или абзацам ~450 симв.
            paras = [p.strip() for p in re.split(r"\n{2,}", raw) if len(p.strip()) >= 15]
            for p_txt in paras[:12]:
                chunks.append((f"Obsidian:{rel}", p_txt[:420]))
        except Exception:
            continue
    return chunks


def semantic_search_memory(query: str, top_k: int | None = None, include_obsidian: bool | None = None) -> list[tuple[float, str, str]]:
    """Возвращает top_k наиболее релевантных записей: [(score, source, text)]."""
    q_feats = _extract_features(query)
    if not q_feats:
        return []

    s = load_settings()
    k = top_k if top_k is not None else int(s.get("sem_mem_top_k", 6))
    inc_obs = include_obsidian if include_obsidian is not None else bool(s.get("sem_mem_include_obsidian", True))

    docs: list[tuple[str, str]] = []
    for idx, fact in enumerate(load_global_memory(), start=1):
        docs.append((f"Global#G{idx}", fact))
    for idx, fact in enumerate(load_memory(), start=1):
        docs.append((f"Memory#{idx}", fact))
    if inc_obs:
        docs.extend(_collect_obsidian_chunks())

    if not docs:
        return []

    # Вычисляем DF по корпусу документов
    doc_feats: list[list[str]] = [_extract_features(txt) for _src, txt in docs]
    df: dict[str, int] = {}
    for flist in doc_feats:
        for f in set(flist):
            df[f] = df.get(f, 0) + 1

    n_docs = len(docs)
    q_weights: dict[str, float] = {}
    for f in q_feats:
        idf = math.log((n_docs + 1.0) / (df.get(f, 0) + 1.0)) + 1.0
        w_boost = 2.2 if f.startswith("w:") else 0.7
        q_weights[f] = q_weights.get(f, 0.0) + idf * w_boost

    q_norm = math.sqrt(sum(v * v for v in q_weights.values())) or 1.0

    scored: list[tuple[float, str, str]] = []
    for (src, txt), flist in zip(docs, doc_feats):
        if not flist:
            continue
        tf: dict[str, int] = {}
        for f in flist:
            tf[f] = tf.get(f, 0) + 1

        dot = 0.0
        d_norm_sq = 0.0
        for f, cnt in tf.items():
            idf = math.log((n_docs + 1.0) / (df.get(f, 0) + 1.0)) + 1.0
            w_boost = 2.2 if f.startswith("w:") else 0.7
            dw = (1.0 + math.log(cnt)) * idf * w_boost
            d_norm_sq += dw * dw
            if f in q_weights:
                dot += dw * q_weights[f]

        if dot <= 0.0:
            continue
        cos = dot / (math.sqrt(d_norm_sq) * q_norm)
        if cos >= 0.14:
            scored.append((cos, src, txt))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[: max(1, int(k))]


def build_semantic_context_block(query: str) -> str:
    """Компактная врезка релевантных фактов и заметок Obsidian для промпта."""
    if not is_module_enabled("semantic_memory"):
        return ""
    hits = semantic_search_memory(query)
    if not hits:
        return ""
    lines = [f"[{src}] {txt}" for _sc, src, txt in hits]
    return "[Семантический контекст памяти/Obsidian]: " + " | ".join(lines)


def execute_semantic_search(query: str) -> tuple[bool, str]:
    if not is_module_enabled("semantic_memory"):
        return False, "Модуль «Семантический поиск по памяти + Obsidian» выключен."
    hits = semantic_search_memory(query, top_k=8)
    if not hits:
        return True, f"По запросу «{query}» в памяти и Obsidian ничего релевантного не нашлось."
    lines = [f"Нашла в памяти и Obsidian по запросу «{query}»:"]
    for sc, src, txt in hits:
        lines.append(f"• [{src}] ({int(sc * 100)}%) {txt}")
    return True, "\n".join(lines)
