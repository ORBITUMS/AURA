import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path
from typing import Callable

import numpy as np
import pygame
import soundfile as sf
import torch
from num2words import num2words

from config import (
    BASE_DIR,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MODEL_ID,
    ELEVENLABS_VOICE_ID,
    FISH_API_KEY,
    FISH_VOICE_ID,
    MODELS_DIR,
    RVC_DIR,
    RVC_INDEX_RATE,
    RVC_PITCH_SHIFT,
    SILERO_MODEL_URL,
    SILERO_SAMPLE_RATE,
    TTS_BACKEND,
)
from core.settings import load_settings, update_settings

_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

SILERO_PRESETS: dict[str, tuple[str, str, str | None]] = {
    "raw": ("Обычный (Xenia, без фильтров)", "xenia", None),
    "soft": (
        "Нежный (Xenia, мягкий)",
        "xenia",
        "equalizer=f=3200:t=q:w=1.4:g=-3.5,equalizer=f=220:t=q:w=1.2:g=2.0,lowpass=f=8800",
    ),
    "anime": (
        "Аниме-фильтр (Xenia, выше)",
        "xenia",
        "asetrate=50880,aresample=48000,atempo=0.9434,equalizer=f=3000:t=q:w=1.5:g=-3.0,lowpass=f=9000",
    ),
    "baya": (
        "Спокойный (Baya, тёплый)",
        "baya",
        "equalizer=f=3000:t=q:w=1.4:g=-2.5,equalizer=f=240:t=q:w=1.2:g=1.5,lowpass=f=9200",
    ),
}

_SHY_FX = "equalizer=f=3200:t=q:w=1.4:g=-4.0,equalizer=f=220:t=q:w=1.2:g=2.5,lowpass=f=8000,volume=-1.8dB"
_LOVE_FX = "equalizer=f=3000:t=q:w=1.5:g=-2.0,equalizer=f=4800:t=q:w=1.2:g=2.0,equalizer=f=240:t=q:w=1.2:g=1.5,lowpass=f=9800,volume=0.6dB"

EMOTION_FX: dict[str, str | None] = {
    "neutral": None,
    "happy": "volume=0.5dB",
    "angry": "equalizer=f=2800:t=q:w=1.4:g=1.5,volume=0.8dB",
    "shy": _SHY_FX,
    "sad": _SHY_FX,
    "love": _LOVE_FX,
    "surprised": _LOVE_FX,
    "wink": _LOVE_FX,
}

_RE_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_RE_BRACKETS = re.compile(r"\[[A-Za-z_]+(?::[^\]]*)?\]")
_RE_ASTERISKS = re.compile(r"\*[^*]+\*")
_RE_SPACES = re.compile(r"\s+")
_RE_DIGITS = re.compile(r"\d+")
_RE_NON_RU = re.compile(r"[^а-яА-ЯёЁ\s.,!?;:\-—…]")
_RE_TAG_SAFE = re.compile(r"[^a-zA-Z0-9_]+")


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def discover_rvc_models() -> dict[str, tuple[str, Path]]:
    models: dict[str, tuple[str, Path]] = {}
    RVC_DIR.mkdir(parents=True, exist_ok=True)
    for pth in sorted(p for p in RVC_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".pth"):
        rel = pth.relative_to(RVC_DIR)
        key = f"rvc:{rel.as_posix()}"
        parts = list(rel.parent.parts) + [pth.stem]
        label = "RVC: " + " / ".join(p for p in parts if p and p != ".")
        models[key] = (label, pth)
    return models


def split_into_sentences(text: str) -> list[str]:
    """Режет текст на предложения, склеивая слишком короткие обрывки (<18 символов)."""
    raw_parts = [p.strip() for p in _RE_SENTENCE.split(text) if p.strip()]
    if len(raw_parts) <= 1:
        return raw_parts

    merged: list[str] = []
    for part in raw_parts:
        if merged and len(merged[-1]) < 18:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    if len(merged) > 1 and len(merged[-1]) < 12:
        merged[-2] = f"{merged[-2]} {merged[-1]}"
        merged.pop()
    return merged


class VoiceEngine:
    def __init__(self, on_speaking_changed: Callable[[bool], None] | None = None):
        pygame.mixer.init()
        self._tmp_dir = Path(tempfile.gettempdir())
        self._synth_lock = threading.Lock()
        self._model = None
        self._rvc = None
        self._rvc_tags: set[str] = set()
        self._ready = threading.Event()
        self._ffmpeg = shutil.which("ffmpeg")
        self._gen_id = 0
        self._on_speaking_changed = on_speaking_changed

        self.muted = False
        self.volume = 100
        self.rvc_pitch = RVC_PITCH_SHIFT
        self.emotion_fx_enabled = True

        rvc_models = discover_rvc_models()
        self.preset = next(iter(rvc_models), "raw")
        self._load_settings()

        if TTS_BACKEND == "silero":
            threading.Thread(target=self._load_silero, daemon=True).start()
        else:
            self._ready.set()
            print(f"[TTS] Движок: {TTS_BACKEND}")

    def _emit_speaking(self, speaking: bool) -> None:
        if self._on_speaking_changed:
            try:
                self._on_speaking_changed(speaking)
            except Exception:
                pass

    def _load_settings(self) -> None:
        data = load_settings()
        saved_preset = data.get("preset")
        available = dict(self.get_presets())
        if saved_preset in available:
            self.preset = saved_preset
        self.muted = bool(data.get("muted", False))
        self.volume = max(0, min(100, int(data.get("voice_volume", 100))))
        self.rvc_pitch = max(-12, min(12, int(data.get("rvc_pitch", RVC_PITCH_SHIFT))))
        self.emotion_fx_enabled = bool(data.get("emotion_fx", True))
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.set_volume(self.volume / 100.0)
        except Exception:
            pass

    def get_presets(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for key, (label, _) in discover_rvc_models().items():
            items.append((key, label))
        for key, (label, _, _) in SILERO_PRESETS.items():
            items.append((key, label))
        return items

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        update_settings(muted=self.muted)
        if self.muted:
            self._gen_id += 1
            self._emit_speaking(False)
            try:
                if pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
            except Exception:
                pass

    def set_volume(self, volume: int) -> None:
        self.volume = max(0, min(100, int(volume)))
        update_settings(voice_volume=self.volume)
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.set_volume(self.volume / 100.0)
        except Exception:
            pass
        print(f"[TTS] Громкость голоса: {self.volume}%")

    def set_rvc_pitch(self, pitch: int) -> None:
        self.rvc_pitch = max(-12, min(12, int(pitch)))
        update_settings(rvc_pitch=self.rvc_pitch)
        with self._synth_lock:
            self._rvc_tags.clear()
        print(f"[TTS] Тон RVC (pitch): {self.rvc_pitch:+d}")

    def set_emotion_fx(self, enabled: bool) -> None:
        self.emotion_fx_enabled = bool(enabled)
        update_settings(emotion_fx=self.emotion_fx_enabled)
        print(f"[TTS] Эффекты эмоций: {'вкл' if self.emotion_fx_enabled else 'выкл'}")

    def set_preset(self, preset_key: str) -> None:
        all_presets = dict(self.get_presets())
        if preset_key in all_presets:
            self.preset = preset_key
            update_settings(preset=self.preset)
            print(f"[TTS] Пресет голоса: {all_presets[preset_key]}")

    def stop(self) -> None:
        self._gen_id += 1
        self.muted = True
        self._emit_speaking(False)
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
                pygame.mixer.quit()
        except Exception:
            pass

    def _load_silero(self) -> None:
        try:
            MODELS_DIR.mkdir(parents=True, exist_ok=True)
            model_path = MODELS_DIR / "v4_ru.pt"
            if not model_path.exists():
                print("[TTS] Скачиваю локальную модель Silero TTS...")
                torch.hub.download_url_to_file(SILERO_MODEL_URL, str(model_path))

            torch.set_num_threads(4)
            importer = torch.package.PackageImporter(str(model_path))
            model = importer.load_pickle("tts_models", "model")
            model.to(torch.device("cpu"))
            self._model = model
            all_presets = dict(self.get_presets())
            print(f"[TTS] Silero готов (пресет: {all_presets.get(self.preset, self.preset)})")
        except Exception as e:
            print(f"[TTS] Ошибка загрузки Silero: {e}")
        finally:
            self._ready.set()

    def _ensure_rvc_tag(self, preset_key: str) -> str | None:
        rvc_models = discover_rvc_models()
        entry = rvc_models.get(preset_key)
        if not entry:
            return None

        label, pth_path = entry
        tag = _RE_TAG_SAFE.sub("_", f"{preset_key}_p{self.rvc_pitch}")

        try:
            if self._rvc is None:
                if not hasattr(torch.jit, "script"):
                    torch.jit.script = lambda fn, *args, **kwargs: fn
                if not hasattr(torch.jit, "ignore"):
                    torch.jit.ignore = lambda fn, *args, **kwargs: fn
                if not getattr(torch.load, "_rvc_patched", False):
                    _orig_load = torch.load

                    def _compat_load(*args, **kwargs):
                        kwargs.setdefault("weights_only", False)
                        return _orig_load(*args, **kwargs)

                    _compat_load._rvc_patched = True
                    torch.load = _compat_load

                from infer_rvc_python import BaseLoader

                rmvpe_local = BASE_DIR / "rmvpe.pt"
                rmvpe_arg = str(rmvpe_local) if rmvpe_local.exists() else None

                print("[TTS] Инициализирую движок RVC...")
                self._rvc = BaseLoader(only_cpu=True, hubert_path=None, rmvpe_path=rmvpe_arg)

            if tag not in self._rvc_tags:
                index_files = sorted(pth_path.parent.glob("*.index"))
                index_file = str(index_files[0]) if index_files else ""

                print(f"[TTS] Загружаю {label} (pitch={self.rvc_pitch:+d})...")
                self._rvc.apply_conf(
                    tag=tag,
                    file_model=str(pth_path),
                    pitch_algo="rmvpe+",
                    pitch_lvl=self.rvc_pitch,
                    file_index=index_file,
                    index_influence=RVC_INDEX_RATE if index_file else 0.0,
                    respiration_median_filtering=3,
                    envelope_ratio=0.25,
                    consonant_breath_protection=0.5,
                )
                self._rvc_tags.add(tag)
                print(f"[TTS] Готово: {label}")

            return tag
        except Exception as e:
            print(f"[TTS] Ошибка инициализации RVC ({label}): {e}")
            return None

    def _clean_common(self, text: str) -> str:
        text = _RE_BRACKETS.sub("", text)
        text = _RE_ASTERISKS.sub("", text)
        return _RE_SPACES.sub(" ", text).strip()

    def _prepare_silero_text(self, text: str) -> str:
        def replace_num(match: re.Match) -> str:
            try:
                return num2words(int(match.group()), lang="ru")
            except Exception:
                return ""

        text = _RE_DIGITS.sub(replace_num, text)
        text = _RE_NON_RU.sub(" ", text)
        text = _RE_SPACES.sub(" ", text).strip()
        if text and text[-1] not in ".!?…":
            text += "."
        return text

    def _run_ffmpeg_filter(self, src: Path, dst: Path, filter_chain: str) -> Path:
        if not filter_chain or not self._ffmpeg:
            return src
        res = subprocess.run(
            [self._ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-af", filter_chain, str(dst)],
            check=False,
            creationflags=_SUBPROCESS_FLAGS,
        )
        return dst if res.returncode == 0 and dst.exists() else src

    def _synth_chunk(self, chunk_text: str, emotion: str, stem: str) -> Path | None:
        if TTS_BACKEND == "elevenlabs":
            if not ELEVENLABS_API_KEY:
                raise ValueError("Не указан ELEVENLABS_API_KEY в config.py")
            out_mp3 = self._tmp_dir / f"{stem}.mp3"
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
            payload = json.dumps(
                {
                    "text": chunk_text,
                    "model_id": ELEVENLABS_MODEL_ID,
                    "voice_settings": {
                        "stability": 0.42,
                        "similarity_boost": 0.80,
                        "style": 0.35,
                        "use_speaker_boost": True,
                    },
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "xi-api-key": ELEVENLABS_API_KEY,
                    "Content-Type": "application/json",
                    "Accept": "audio/mpeg",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                out_mp3.write_bytes(resp.read())
            return out_mp3

        if TTS_BACKEND == "fish":
            if not FISH_API_KEY or not FISH_VOICE_ID:
                raise ValueError("Не указан FISH_API_KEY или FISH_VOICE_ID в config.py")
            out_mp3 = self._tmp_dir / f"{stem}.mp3"
            payload = json.dumps(
                {"text": chunk_text, "reference_id": FISH_VOICE_ID, "format": "mp3"}
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.fish.audio/v1/tts",
                data=payload,
                headers={"Authorization": f"Bearer {FISH_API_KEY}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                out_mp3.write_bytes(resp.read())
            return out_mp3

        self._ready.wait()
        if self._model is None:
            return None

        clean = self._prepare_silero_text(chunk_text)
        if not clean:
            return None

        raw_wav = self._tmp_dir / f"{stem}_raw.wav"
        rvc_wav = self._tmp_dir / f"{stem}_rvc.wav"
        fx_wav = self._tmp_dir / f"{stem}_fx.wav"

        is_rvc = self.preset.startswith("rvc:")
        if is_rvc:
            speaker, preset_fx = "xenia", None
        else:
            _, speaker, preset_fx = SILERO_PRESETS.get(self.preset, SILERO_PRESETS["raw"])

        audio = self._model.apply_tts(
            text=clean,
            speaker=speaker,
            sample_rate=SILERO_SAMPLE_RATE,
            put_accent=True,
            put_yo=True,
        )
        audio_np = (audio.cpu().numpy() * 32767.0).clip(-32768, 32767).astype(np.int16)
        with wave.open(str(raw_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SILERO_SAMPLE_RATE)
            wf.writeframes(audio_np.tobytes())

        base_path = raw_wav
        if is_rvc:
            tag = self._ensure_rvc_tag(self.preset)
            if tag:
                try:
                    result_array, sr = self._rvc.generate_from_cache(audio_data=str(raw_wav), tag=tag)
                    sf.write(file=str(rvc_wav), samplerate=sr, data=result_array)
                    base_path = rvc_wav
                except Exception as e:
                    print(f"[TTS] Ошибка конвертации RVC (откат на Xenia): {e}")

        emo_fx = EMOTION_FX.get(emotion) if self.emotion_fx_enabled else None
        filters = [f for f in (None if is_rvc else preset_fx, emo_fx) if f]
        final_path = self._run_ffmpeg_filter(base_path, fx_wav, ",".join(filters)) if filters else base_path

        for p in (raw_wav, rvc_wav, fx_wav):
            if p != final_path:
                _safe_unlink(p)
        return final_path

    def synthesize_to_wav(self, text: str, emotion: str = "neutral") -> Path | None:
        """
        Синтезирует весь текст текущим выбранным голосом (RVC / Silero / облачный TTS + эффекты эмоций)
        в один временный аудиофайл (для отправки голосовых в Telegram и т. п.).
        """
        clean_text = self._clean_common(text)
        if not clean_text:
            return None

        chunks = split_into_sentences(clean_text)
        if not chunks:
            return None

        ts = int(time.time() * 1000)
        parts: list[Path] = []
        try:
            with self._synth_lock:
                for idx, chunk in enumerate(chunks):
                    stem = f"aura_export_{ts}_{idx}"
                    p = self._synth_chunk(chunk, emotion, stem)
                    if p and p.is_file():
                        parts.append(p)
        except Exception as e:
            print(f"[TTS] Ошибка экспорта голоса: {e}")
            for p in parts:
                _safe_unlink(p)
            return None

        if not parts:
            return None
        if len(parts) == 1:
            return parts[0]

        merged_wav = self._tmp_dir / f"aura_export_{ts}_merged.wav"
        try:
            if self._ffmpeg:
                cmd = [self._ffmpeg, "-y", "-loglevel", "error"]
                for p in parts:
                    cmd.extend(["-i", str(p)])
                n = len(parts)
                filter_str = "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1[out]"
                cmd.extend(["-filter_complex", filter_str, "-map", "[out]", str(merged_wav)])
                res = subprocess.run(cmd, check=False, creationflags=_SUBPROCESS_FLAGS)
                if res.returncode == 0 and merged_wav.is_file():
                    for p in parts:
                        _safe_unlink(p)
                    return merged_wav

            # Фоллбек без ffmpeg: склейка WAV через soundfile
            arrays: list[np.ndarray] = []
            sample_rate = SILERO_SAMPLE_RATE
            for p in parts:
                data, sr = sf.read(str(p), dtype="float32")
                sample_rate = sr
                arrays.append(data)
            if arrays:
                sf.write(str(merged_wav), np.concatenate(arrays), sample_rate)
                for p in parts:
                    _safe_unlink(p)
                return merged_wav
        except Exception as e:
            print(f"[TTS] Ошибка склейки аудио: {e}")

        for p in parts[1:]:
            _safe_unlink(p)
        return parts[0]

    def speak(self, text: str, emotion: str = "neutral") -> None:
        if self.muted:
            return

        clean_text = self._clean_common(text)
        if not clean_text:
            return

        chunks = split_into_sentences(clean_text)
        if not chunks:
            return

        self._gen_id += 1
        my_gen = self._gen_id

        try:
            if pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
        except Exception:
            pass

        ready_q: queue.Queue[Path | None] = queue.Queue()

        def producer() -> None:
            try:
                for idx, chunk in enumerate(chunks):
                    if my_gen != self._gen_id or self.muted:
                        break
                    with self._synth_lock:
                        if my_gen != self._gen_id or self.muted:
                            break
                        stem = f"aura_tts_{my_gen}_{idx}"
                        path = self._synth_chunk(chunk, emotion, stem)
                    if path and path.exists():
                        ready_q.put(path)
            except Exception as e:
                print(f"[TTS] Ошибка ({TTS_BACKEND}): {e}")
            finally:
                ready_q.put(None)

        def player() -> None:
            started_speaking = False
            try:
                while True:
                    audio_path = ready_q.get()
                    if audio_path is None:
                        break
                    if my_gen != self._gen_id or self.muted or not pygame.mixer.get_init():
                        _safe_unlink(audio_path)
                        continue

                    try:
                        pygame.mixer.music.load(str(audio_path))
                        pygame.mixer.music.set_volume(self.volume / 100.0)
                        pygame.mixer.music.play()
                        if not started_speaking:
                            started_speaking = True
                            self._emit_speaking(True)

                        while pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                            if my_gen != self._gen_id or self.muted:
                                pygame.mixer.music.stop()
                                break
                            time.sleep(0.05)

                        if pygame.mixer.get_init():
                            pygame.mixer.music.unload()
                    finally:
                        _safe_unlink(audio_path)
            finally:
                if started_speaking and my_gen == self._gen_id:
                    self._emit_speaking(False)

        threading.Thread(target=producer, daemon=True).start()
        threading.Thread(target=player, daemon=True).start()
