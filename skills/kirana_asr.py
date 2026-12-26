"""
Offline / Low-RAM KiranaSpeech Speech-to-Text Engine for SuperMart AI Ops Agent.

Runs a compact ~57.7 MB FP32 ONNX acoustic model completely on CPU without PyTorch
or external Whisper APIs, tuned for Render's 512 MB Free Tier:
- Sets MALLOC_ARENA_MAX=2 before ONNX Runtime allocation to prevent glibc RSS bloat.
- Configures ONNX Runtime with enable_cpu_mem_arena=False, enable_mem_pattern=True,
  intra_op_num_threads=1 (configurable), and set_denormal_as_zero=1.
- Uses energy-guided <= 11s audio chunking to cap memory on long voice notes.
- Decodes WAV via Python stdlib `wave` and Telegram .ogg/Opus/.mp3/.flac via `soundfile`
  (or `ffmpeg` CLI fallback).
- Keeps model weights OUT of public git repositories: reads from local `ASR_MODEL_DIR`
  (default: `output_55mb_final`, auto-detecting `*.onnx` locally) or securely downloads on
  demand from a private Hugging Face repo (`ASR_HF_REPO` + `ASR_AUTH_TOKEN`/`HF_TOKEN`) or
  private HTTPS URLs (`ASR_MODEL_URL`, `ASR_TOKENS_URL`).
"""

from __future__ import annotations

import os

os.environ.setdefault("MALLOC_ARENA_MAX", "2")

import json
import logging
import math
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx
import numpy as np

logger = logging.getLogger(__name__)

NEG_INF = -1e9
AUTO_LID_MASK_THRESHOLD = 0.75

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_MODEL_FILENAME = "kirana_asr_indic12_fp32.onnx"
_DEFAULT_TOKENS_FILENAME = "tokens.json"

_SESSION_LOCK = threading.Lock()
_DOWNLOAD_LOCK = threading.Lock()
_CACHED_SESSION = None
_CACHED_META: Optional[dict] = None
_CACHED_KEY: Optional[Tuple[str, str, int, bool]] = None


def _resolve_model_paths() -> Tuple[Path, Path, Path]:
    """Return (model_dir, model_path, tokens_path) respecting ASR_* env vars."""
    raw_dir = os.getenv("ASR_MODEL_DIR", "output_55mb_final").strip() or "output_55mb_final"
    model_dir = Path(raw_dir)
    if not model_dir.is_absolute():
        model_dir = _PROJECT_ROOT / model_dir

    model_filename = os.getenv("ASR_MODEL_FILENAME", _DEFAULT_MODEL_FILENAME).strip() or _DEFAULT_MODEL_FILENAME
    tokens_filename = os.getenv("ASR_TOKENS_FILENAME", _DEFAULT_TOKENS_FILENAME).strip() or _DEFAULT_TOKENS_FILENAME

    explicit_model = os.getenv("ASR_MODEL_PATH", "").strip()
    if explicit_model:
        model_path = Path(explicit_model)
    else:
        model_path = model_dir / model_filename
        if not model_path.is_file() and model_dir.is_dir():
            onnx_candidates = sorted(model_dir.glob("*.onnx"))
            if onnx_candidates:
                model_path = onnx_candidates[0]

    tokens_path = Path(os.getenv("ASR_TOKENS_PATH", "").strip() or (model_dir / tokens_filename))
    return model_dir, model_path, tokens_path


def _resolve_download_urls() -> Tuple[str, str, str]:
    """Return (model_url, tokens_url, auth_token) for optional private remote model hosting."""
    model_url = os.getenv("ASR_MODEL_URL", "").strip()
    tokens_url = os.getenv("ASR_TOKENS_URL", "").strip()
    hf_repo = os.getenv("ASR_HF_REPO", "").strip().strip("/")
    for prefix in ("https://huggingface.co/", "http://huggingface.co/", "huggingface.co/"):
        if hf_repo.lower().startswith(prefix):
            hf_repo = hf_repo[len(prefix):].strip("/")
            break
    hf_rev = os.getenv("ASR_HF_REVISION", "main").strip() or "main"
    model_filename = os.getenv("ASR_MODEL_FILENAME", _DEFAULT_MODEL_FILENAME).strip() or _DEFAULT_MODEL_FILENAME
    tokens_filename = os.getenv("ASR_TOKENS_FILENAME", _DEFAULT_TOKENS_FILENAME).strip() or _DEFAULT_TOKENS_FILENAME

    if hf_repo:
        if not model_url:
            model_url = f"https://huggingface.co/{hf_repo}/resolve/{hf_rev}/{model_filename}"
        if not tokens_url:
            tokens_url = f"https://huggingface.co/{hf_repo}/resolve/{hf_rev}/{tokens_filename}"

    auth_token = (
        os.getenv("ASR_AUTH_TOKEN", "").strip()
        or os.getenv("HF_TOKEN", "").strip()
        or os.getenv("HUGGINGFACE_HUB_TOKEN", "").strip()
    )
    return model_url, tokens_url, auth_token


def is_asr_configured() -> bool:
    """Return True if local model files exist OR private download URLs/repo are configured."""
    _, model_path, tokens_path = _resolve_model_paths()
    if model_path.is_file() and tokens_path.is_file():
        return True
    model_url, tokens_url, _ = _resolve_download_urls()
    return bool(model_url and tokens_url)


def _download_private_file(url: str, dest: Path, auth_token: str = "") -> None:
    """Stream-download a file atomically using optional Bearer token auth (supports HF redirects)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers: Dict[str, str] = {}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"

    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    logger.info(f"Downloading KiranaSpeech asset to {dest.name} from private URL...")
    try:
        with httpx.Client(follow_redirects=True, timeout=180.0) as client:
            with client.stream("GET", url, headers=headers) as resp:
                if resp.status_code >= 400:
                    raise RuntimeError(f"HTTP {resp.status_code} while fetching {dest.name}")
                with open(tmp_path, "wb") as fp:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        if chunk:
                            fp.write(chunk)
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise RuntimeError(f"Downloaded file {dest.name} is empty.")
        os.replace(tmp_path, dest)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def ensure_model_files() -> Tuple[Path, Path]:
    """Ensure model & tokens exist on disk, downloading privately on demand if configured."""
    _, model_path, tokens_path = _resolve_model_paths()
    if model_path.is_file() and tokens_path.is_file():
        return model_path, tokens_path

    with _DOWNLOAD_LOCK:
        _, model_path, tokens_path = _resolve_model_paths()
        if model_path.is_file() and tokens_path.is_file():
            return model_path, tokens_path

        model_url, tokens_url, auth_token = _resolve_download_urls()
        if not (model_url and tokens_url):
            raise FileNotFoundError(
                f"KiranaSpeech ASR files not found at '{model_path}' and '{tokens_path}'. "
                "Place files locally in ASR_MODEL_DIR or configure ASR_HF_REPO (with ASR_AUTH_TOKEN/HF_TOKEN) "
                "or ASR_MODEL_URL + ASR_TOKENS_URL."
            )

        if not model_path.is_file():
            _download_private_file(model_url, model_path, auth_token=auth_token)
        if not tokens_path.is_file():
            _download_private_file(tokens_url, tokens_path, auth_token=auth_token)

        return model_path, tokens_path


def _logaddexp(a: float, b: float) -> float:
    if a <= -1e8:
        return b
    if b <= -1e8:
        return a
    if a >= b:
        return a + math.log1p(math.exp(b - a))
    return b + math.log1p(math.exp(a - b))


def _resample_linear(wav: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Pure-NumPy linear resampling fallback for non-16kHz audio inputs."""
    if orig_sr == target_sr or len(wav) == 0:
        return wav
    new_len = max(1, int(round(len(wav) * float(target_sr) / float(orig_sr))))
    x_old = np.linspace(0.0, 1.0, num=len(wav), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
    return np.interp(x_new, x_old, wav).astype(np.float32)


def _decode_non_wav_audio(path: str, target_sr: int) -> Tuple[np.ndarray, int]:
    """Lazy-load soundfile or fall back to ffmpeg for .ogg/Opus/.mp3/.m4a/.flac audio."""
    try:
        import soundfile as sf

        wav, sr = sf.read(path, dtype="float32", always_2d=True)
        return wav.mean(axis=1).astype(np.float32), int(sr)
    except Exception as sf_exc:
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError(
                f"Cannot decode non-WAV audio {path!r}: soundfile failed ({sf_exc}) and ffmpeg not found"
            ) from sf_exc
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-ac",
            "1",
            "-ar",
            str(target_sr),
            "-f",
            "s16le",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        if proc.returncode != 0 or not proc.stdout:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg failed decoding {path!r}: {err}")
        wav = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        return wav, target_sr


def load_audio_mono_16k(path: str, target_sr: int = 16000) -> Tuple[np.ndarray, float]:
    """Load WAV via stdlib `wave`, or .ogg/Opus/other via soundfile/ffmpeg, at 16 kHz."""
    try:
        with wave.open(path, "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except wave.Error:
        audio, sr = _decode_non_wav_audio(path, target_sr)
        if sr != target_sr:
            audio = _resample_linear(audio, sr, target_sr)
        return audio.astype(np.float32), float(len(audio)) / float(target_sr)

    if sampwidth == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        audio = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        signed = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int32) << 16)
        )
        signed = np.where(signed >= 0x800000, signed - 0x1000000, signed)
        audio = signed.astype(np.float32) / 8388608.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if n_channels > 1:
        audio = audio.reshape(-1, n_channels).mean(axis=1)
    if sr != target_sr:
        audio = _resample_linear(audio, sr, target_sr)
    return audio.astype(np.float32), float(len(audio)) / float(target_sr)


def split_audio_energy_chunks(
    wav: np.ndarray,
    sr: int = 16000,
    min_chunk_sec: float = 7.0,
    max_chunk_sec: float = 11.0,
    trigger_sec: float = 11.5,
) -> list[np.ndarray]:
    """Split audio >11.5s at lowest-RMS 100ms pauses in [7.0s, 11.0s] to cap attention RAM."""
    n = len(wav)
    trigger_samples = int(round(trigger_sec * sr))
    if n <= trigger_samples:
        return [wav]

    min_samples = int(round(min_chunk_sec * sr))
    max_samples = int(round(max_chunk_sec * sr))
    min_tail = int(round(1.5 * sr))
    win = max(1, int(round(0.10 * sr)))
    step = max(1, int(round(0.025 * sr)))

    chunks: list[np.ndarray] = []
    pos = 0
    while pos < n:
        rem = n - pos
        if rem <= trigger_samples:
            chunks.append(wav[pos:])
            break
        hi_rel = min(max_samples, rem - min_tail)
        if hi_rel <= min_samples + win:
            split_idx = pos + min(max_samples, rem)
        else:
            seg = wav[pos + min_samples : pos + hi_rel]
            csum = np.empty(len(seg) + 1, dtype=np.float64)
            csum[0] = 0.0
            np.cumsum(seg.astype(np.float64) ** 2, out=csum[1:])
            starts = np.arange(0, len(seg) - win + 1, step)
            energies = csum[starts + win] - csum[starts]
            best_rel = int(starts[int(np.argmin(energies))] + win // 2)
            split_idx = pos + min_samples + best_rel
        chunks.append(wav[pos:split_idx])
        pos = split_idx
    return chunks


def compute_log_mel_numpy(wav: np.ndarray, meta: dict) -> np.ndarray:
    """Compute Whisper-exact 80-bin log10-mel spectrogram in pure NumPy."""
    sr = int(meta["sample_rate"])
    n_fft = int(meta["n_fft"])
    hop_length = int(meta["hop_length"])
    win_length = int(meta["win_length"])
    mel_fb = meta.get("_mel_fb_arr")
    if mel_fb is None:
        mel_fb = np.asarray(meta["mel_fb"], dtype=np.float32)
        meta["_mel_fb_arr"] = mel_fb

    min_samples = sr // 2
    if len(wav) < min_samples:
        wav = np.pad(wav, (0, min_samples - len(wav)), mode="constant")

    pad_len = n_fft // 2
    if len(wav) <= pad_len:
        wav_padded = np.pad(wav, (pad_len, pad_len), mode="edge")
    else:
        wav_padded = np.pad(wav, (pad_len, pad_len), mode="reflect")

    n_frames_stft = 1 + (len(wav_padded) - n_fft) // hop_length
    stride = wav_padded.strides[0]
    frames = np.lib.stride_tricks.as_strided(
        wav_padded,
        shape=(n_frames_stft, n_fft),
        strides=(hop_length * stride, stride),
    )[:-1]

    win_key = (n_fft, win_length)
    cached_win = meta.get("_win_buf")
    if cached_win is None or meta.get("_win_buf_key") != win_key:
        hann = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(win_length, dtype=np.float32) / win_length)).astype(
            np.float32
        )
        if win_length == n_fft:
            win_buf = hann
        else:
            win_buf = np.zeros(n_fft, dtype=np.float32)
            left = (n_fft - win_length) // 2
            win_buf[left : left + win_length] = hann
        meta["_win_buf"] = win_buf
        meta["_win_buf_key"] = win_key
    else:
        win_buf = cached_win

    windowed_frames = frames * win_buf[None, :]
    spec = np.fft.rfft(windowed_frames, n=n_fft, axis=-1)
    magnitudes = (spec.real * spec.real + spec.imag * spec.imag).astype(np.float32)

    mel_spec = np.matmul(mel_fb, magnitudes.T)
    log_spec = np.log10(np.maximum(mel_spec, np.float32(1e-10))).astype(np.float32)
    max_val = float(np.max(log_spec))
    log_spec = np.maximum(log_spec, np.float32(max_val - 8.0))
    log_spec = (log_spec + np.float32(4.0)) / np.float32(4.0)
    return log_spec.astype(np.float32)


def _prepare_meta_runtime(meta: dict, load_lm: bool = True) -> dict:
    """Precompute lightweight NumPy masks and optional LM lookup tables while trimming raw JSON lists."""
    if meta.get("_prepared") and (not load_lm or meta.get("_lm_prepared")):
        return meta

    if "_mel_fb_arr" not in meta:
        meta["_mel_fb_arr"] = np.asarray(meta.pop("mel_fb"), dtype=np.float32)
    else:
        meta.pop("mel_fb", None)

    vocab_size = int(meta["vocab_size"])
    unk_id = int(meta.get("unk_id", 1))
    allowed_map = meta.get("allowed_token_ids") or {}

    if "_allowed_masks" not in meta:
        masks: dict[str, np.ndarray] = {}
        for lang, ids in allowed_map.items():
            m = np.full(vocab_size, NEG_INF, dtype=np.float32)
            m[ids] = 0.0
            masks[lang] = m
        meta["_allowed_masks"] = masks

    if "_unmasked_bias" not in meta:
        unmasked = np.zeros(vocab_size, dtype=np.float32)
        if 0 <= unk_id < vocab_size:
            unmasked[unk_id] = NEG_INF
        meta["_unmasked_bias"] = unmasked

    id_to_piece = meta["id_to_piece"]
    if "_starts_word" not in meta:
        meta["_starts_word"] = [p.startswith("\u2581") for p in id_to_piece]
        meta["_stripped_pieces"] = [p.replace("\u2581", "") for p in id_to_piece]

    if load_lm:
        lm = meta.get("lm")
        if isinstance(lm, dict) and not meta.get("_lm_prepared"):
            scale = float(lm.get("scale", 100.0))
            meta["_default_lm_weight"] = float(lm.get("default_lm_weight", 0.20))
            meta["_default_word_bonus"] = float(lm.get("default_word_bonus", 0.35))

            uni_raw = lm.pop("piece_uni", None) or {}
            bi_raw = lm.pop("piece_bi", None) or {}
            lex_raw = lm.pop("word_lexicon", None) or {}

            meta["_lm_uni"] = {l: [float(v) / scale for v in arr] for l, arr in uni_raw.items()}
            bi_f: dict[str, dict[tuple[int, int], float]] = {}
            for l, pairs in bi_raw.items():
                tbl: dict[tuple[int, int], float] = {}
                for k, qv in pairs.items():
                    p_str, n_str = k.split(":", 1)
                    tbl[(int(p_str), int(n_str))] = float(qv) / scale
                bi_f[l] = tbl
            meta["_lm_bi"] = bi_f
            meta["_lm_lex"] = {
                l: {w: float(qv) / scale for w, qv in words.items()} for l, words in lex_raw.items()
            }
            meta["_lm_prepared"] = True
    else:
        meta.pop("lm", None)

    meta["_prepared"] = True
    return meta


def _apply_score_mask(log_probs: np.ndarray, enc_len: int, meta: dict, lang: Optional[str]) -> np.ndarray:
    meta = _prepare_meta_runtime(meta, load_lm=False)
    scores = log_probs[:enc_len]
    if lang and lang != "auto" and lang in meta["_allowed_masks"]:
        return scores + meta["_allowed_masks"][lang][None, :]
    return scores + meta["_unmasked_bias"][None, :]


def _pieces_to_text(token_ids: list[int] | tuple[int, ...], id_to_piece: list[str]) -> str:
    pieces = [id_to_piece[idx] for idx in token_ids if 0 <= idx < len(id_to_piece)]
    return "".join(pieces).replace("\u2581", " ").strip()


def ctc_greedy_decode(
    log_probs: np.ndarray,
    enc_len: int,
    meta: dict,
    lang: Optional[str] = None,
) -> str:
    """Greedy CTC collapse + SentencePiece piece-join with optional script+Latin masking."""
    blank_id = int(meta.get("blank_id", 0))
    unk_id = int(meta.get("unk_id", 1))
    id_to_piece = meta["id_to_piece"]

    scores = _apply_score_mask(log_probs, enc_len, meta, lang)
    ids = np.argmax(scores, axis=-1).tolist()
    pieces = []
    prev = None
    for idx in ids:
        if idx != prev and idx != blank_id and idx != unk_id:
            if 0 <= idx < len(id_to_piece):
                pieces.append(id_to_piece[idx])
        prev = idx
    return "".join(pieces).replace("\u2581", " ").strip()


def _trailing_word_bonus(
    prefix: tuple[int, ...],
    starts_word: list[bool],
    stripped_pieces: list[str],
    lex_lang: dict[str, float] | None,
    lex_en: dict[str, float] | None,
) -> float:
    """Check if the trailing word in prefix is in train-only lexicon (with EN code-mix support)."""
    if not prefix or (not lex_lang and not lex_en):
        return 0.0
    parts: list[str] = []
    for tid in reversed(prefix):
        parts.append(stripped_pieces[tid])
        if starts_word[tid]:
            break
    word = "".join(reversed(parts)).strip()
    if len(word) < 2:
        return 0.0
    if lex_lang is not None:
        sc = lex_lang.get(word)
        if sc is not None:
            return sc
    if lex_en is not None and lex_en is not lex_lang:
        sc_en = lex_en.get(word)
        if sc_en is not None:
            return sc_en
    return 0.0


def ctc_prefix_beam_decode(
    log_probs: np.ndarray,
    enc_len: int,
    meta: dict,
    lang: Optional[str] = None,
    lm_lang: Optional[str] = None,
    beam_width: int = 10,
    top_k: int = 12,
    lm_weight: Optional[float] = None,
    word_bonus: Optional[float] = None,
    blank_skip_threshold: float = -0.05,
) -> str:
    """Pure-Python/NumPy CTC prefix beam search with blank-frame skipping & train-only LM."""
    meta = _prepare_meta_runtime(meta, load_lm=True)
    blank_id = int(meta.get("blank_id", 0))
    unk_id = int(meta.get("unk_id", 1))
    id_to_piece = meta["id_to_piece"]

    scores = _apply_score_mask(log_probs, enc_len, meta, lang)
    if scores.shape[0] == 0:
        return ""

    if lm_weight is None:
        lm_weight = float(meta.get("_default_lm_weight", 0.20))
    if word_bonus is None:
        word_bonus = float(meta.get("_default_word_bonus", 0.35))

    score_lang = lm_lang if (lm_lang and lm_lang != "auto") else (lang if (lang and lang != "auto") else None)
    uni_tbl = meta.get("_lm_uni", {}).get(score_lang) if score_lang else None
    bi_tbl = meta.get("_lm_bi", {}).get(score_lang) if score_lang else None
    lex_tbl = meta.get("_lm_lex", {}).get(score_lang) if score_lang else None
    lex_en = meta.get("_lm_lex", {}).get("en")
    use_lm = (lm_weight > 0.0 or word_bonus > 0.0) and (uni_tbl is not None or lex_tbl is not None)

    starts_word: list[bool] = meta["_starts_word"]
    stripped_pieces: list[str] = meta["_stripped_pieces"]

    beam: dict[tuple[int, ...], list[float]] = {(): [0.0, NEG_INF, 0.0]}

    t_steps, vocab_size = scores.shape
    k_eff = min(max(1, top_k), vocab_size)

    for t in range(t_steps):
        frame = scores[t]
        lp_blank = float(frame[blank_id])

        if lp_blank > blank_skip_threshold:
            next_beam: dict[tuple[int, ...], list[float]] = {}
            for prefix, (pb, pnb, lm_sc) in beam.items():
                next_beam[prefix] = [_logaddexp(pb, pnb) + lp_blank, NEG_INF, lm_sc]
            beam = next_beam
            continue

        if k_eff < vocab_size:
            cand_idx = np.argpartition(frame, -k_eff)[-k_eff:]
        else:
            cand_idx = np.arange(vocab_size)
        cand_list = [(int(c), float(frame[c])) for c in cand_idx if c != blank_id and c != unk_id and frame[c] > -30.0]

        next_beam = {}

        def _get_entry(pref: tuple[int, ...], lm_sc: float) -> list[float]:
            ent = next_beam.get(pref)
            if ent is None:
                ent = [NEG_INF, NEG_INF, lm_sc]
                next_beam[pref] = ent
            return ent

        for prefix, (pb, pnb, lm_sc) in beam.items():
            p_total = _logaddexp(pb, pnb)

            ent_b = _get_entry(prefix, lm_sc)
            ent_b[0] = _logaddexp(ent_b[0], p_total + lp_blank)

            last_tok = prefix[-1] if prefix else None

            for c, lp_c in cand_list:
                if c == last_tok:
                    ent_same = _get_entry(prefix, lm_sc)
                    ent_same[1] = _logaddexp(ent_same[1], pnb + lp_c)
                    p_from_blank = pb + lp_c
                    if p_from_blank <= -1e8:
                        continue
                else:
                    p_from_blank = p_total + lp_c

                new_prefix = prefix + (c,)
                ent_new = next_beam.get(new_prefix)
                if ent_new is None:
                    new_lm = lm_sc
                    if use_lm:
                        if lm_weight > 0.0 and uni_tbl is not None:
                            tok_lm = bi_tbl.get((last_tok, c)) if (bi_tbl is not None and last_tok is not None) else None
                            if tok_lm is None:
                                tok_lm = uni_tbl[c]
                            new_lm += lm_weight * tok_lm
                        if word_bonus > 0.0 and prefix and starts_word[c]:
                            wb = _trailing_word_bonus(prefix, starts_word, stripped_pieces, lex_tbl, lex_en)
                            if wb > 0.0:
                                new_lm += word_bonus * wb
                    ent_new = [NEG_INF, NEG_INF, new_lm]
                    next_beam[new_prefix] = ent_new
                ent_new[1] = _logaddexp(ent_new[1], p_from_blank)

        ranked = sorted(
            next_beam.items(),
            key=lambda kv: _logaddexp(kv[1][0], kv[1][1]) + kv[1][2],
            reverse=True,
        )[:beam_width]
        beam = dict(ranked)

    if not beam:
        return ""

    def _final_score(item: tuple[tuple[int, ...], list[float]]) -> float:
        pref, (pb, pnb, lm_sc) = item
        total = _logaddexp(pb, pnb) + lm_sc
        if use_lm and word_bonus > 0.0 and pref:
            wb = _trailing_word_bonus(pref, starts_word, stripped_pieces, lex_tbl, lex_en)
            if wb > 0.0:
                total += word_bonus * wb
        return total

    best_prefix = max(beam.items(), key=_final_score)[0]
    return _pieces_to_text(best_prefix, id_to_piece)


def _softmax_1d(logits: np.ndarray) -> np.ndarray:
    shifted = logits.astype(np.float32) - float(np.max(logits))
    exp = np.exp(shifted)
    return exp / np.maximum(np.sum(exp), 1e-12)


def load_session(
    model_path: str,
    tokens_path: str,
    num_threads: int = 1,
    load_lm: bool = True,
):
    """Create a low-RAM CPU-only ONNX Runtime session and load tokens/mel/(optional LM) metadata."""
    import onnxruntime as ort

    with open(tokens_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    _prepare_meta_runtime(meta, load_lm=load_lm)

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = True
    opts.inter_op_num_threads = 1
    if num_threads > 0:
        opts.intra_op_num_threads = num_threads
    opts.add_session_config_entry("session.set_denormal_as_zero", "1")

    session = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
    return session, meta


def get_cached_session(num_threads: int = 1, load_lm: bool = True):
    """Return cached (session, meta), lazily downloading private model files if needed."""
    global _CACHED_SESSION, _CACHED_META, _CACHED_KEY

    model_path, tokens_path = ensure_model_files()
    desired_key = (str(model_path), str(tokens_path), int(num_threads), bool(load_lm))

    with _SESSION_LOCK:
        if _CACHED_SESSION is not None and _CACHED_META is not None and _CACHED_KEY == desired_key:
            return _CACHED_SESSION, _CACHED_META

        _CACHED_SESSION, _CACHED_META = load_session(
            str(model_path),
            str(tokens_path),
            num_threads=num_threads,
            load_lm=load_lm,
        )
        _CACHED_KEY = desired_key
        return _CACHED_SESSION, _CACHED_META


def _run_chunk(
    wav_chunk: np.ndarray,
    session,
    meta: dict,
    lang: str,
    lang_idx: int,
    decode_mode: str = "beam",
    beam_width: int = 10,
) -> Tuple[str, np.ndarray]:
    log_mel = compute_log_mel_numpy(wav_chunk, meta)
    max_mel_frames = int(meta.get("max_mel_frames", 3000))
    if log_mel.shape[1] > max_mel_frames:
        log_mel = log_mel[:, :max_mel_frames]

    mel_in = log_mel[None, :, :].astype(np.float32)
    len_in = np.array([log_mel.shape[1]], dtype=np.int64)
    lang_in = np.array([lang_idx], dtype=np.int64)

    log_probs, enc_lens, lid_logits = session.run(
        ["log_probs", "enc_lengths", "lid_logits"],
        {"mel": mel_in, "mel_lengths": len_in, "lang_id": lang_in},
    )
    lid_probs = _softmax_1d(lid_logits[0])
    lid_idx = int(np.argmax(lid_probs))
    lid_conf = float(lid_probs[lid_idx])
    languages = meta["languages"]
    lid_thresh = float(meta.get("auto_lid_mask_threshold", AUTO_LID_MASK_THRESHOLD))
    eff_lang = languages[lid_idx] if (lang == "auto" and lid_conf >= lid_thresh) else lang

    if decode_mode == "greedy":
        text = ctc_greedy_decode(log_probs[0], int(enc_lens[0]), meta, lang=eff_lang)
    else:
        lm_lang = eff_lang if eff_lang != "auto" else None
        text = ctc_prefix_beam_decode(
            log_probs[0],
            int(enc_lens[0]),
            meta,
            lang=eff_lang,
            lm_lang=lm_lang,
            beam_width=beam_width,
        )
    return text, lid_logits[0]


def transcribe_array(
    wav: np.ndarray,
    session,
    meta: dict,
    lang: str = "auto",
    decode_mode: str = "beam",
    beam_width: int = 10,
) -> Dict[str, Any]:
    """Transcribe a mono 16kHz float32 numpy waveform on CPU with <= 11s energy-guided chunking."""
    t0 = time.perf_counter()
    sr = int(meta["sample_rate"])
    duration = float(len(wav)) / float(sr)

    languages = meta["languages"]
    lang_to_idx = meta.get("lang_to_idx", {l: i for i, l in enumerate(languages)})
    auto_lang_idx = int(meta.get("auto_lang_idx", len(languages)))

    norm_lang = lang.strip().lower() if lang else "auto"
    if norm_lang != "auto" and norm_lang not in lang_to_idx:
        raise ValueError(f"Unsupported lang={lang!r}. Expected 'auto' or one of {languages}")
    lang_idx = auto_lang_idx if norm_lang == "auto" else int(lang_to_idx[norm_lang])

    chunks = split_audio_energy_chunks(wav, sr=sr, min_chunk_sec=7.0, max_chunk_sec=11.0, trigger_sec=11.5)
    if len(chunks) == 1:
        text, lid_logits = _run_chunk(
            chunks[0], session, meta, norm_lang, lang_idx, decode_mode=decode_mode, beam_width=beam_width
        )
        lid_probs = _softmax_1d(lid_logits)
    else:
        texts = []
        lid_probs_sum = np.zeros(len(languages), dtype=np.float32)
        n_chunks = 0
        for chunk in chunks:
            if len(chunk) < sr // 4 and n_chunks > 0:
                continue
            chunk_text, chunk_lid = _run_chunk(
                chunk, session, meta, norm_lang, lang_idx, decode_mode=decode_mode, beam_width=beam_width
            )
            if chunk_text:
                texts.append(chunk_text)
            lid_probs_sum += _softmax_1d(chunk_lid)
            n_chunks += 1
        text = " ".join(texts).strip()
        lid_probs = lid_probs_sum / max(1, n_chunks)

    pred_idx = int(np.argmax(lid_probs))
    detected_lang = languages[pred_idx]
    lang_confidence = round(float(lid_probs[pred_idx]), 4)

    elapsed = time.perf_counter() - t0
    return {
        "text": text,
        "lang": norm_lang,
        "detected_lang": detected_lang,
        "lang_confidence": lang_confidence,
        "decode_mode": decode_mode,
        "chunks": len(chunks),
        "duration_sec": round(duration, 3),
        "latency_sec": round(elapsed, 4),
        "rtf": round(elapsed / max(duration, 1e-6), 4),
    }


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "voice.ogg",
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """Decode raw audio bytes (.ogg, .wav, .mp3, .m4a, .flac) and run KiranaSpeech inference."""
    decode_mode = os.getenv("ASR_DECODE_MODE", "beam").strip().lower()
    if decode_mode not in ("beam", "greedy"):
        decode_mode = "beam"
    beam_width = max(1, int(os.getenv("ASR_BEAM_WIDTH", "10")))
    num_threads = max(1, int(os.getenv("ASR_THREADS", "1")))
    lang = (language or os.getenv("ASR_LANG", "auto")).strip().lower() or "auto"

    session, meta = get_cached_session(num_threads=num_threads, load_lm=(decode_mode == "beam"))

    suffix = Path(filename or "voice.ogg").suffix.lower() or ".ogg"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
        tf.write(audio_bytes)
        tmp_path = tf.name

    try:
        wav, _ = load_audio_mono_16k(tmp_path, target_sr=int(meta["sample_rate"]))
        return transcribe_array(
            wav,
            session,
            meta,
            lang=lang,
            decode_mode=decode_mode,
            beam_width=beam_width,
        )
    finally:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
