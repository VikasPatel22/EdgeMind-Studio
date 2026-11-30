"""EdgeMind Voice Manager.

Integrates the local EdgeMind-Voice engine into EdgeMind Studio for
instant speech synthesis, zero-shot voice cloning, and audio streaming.
"""

import os
import sys
import time
import uuid
import threading
from typing import Dict, Any, List, Optional

# Ensure edgemind-voice is in Python path if not installed globally
VOICE_LIB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "EdgeMind-Voice"))
if VOICE_LIB_PATH not in sys.path and os.path.exists(VOICE_LIB_PATH):
    sys.path.insert(0, VOICE_LIB_PATH)

try:
    from edgemind_voice import VoiceEngine, VoiceCloner, list_presets, VoiceProfile
    from edgemind_voice.presets import VOICE_PRESETS
    _VOICE_AVAILABLE = True
except Exception as e:
    _VOICE_AVAILABLE = False
    _VOICE_ERR = str(e)

# Global singleton engine and re-entrant lock
_voice_engine: Optional[Any] = None
_voice_lock = threading.RLock()
_cloned_profiles: Dict[str, Any] = {}


def get_voice_engine() -> Any:
    """Retrieve or lazily initialize the singleton VoiceEngine."""
    global _voice_engine
    if not _VOICE_AVAILABLE:
        raise RuntimeError(f"EdgeMind-Voice module is not available: {_VOICE_ERR}")
    if _voice_engine is None:
        _voice_engine = VoiceEngine()
    return _voice_engine


def is_voice_available() -> bool:
    """Check if the voice synthesis subsystem is available."""
    return _VOICE_AVAILABLE


def get_available_presets() -> List[Dict[str, Any]]:
    """Return all available built-in presets and cloned profiles."""
    if not _VOICE_AVAILABLE:
        return []
    
    presets = []
    for p in list_presets():
        if isinstance(p, dict):
            presets.append({
                "id": p["id"],
                "name": p["name"],
                "gender": p["gender"],
                "pitch": p.get("pitch", 1.0),
                "speed": p.get("speed", 1.0),
                "description": p["description"],
                "is_cloned": False
            })
        else:
            presets.append({
                "id": p.id,
                "name": p.name,
                "gender": p.gender,
                "pitch": getattr(p, "pitch", 1.0),
                "speed": getattr(p, "speed", 1.0),
                "description": p.description,
                "is_cloned": False
            })

    for pid, profile in _cloned_profiles.items():
        presets.append({
            "id": pid,
            "name": f"Cloned: {getattr(profile, 'name', pid)}",
            "gender": getattr(profile, "gender", "custom"),
            "pitch": getattr(profile, "pitch_f0", 160.0),
            "description": f"Zero-shot cloned voice (warmth: {getattr(profile, 'spectral_warmth', 0.8):.2f})",
            "is_cloned": True
        })

    return presets


def generate_speech(
    text: str,
    voice: str = "female_pro",
    speed: float = 1.0,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Synthesize speech for given text using a preset or cloned profile.
    Saves the output audio file to output_dir if specified.
    """
    with _voice_lock:
        engine = get_voice_engine()
        start_time = time.perf_counter()

        # Check if voice is in cloned profiles
        voice_target = _cloned_profiles.get(voice, voice)

        audio = engine.generate(
            text=text,
            voice=voice_target,
            speed=speed,
        )
        elapsed = round(time.perf_counter() - start_time, 3)

        filename = f"audio_{int(time.time())}_{uuid.uuid4().hex[:6]}.wav"
        filepath = None
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            filepath = os.path.join(output_dir, filename)
            audio.save(filepath)

        return {
            "success": True,
            "filename": filename,
            "filepath": filepath,
            "duration": audio.duration,
            "sample_rate": audio.sample_rate,
            "elapsed_seconds": elapsed,
            "audio_base64": audio.to_base64(),
            "data_uri": audio.to_data_uri(),
            "voice": voice,
            "speed": speed,
            "text": text
        }


def clone_voice_profile(
    reference_audio: Any,
    profile_id: Optional[str] = None,
    name: Optional[str] = None,
    text_to_synthesize: Optional[str] = None,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Extract acoustic parameters from reference audio bytes or file path
    and register a new VoiceProfile.
    """
    with _voice_lock:
        engine = get_voice_engine()
        pid = profile_id or f"voice_{uuid.uuid4().hex[:8]}"
        display_name = name or f"Speaker_{pid[:6]}"

        profile = engine.create_profile(
            reference_audio=reference_audio,
            speaker_name=display_name
        )
        _cloned_profiles[pid] = profile

        response = {
            "success": True,
            "profile_id": pid,
            "name": display_name,
            "pitch_f0": profile.pitch_f0,
            "gender": profile.gender,
            "formant_shift": profile.formant_shift,
            "spectral_warmth": profile.spectral_warmth,
            "message": f"Voice successfully cloned and registered as '{pid}'."
        }

        # If user also provided text to synthesize immediately
        if text_to_synthesize:
            gen_res = generate_speech(
                text=text_to_synthesize,
                voice=pid,
                speed=1.0,
                output_dir=output_dir
            )
            response["synthesis"] = gen_res

        return response


def unload_voice() -> None:
    """Purge VRAM and unload the voice engine."""
    global _voice_engine
    with _voice_lock:
        if _voice_engine is not None:
            _voice_engine.unload()
            _voice_engine = None
