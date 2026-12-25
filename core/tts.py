import json
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path
from core.settings import load_settings, update_settings

import numpy as np
import pygame
import soundfile as sf
import torch
from num2words import num2words

from config import (
    ELEVENLABS_API_KEY,
    ELEVENLABS_MODEL_ID,
    ELEVENLABS_VOICE_ID,
    FISH_API_KEY,
    FISH_VOICE_ID,
    MODELS_DIR,
    RVC_DIR,
    RVC_INDEX_RATE,
    RVC_PITCH_SHIFT,
    SETTINGS_FILE,
    SILERO_MODEL_URL,
    SILERO_SAMPLE_RATE,
    TTS_BACKEND,
)

# Базовые пресеты Silero: (Название в меню, спикер, ffmpeg-фильтр или None)
SILERO_PRESETS: dict[str, tuple[str, str, str | None]] = {
    "raw": (
        "Обычный (Xenia, без фильтров)",
        "xenia",
        None,
    ),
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

# Эмоциональные оттенки голоса (только тембр и громкость, БЕЗ изменения скорости)
_SHY_FX = "equalizer=f=3200:t=q:w=1.4:g=-4.0,equalizer=f=220:t=q:w=1.2:g=2.5,lowpass=f=8000,volume=-1.8dB"
_LOVE_FX = "equalizer=f=3000:t=q:w=1.5:g=-2.0,equalizer=f=4800:t=q:w=1.2:g=2.0,equalizer=f=240:t=q:w=1.2:g=1.5,lowpass=f=9800,volume=0.6dB"

EMOTION_FX: dict[str, str | None] = {
    "neutral": None,
    "happy": "volume=0.5dB",
    "angry": "equalizer=f=2800:t=q:w=1.4:g=1.5,volume=0.8dB",
    "shy": _SHY_FX,
    "sad": _SHY_FX,        # при грусти — как при смущении
    "love": _LOVE_FX,
    "surprised": _LOVE_FX, # при удивлении — как при влюблённости
    "wink": _LOVE_FX,      # при виктори — как при влюблённости
}


def discover_rvc_models() -> dict[str, tuple[str, Path]]:
    """Находит все .pth файлы в assets/rvc и подпапках."""
    models: dict[str, tuple[str, Path]] = {}
    if not RVC_DIR.exists():
        return models

    for pth in sorted(RVC_DIR.rglob("*.pth")):
        rel = pth.relative_to(RVC_DIR)
        key = f"rvc:{rel.as_posix()}"
        parts = list(rel.parent.parts) + [pth.stem]
        label = "RVC: " + " / ".join(p for p in parts if p and p != ".")
        models[key] = (label, pth)
    return models


class VoiceEngine:
    def __init__(self):
        pygame.mixer.init()
        self._tmp_mp3 = Path(tempfile.gettempdir()) / "tyan_cloud_voice.mp3"
        self._raw_wav = Path(tempfile.gettempdir()) / "tyan_silero_raw.wav"
        self._out_wav = Path(tempfile.gettempdir()) / "tyan_silero_out.wav"
        self._rvc_wav = Path(tempfile.gettempdir()) / "tyan_rvc_out.wav"
        self._emo_wav = Path(tempfile.gettempdir()) / "tyan_emo_out.wav"
        self._lock = threading.Lock()
        self._model = None
        self._rvc = None
        self._rvc_tags: set[str] = set()
        self._ready = threading.Event()
        self._ffmpeg = shutil.which("ffmpeg")
        self.muted = False

        rvc_models = discover_rvc_models()
        self.preset = next(iter(rvc_models), "raw")
        self._load_settings()

        if TTS_BACKEND == "silero":
            threading.Thread(target=self._load_silero, daemon=True).start()
        else:
            self._ready.set()
            print(f"TTS движок: {TTS_BACKEND}")

    def _load_settings(self) -> None:
     data = load_settings()
     saved_preset = data.get("preset")
     available = dict(self.get_presets())
     if saved_preset in available:
         self.preset = saved_preset
     self.muted = bool(data.get("muted", False))

    def _save_settings(self) -> None:
        update_settings(preset=self.preset, muted=self.muted)

    def get_presets(self) -> list[tuple[str, str]]:
        """Возвращает актуальный список (key, label) для меню настроек."""
        items: list[tuple[str, str]] = []
        for key, (label, _) in discover_rvc_models().items():
            items.append((key, label))
        for key, (label, _, _) in SILERO_PRESETS.items():
            items.append((key, label))
        return items

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        self._save_settings()
        if muted:
            try:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
            except Exception:
                pass

    def set_preset(self, preset_key: str) -> None:
        all_presets = dict(self.get_presets())
        if preset_key in all_presets:
            self.preset = preset_key
            self._save_settings()
            print(f"Выбран и сохранён пресет голоса: {all_presets[preset_key]}")

    def stop(self) -> None:
        self.muted = True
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
                print("Скачиваю локальную модель Silero TTS...")
                torch.hub.download_url_to_file(SILERO_MODEL_URL, str(model_path))

            torch.set_num_threads(4)
            importer = torch.package.PackageImporter(str(model_path))
            model = importer.load_pickle("tts_models", "model")
            model.to(torch.device("cpu"))
            self._model = model
            all_presets = dict(self.get_presets())
            print(f"Silero TTS готов (пресет: {all_presets.get(self.preset, self.preset)})")
        except Exception as e:
            print(f"Ошибка загрузки Silero TTS: {e}")
        finally:
            self._ready.set()

    def _ensure_rvc_tag(self, preset_key: str) -> str | None:
        """Инициализирует RVC один раз и подгружает выбранную .pth модель по тегу."""
        rvc_models = discover_rvc_models()
        entry = rvc_models.get(preset_key)
        if not entry:
            print(f"RVC: модель {preset_key} не найдена — откат на Xenia.")
            return None

        label, pth_path = entry
        tag = re.sub(r"[^a-zA-Z0-9_]+", "_", preset_key)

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

                print("Инициализирую движок RVC...")
                self._rvc = BaseLoader(only_cpu=True, hubert_path=None, rmvpe_path=None)

            if tag not in self._rvc_tags:
                index_files = sorted(pth_path.parent.glob("*.index"))
                index_file = str(index_files[0]) if index_files else ""

                print(f"Загружаю модель {label}...")
                self._rvc.apply_conf(
                    tag=tag,
                    file_model=str(pth_path),
                    pitch_algo="rmvpe+",
                    pitch_lvl=RVC_PITCH_SHIFT,
                    file_index=index_file,
                    index_influence=RVC_INDEX_RATE if index_file else 0.0,
                    respiration_median_filtering=3,
                    envelope_ratio=0.25,
                    consonant_breath_protection=0.5,
                )
                self._rvc_tags.add(tag)
                print(f"Готово: {label}")

            return tag
        except Exception as e:
            print(f"Ошибка инициализации RVC ({label}): {e}")
            return None

    def _clean_common(self, text: str) -> str:
        text = re.sub(r"\[[A-Za-z]+\]", "", text)
        text = re.sub(r"\*[^*]+\*", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _prepare_silero_text(self, text: str) -> str:
        def replace_num(match: re.Match) -> str:
            try:
                return num2words(int(match.group()), lang="ru")
            except Exception:
                return ""

        text = re.sub(r"\d+", replace_num, text)
        text = re.sub(r"[^а-яА-ЯёЁ\s.,!?;:\-—…]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if text and text[-1] not in ".!?…":
            text += "."
        return text

    def _apply_emotion_fx(self, src: Path, emotion: str) -> Path:
        emo_filter = EMOTION_FX.get(emotion)
        if not emo_filter or not self._ffmpeg:
            return src
        res = subprocess.run(
            [self._ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-af", emo_filter, str(self._emo_wav)],
            check=False,
        )
        return self._emo_wav if res.returncode == 0 and self._emo_wav.exists() else src

    def _synth_elevenlabs(self, text: str) -> Path:
        if not ELEVENLABS_API_KEY:
            raise ValueError("Не указан ELEVENLABS_API_KEY в config.py")

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
        payload = json.dumps(
            {
                "text": text,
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
            self._tmp_mp3.write_bytes(resp.read())
        return self._tmp_mp3

    def _synth_fish(self, text: str) -> Path:
        if not FISH_API_KEY or not FISH_VOICE_ID:
            raise ValueError("Не указан FISH_API_KEY или FISH_VOICE_ID в config.py")

        payload = json.dumps(
            {
                "text": text,
                "reference_id": FISH_VOICE_ID,
                "format": "mp3",
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            "https://api.fish.audio/v1/tts",
            data=payload,
            headers={
                "Authorization": f"Bearer {FISH_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            self._tmp_mp3.write_bytes(resp.read())
        return self._tmp_mp3

    def _synth_silero(self, text: str) -> Path | None:
        self._ready.wait()
        if self._model is None:
            return None

        clean = self._prepare_silero_text(text)
        if not clean:
            return None

        is_rvc = self.preset.startswith("rvc:")
        if is_rvc:
            speaker, afilter = "xenia", None
        else:
            _, speaker, afilter = SILERO_PRESETS.get(self.preset, SILERO_PRESETS["raw"])

        audio = self._model.apply_tts(
            text=clean,
            speaker=speaker,
            sample_rate=SILERO_SAMPLE_RATE,
            put_accent=True,
            put_yo=True,
        )
        audio_np = (audio.cpu().numpy() * 32767.0).clip(-32768, 32767).astype(np.int16)
        with wave.open(str(self._raw_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SILERO_SAMPLE_RATE)
            wf.writeframes(audio_np.tobytes())

        if is_rvc:
            tag = self._ensure_rvc_tag(self.preset)
            if tag:
                try:
                    result_array, sample_rate = self._rvc.generate_from_cache(
                        audio_data=str(self._raw_wav),
                        tag=tag,
                    )
                    sf.write(file=str(self._rvc_wav), samplerate=sample_rate, data=result_array)
                    return self._rvc_wav
                except Exception as e:
                    print(f"Ошибка конвертации RVC (откат на Xenia): {e}")
                    return self._raw_wav

        if afilter and self._ffmpeg:
            res = subprocess.run(
                [self._ffmpeg, "-y", "-loglevel", "error", "-i", str(self._raw_wav), "-af", afilter, str(self._out_wav)],
                check=False,
            )
            if res.returncode == 0 and self._out_wav.exists():
                return self._out_wav

        return self._raw_wav

    def speak(self, text: str, emotion: str = "neutral") -> None:
        if self.muted:
            return

        clean_text = self._clean_common(text)
        if not clean_text:
            return

        def worker() -> None:
            with self._lock:
                if self.muted:
                    return
                try:
                    if pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                        pygame.mixer.music.stop()
                        pygame.mixer.music.unload()

                    if TTS_BACKEND == "elevenlabs":
                        audio_path = self._synth_elevenlabs(clean_text)
                    elif TTS_BACKEND == "fish":
                        audio_path = self._synth_fish(clean_text)
                    else:
                        audio_path = self._synth_silero(clean_text)

                    if audio_path and audio_path.exists():
                        audio_path = self._apply_emotion_fx(audio_path, emotion)

                    if not self.muted and pygame.mixer.get_init() and audio_path and audio_path.exists():
                        pygame.mixer.music.load(str(audio_path))
                        pygame.mixer.music.play()
                except Exception as e:
                    print(f"Ошибка TTS ({TTS_BACKEND}): {e}")

        threading.Thread(target=worker, daemon=True).start()