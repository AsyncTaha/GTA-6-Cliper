import os
import re
from typing import List, Dict, Any, Optional
from faster_whisper import WhisperModel

# GTA & Gaming Virality Lexicon
VIRAL_KEYWORDS = {
    # High Shock / Reaction
    "what just happened": 30,
    "no way": 25,
    "oh my god": 25,
    "are you kidding": 25,
    "holy shit": 25,
    "what the fuck": 25,
    "what the hell": 20,
    "bro what": 25,
    "look at this": 20,
    "wait what": 25,
    "insane": 18,
    "unbelievable": 20,
    "bro": 8,
    "bruh": 12,
    "yo": 8,
    
    # GTA Chaos & Combat
    "cops": 15,
    "police": 15,
    "wanted": 20,
    "five star": 25,
    "stars": 12,
    "busted": 25,
    "wasted": 25,
    "heli": 15,
    "helicopter": 15,
    "swat": 18,
    "fbi": 18,
    "tank": 20,
    "rpg": 20,
    "rocket": 18,
    "explosion": 22,
    "exploded": 22,
    "blow up": 20,
    "grenade": 18,
    "shootout": 22,
    "shooting": 15,
    "run": 12,
    "escape": 18,
    "get away": 16,
    
    # Vehicle / Stunt / Glitch
    "crash": 20,
    "crashed": 20,
    "stunt": 20,
    "jump": 15,
    "flying": 20,
    "glitch": 25,
    "glitched": 25,
    "bugged": 22,
    "npc": 22,
    "npcs": 22,
    "physics": 20,
    "drift": 15,
    "speed": 12,
    "car": 8,
    
    # Funny / Fails
    "died": 15,
    "fail": 20,
    "failed": 18,
    "stupid": 12,
    "idiot": 12,
    "shut up": 15,
    "omg": 20,
    "lmao": 18,
    "lol": 12
}

class Transcriber:
    """Handles Whisper transcription with word timestamps and dialogue virality scoring."""

    def __init__(self, model_size: str = "tiny", device: str = "cpu", compute_type: str = "int8"):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model: Optional[WhisperModel] = None

    def _get_model(self) -> WhisperModel:
        if self._model is None:
            self._model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        return self._model

    def transcribe(self, audio_path: str, word_timestamps: bool = True) -> List[Dict[str, Any]]:
        """Transcribe audio file and return segments with word-level timings."""
        model = self._get_model()
        segments_generator, info = model.transcribe(
            audio_path,
            beam_size=3,
            word_timestamps=word_timestamps,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=400)
        )

        results = []
        for seg in segments_generator:
            words = []
            if seg.words:
                for w in seg.words:
                    words.append({
                        "word": w.word.strip(),
                        "start": round(w.start, 2),
                        "end": round(w.end, 2),
                        "probability": round(w.probability, 2)
                    })
            results.append({
                "start": round(seg.start, 2),
                "end": round(seg.end, 2),
                "text": seg.text.strip(),
                "words": words
            })
        return results

    def score_text_virality(self, text: str) -> Dict[str, Any]:
        """Calculates virality keyword score for a passage of text."""
        lower_text = text.lower()
        score = 0
        detected_keywords = []

        for phrase, weight in VIRAL_KEYWORDS.items():
            pattern = r'\b' + re.escape(phrase) + r'\b'
            matches = len(re.findall(pattern, lower_text))
            if matches > 0:
                score += weight * min(matches, 3)
                detected_keywords.append(phrase)

        # Exclamation marks & question marks indicate high emotion
        exclamations = text.count("!")
        questions = text.count("?")
        score += min(exclamations * 5, 20)
        score += min(questions * 4, 16)

        # Word count density (fast speech)
        words = text.split()
        if len(words) > 25:
            score += 10

        normalized_score = min(round(score, 1), 100.0)

        return {
            "score": normalized_score,
            "keywords": list(set(detected_keywords)),
            "word_count": len(words)
        }
