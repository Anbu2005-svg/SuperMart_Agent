"""
Voice Note Billing Skill for SuperMart AI Ops Agent.

Transcribes audio/voice messages (Telegram .ogg/.oga Opus voice notes, wav, mp3, flac)
completely locally on CPU using KiranaSpeech ONNX without external
Whisper API calls. Supports English, Hindi, Tamil, Kannada, Telugu, Malayalam, Bengali,
Marathi, Gujarati, Punjabi, Odia, and Assamese.
"""

import logging
from typing import Dict, Any, Optional
from dotenv import load_dotenv

from skills.kirana_asr import is_asr_configured, transcribe_audio_bytes

load_dotenv()

logger = logging.getLogger(__name__)

# Kirana supermarket store domain vocabulary reference (retained for prompt/post-processing helpers)
KIRANA_VOCAB_PROMPT = (
    "Kirana supermarket store operations and billing in English, Tamil (தமிழ், Tanglish), "
    "and Hindi (हिंदी, Hinglish). Terms: Maggi, Atta, Sugar, Dal, Rice, Salt, Oil, Milk, "
    "Aashirvaad, Fortune, Surf Excel, Parle-G, Amul Butter, Red Label Tea, "
    "kg, g, litre, ml, packet, piece, MRP, GST, bill, cash, UPI, card, khata, "
    "ரூபாய், கிலோ, பாக்கெட், பில், அரிசி, சர்க்கரை, பருப்பு, எண்ணெய், பால், "
    "ரமேஷ், சுரேஷ், பிரியா, கடன், "
    "रुपये, किलो, पैकेट, बिल, आटा, चीनी, दाल, तेल, दूध, खाता, उधार."
)


def is_voice_asr_ready() -> bool:
    """Return True if local KiranaSpeech ASR model files or private download env vars are available."""
    return is_asr_configured()


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "voice.ogg",
    language: Optional[str] = None
) -> Dict[str, Any]:
    """
    Transcribe audio bytes locally on CPU using the low-RAM KiranaSpeech ONNX model.
    Supports English, Tamil, Hindi, and 9 more Indic languages with zero Whisper API calls.
    """
    if not audio_bytes:
        return {"status": "error", "message": "Audio data is empty."}

    try:
        res = transcribe_audio_bytes(audio_bytes, filename=filename, language=language)
        transcript = (res.get("text") or "").strip()
        if not transcript:
            return {
                "status": "empty",
                "transcript": "",
                "detected_lang": res.get("detected_lang"),
                "message": "No speech detected in audio."
            }
        return {
            "status": "success",
            "transcript": transcript,
            "detected_lang": res.get("detected_lang"),
            "lang_confidence": res.get("lang_confidence"),
            "decode_mode": res.get("decode_mode"),
            "latency_sec": res.get("latency_sec"),
            "model": "kirana-asr-indic12-55mb-fp32",
            "provider": "KiranaSpeech (Local ONNX)",
            "message": f"Transcribed: {transcript}"
        }
    except FileNotFoundError as e:
        logger.warning(f"KiranaSpeech ASR model files unavailable: {e}")
        return {"status": "error", "message": str(e)}
    except Exception as e:
        logger.error(f"KiranaSpeech ASR transcription exception: {e}", exc_info=True)
        return {"status": "error", "message": f"Failed to transcribe audio: {str(e)}"}
