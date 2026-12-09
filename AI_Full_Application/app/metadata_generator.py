import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.gta6_engine_adapter import sanitize_error

# GTA 6 specific viral templates (used ONLY when GTA 6 evidence is present)
TITLE_TEMPLATES_GTA6_NPC = [
    "GTA 6 NPCs Are Actually INSANE 💀",
    "This GTA 6 NPC Had Personal Beef 😭",
    "The Most Unhinged NPC Interaction in GTA 6",
    "Did This NPC Really Just Do That?! 💀",
    "GTA 6 NPC Logic Makes Zero Sense 😂",
]

TITLE_TEMPLATES_GTA6_CHASE = [
    "This GTA 6 Police Chase Went Completely WRONG 🚨",
    "How Did We Even Survive This GTA 6 Chase?! 💀",
    "5-Star Police Chase in GTA 6 is UNREAL 🚔💥",
    "The Most Insane Police Escape in GTA 6 History",
    "When GTA 6 Cops Take Things Way Too Seriously 😭",
]

TITLE_TEMPLATES_GTA6_FAIL_CRASH = [
    "Bro What Just Happened?! 🚗💥",
    "I Was NOT Expecting This in GTA 6...",
    "The Most Unexpected Crash in GTA 6 😂💀",
    "Instant Karma Strikes in GTA 6 💀",
    "Physics Decided to Leave the Chat 😭",
]

TITLE_TEMPLATES_GTA6_REACTION = [
    "Streamer Completely Lost It Here 😂💀",
    "No Way This Actually Just Happened...",
    "The Moment Everything Went to Hell in GTA 6 💀",
    "Wait For The Ending... Bro Was Speechless 😭",
    "GTA 6 Never Fails to Surprise Us 💀",
]

# Neutral templates (used when subject/game is uncertain or real-life footage)
TITLE_TEMPLATES_NEUTRAL = [
    "Wait Until You See What Happens Next 😳",
    "I Was NOT Expecting That Ending...",
    "Watch Closely—Blink and You'll Miss It 👀",
    "How Did That Actually Just Happen?!",
    "Wait For The Final Seconds... 😭",
]

HOOK_TEMPLATES_NEUTRAL = [
    "Wait until you see the ending...",
    "You won't believe what happens next.",
    "Watch closely in 3, 2, 1...",
    "Pay attention to what happens right here.",
    "Wait for the last few seconds.",
]

# Ordered patterns for identifying supported games from explicit evidence
KNOWN_GAME_PATTERNS = [
    ("Minecraft", re.compile(r"\b(minecraft|creeper|enderman|nether|redstone|mojang)\b", re.I)),
    ("Fortnite", re.compile(r"\b(fortnite|battle bus|tilted towers|victory royale|v-?bucks)\b", re.I)),
    ("Valorant", re.compile(r"\b(valorant|jett|reyna|sage|spike planted|radiant)\b", re.I)),
    ("Cyberpunk 2077", re.compile(r"\b(cyberpunk\s*2077|cyberpunk|night city|johnny silverhand|arasaka)\b", re.I)),
    ("Elden Ring", re.compile(r"\b(elden ring|malenia|tarnished|lands between|radahn)\b", re.I)),
    ("Red Dead Redemption 2", re.compile(r"\b(red dead|rdr2|arthur morgan|dutch van der linde|saint denis)\b", re.I)),
    ("Call of Duty", re.compile(r"\b(call of duty|warzone|gulag|modern warfare|black ops)\b", re.I)),
    ("Apex Legends", re.compile(r"\b(apex legends|wraith|octane|pathfinder|apex)\b", re.I)),
    ("Counter-Strike 2", re.compile(r"\b(counter[- ]strike|cs2|csgo|awp ace)\b", re.I)),
    ("Rocket League", re.compile(r"\b(rocket league|flip reset|musty flick)\b", re.I)),
    ("League of Legends", re.compile(r"\b(league of legends|summoner'?s rift|pentakill)\b", re.I)),
    ("Roblox", re.compile(r"\b(roblox|obby|blox fruits)\b", re.I)),
    ("GTA V", re.compile(r"\b(gta\s*v|gta\s*5|fivem|los santos|trevor philips|michael de santa)\b", re.I)),
]

GTA6_EVIDENCE_RX = re.compile(
    r"\b(gta\s*6|gta\s*vi|grand theft auto\s*(vi|6)|vice city|leonida|lucia)\b",
    re.I,
)
REAL_LIFE_EVIDENCE_RX = re.compile(
    r"(real[- ]life|live[- ]action|not\s+(?:a\s+)?(?:video\s+)?gam(?:e|ing)|non[- ]gaming|not\s+gta|irl\b|vlog\b|podcast\b|interview\b|documentary\b)",
    re.I,
)
GTA_HALLUCINATION_RX = re.compile(
    r"(#?\bgta\s*6\b|#?\bgta\s*vi\b|#?gtaclips\b|#?gta6clips\b|grand\s*theft\s*auto)",
    re.I,
)


def detect_content_context(clip: Dict[str, Any]) -> Dict[str, Any]:
    """Infer content classification strictly from observed evidence in clip data."""
    parts = [
        str(clip.get("main_event") or ""),
        str(clip.get("ai_rationale") or ""),
        str(clip.get("transcript_text") or ""),
        str(clip.get("source_title") or ""),
        " ".join(str(k) for k in (clip.get("detected_keywords") or [])),
        " ".join(str(u) for u in (clip.get("uncertainties") or [])),
    ]
    evidence_text = " ".join(p for p in parts if p).strip()
    ai_only_text = " ".join(
        str(clip.get(k) or "") for k in ("main_event", "ai_rationale", "source_title")
    ).strip()

    # 1. Explicit real-life / non-gaming detection takes precedence
    if REAL_LIFE_EVIDENCE_RX.search(ai_only_text) or REAL_LIFE_EVIDENCE_RX.search(evidence_text):
        return {"content_type": "real_life", "subject": None, "evidence_summary": "real-life / non-gaming footage"}

    # 2. Explicit other-game detection (before GTA 6 unless GTA 6 explicitly matches)
    if GTA6_EVIDENCE_RX.search(evidence_text):
        return {"content_type": "gta6", "subject": "GTA 6", "evidence_summary": "GTA 6 gameplay/dialogue"}

    for game_name, pattern in KNOWN_GAME_PATTERNS:
        if pattern.search(evidence_text):
            return {"content_type": "other_game", "subject": game_name, "evidence_summary": f"{game_name} gameplay"}

    # 3. Uncertain / unclassified / insufficient evidence -> neutral metadata
    return {"content_type": "uncertain", "subject": None, "evidence_summary": "uncertain or unspecified subject"}


class MetadataGenerator:
    """Generates viral titles, opening hooks, descriptions, tags, and selection reasons."""

    CACHE_VERSION = "v2_content_aware"

    def __init__(self, gemini_api_key: Optional[str] = None, cache_file: Optional[Path] = None):
        self.api_key = gemini_api_key or os.environ.get("GEMINI_API_KEY")
        self.cache_file = cache_file or (Path(__file__).resolve().parent.parent / "output" / "temp" / "metadata_cache.json")
        self.cache: Dict[str, Any] = self._load_cache()

    def _load_cache(self) -> Dict[str, Any]:
        if self.cache_file.exists():
            try:
                return json.loads(self.cache_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_cache(self):
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(self.cache, indent=2), encoding="utf-8")
        except Exception:
            pass

    @classmethod
    def _cache_key(cls, clip: Dict[str, Any], ctx: Optional[Dict[str, Any]] = None) -> str:
        ctx = ctx or detect_content_context(clip)
        payload = (
            f"{cls.CACHE_VERSION}_{ctx['content_type']}_{ctx.get('subject') or ''}_"
            f"{clip.get('video_fingerprint', '')}_{clip.get('start')}_{clip.get('end')}_"
            f"{clip.get('is_gemini_evaluated', False)}_{clip.get('main_event', '')}_"
            f"{clip.get('ai_rationale', '')}_{clip.get('transcript_text', '')}_"
            f"{clip.get('source_title', '')}"
        )
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    def generate_metadata_for_clip(self, clip: Dict[str, Any], clip_index: int) -> Dict[str, Any]:
        """Generates content-aware viral metadata for a detected clip."""
        ctx = detect_content_context(clip)
        ck = self._cache_key(clip, ctx)
        if ck in self.cache:
            cached = dict(self.cache[ck])
            cached["virality_score"] = clip.get("virality_score", cached.get("virality_score", 0.0))
            cached["start"] = clip["start"]
            cached["end"] = clip["end"]
            cached["duration"] = clip["duration"]
            cached["content_type"] = ctx["content_type"]
            if clip.get("ai_rationale"):
                cached["reason"] = clip["ai_rationale"]
            return self._enforce_content_guardrails(cached, ctx, clip, clip_index)

        metadata_error = None
        if self.api_key:
            try:
                ai_meta = self._generate_with_gemini(clip, ctx)
                if ai_meta:
                    ai_meta["metadata_source"] = "gemini"
                    ai_meta["content_type"] = ctx["content_type"]
                    ai_meta = self._enforce_content_guardrails(ai_meta, ctx, clip, clip_index)
                    self.cache[ck] = ai_meta
                    self._save_cache()
                    return ai_meta
            except Exception as e:
                metadata_error = sanitize_error(f"Gemini metadata generation failed: {e}", self.api_key)

        fallback = self._generate_heuristic(clip, clip_index, ctx=ctx)
        fallback["metadata_source"] = "heuristic_fallback"
        fallback["content_type"] = ctx["content_type"]
        if metadata_error:
            fallback["metadata_error"] = metadata_error
        return fallback

    def _enforce_content_guardrails(
        self,
        data: Dict[str, Any],
        ctx: Dict[str, Any],
        clip: Dict[str, Any],
        clip_index: int,
    ) -> Dict[str, Any]:
        """Prevent GTA 6 labels from leaking onto real-life, other-game, or uncertain clips."""
        ctype = ctx["content_type"]
        if ctype == "gta6":
            return data

        # Strip any accidental GTA 6 mentions in AI-generated metadata for non-GTA / uncertain content
        fallback = self._generate_heuristic(clip, clip_index, ctx=ctx)
        for field in ("title", "hook", "description"):
            val = str(data.get(field) or "")
            if GTA_HALLUCINATION_RX.search(val):
                data[field] = fallback[field]

        tags = data.get("hashtags")
        if isinstance(tags, list):
            cleaned_tags = [t for t in tags if not GTA_HALLUCINATION_RX.search(str(t))]
            data["hashtags"] = cleaned_tags if cleaned_tags else fallback["hashtags"]
        else:
            data["hashtags"] = fallback["hashtags"]

        if ctype == "real_life":
            # Ensure gaming hashtags aren't forced on real-life footage if none remain
            data["hashtags"] = [t for t in data["hashtags"] if str(t).lower() not in ("#gaming", "#funnygaming", "#gamingmoments")] or fallback["hashtags"]

        return data

    def _generate_heuristic(
        self,
        clip: Dict[str, Any],
        clip_index: int,
        ctx: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        ctx = ctx or detect_content_context(clip)
        ctype = ctx["content_type"]
        subject = ctx.get("subject")

        keywords = [k.lower() for k in clip.get("detected_keywords", [])]
        transcript = clip.get("transcript_text", "").strip()
        transcript_low = transcript.lower()
        ai_rationale = clip.get("ai_rationale")
        main_event = (clip.get("main_event") or "").strip()

        if ctype == "gta6":
            is_chase = any(k in ["cops", "police", "wanted", "stars", "chase", "busted", "heli"] for k in keywords) or "cop" in transcript_low or "police" in transcript_low
            is_npc = any(k in ["npc", "npcs", "idiot", "stupid", "guy", "walk"] for k in keywords) or "npc" in transcript_low
            is_crash = any(k in ["crash", "crashed", "jump", "flying", "exploded", "car"] for k in keywords) or "crash" in transcript_low
            is_shock = any(k in ["no way", "oh my god", "what just happened", "bro what", "wait what"] for k in keywords) or "what" in transcript_low

            if main_event:
                title = f"{main_event[:50]} - GTA 6 💀"
                reason = ai_rationale or "High-impact GTA 6 gameplay moment identified by Gemini Vision."
                hook = "Wait until you see this moment in GTA 6... 💀"
            elif is_chase:
                title = TITLE_TEMPLATES_GTA6_CHASE[(clip_index - 1) % len(TITLE_TEMPLATES_GTA6_CHASE)]
                reason = ai_rationale or "High-intensity police pursuit featuring rapid gameplay movement and escalating combat pressure."
                hook = "Wait until you see how this chase ends... 🚔"
            elif is_npc:
                title = TITLE_TEMPLATES_GTA6_NPC[(clip_index - 1) % len(TITLE_TEMPLATES_GTA6_NPC)]
                reason = ai_rationale or "Bizarre and hilarious NPC interaction displaying unexpected dialogue and AI behavior."
                hook = "This NPC literally had zero survival instinct 💀"
            elif is_crash:
                title = TITLE_TEMPLATES_GTA6_FAIL_CRASH[(clip_index - 1) % len(TITLE_TEMPLATES_GTA6_FAIL_CRASH)]
                reason = ai_rationale or "Sudden catastrophic vehicle collision with chaotic physics and high audio impact."
                hook = "Physics completely broke right here 🚗💥"
            elif is_shock:
                title = TITLE_TEMPLATES_GTA6_REACTION[(clip_index - 1) % len(TITLE_TEMPLATES_GTA6_REACTION)]
                reason = ai_rationale or "Massive audio spike capturing explosive streamer disbelief and genuine laughter."
                hook = "Bro was genuinely speechless after this 💀"
            else:
                title = f"The Most Unexpected GTA 6 Moment #{clip_index} 💀"
                reason = ai_rationale or "High combined excitement score with rapid gameplay progression and viewer retention hooks."
                hook = HOOK_TEMPLATES_NEUTRAL[(clip_index - 1) % len(HOOK_TEMPLATES_NEUTRAL)]

            if len(transcript_low) > 10:
                words = transcript.split()
                if 3 <= len(words) <= 7:
                    title = f'"{transcript.capitalize()}" - GTA 6 💀'

            hashtags = ["#GTA6", "#Shorts", "#Gaming", "#GTAClips", "#ViralMoments", "#GrandTheftAuto", "#FunnyGaming"]
            description = (
                f"{title}\n\n"
                f"The chaos in GTA 6 never stops! What would you do in this situation? Drop a comment below! 👇\n\n"
                + " ".join(hashtags)
            )
        elif ctype == "other_game" and subject:
            game_tag = "#" + re.sub(r"[^A-Za-z0-9]", "", subject)
            if main_event:
                title = f"{main_event[:45]} ({subject})"
            elif len(transcript) > 10 and 3 <= len(transcript.split()) <= 7:
                title = f'"{transcript.capitalize()}" ({subject})'
            else:
                title = f"Unbelievable {subject} Moment #{clip_index}"

            hook = HOOK_TEMPLATES_NEUTRAL[(clip_index - 1) % len(HOOK_TEMPLATES_NEUTRAL)]
            reason = ai_rationale or f"Notable {subject} gameplay clip selected from audio/visual signals."
            hashtags = [game_tag, "#Gaming", "#Shorts", "#GamingClips", "#ViralMoments"]
            description = (
                f"{title}\n\n"
                f"Did you expect that in {subject}? Share your thoughts below!\n\n"
                + " ".join(hashtags)
            )
        else:
            # Neutral fallback for real_life or uncertain content — never invent a game
            if main_event:
                title = main_event[:55]
            elif len(transcript) > 10 and 3 <= len(transcript.split()) <= 7:
                title = f'"{transcript.capitalize()}"'
            else:
                title = TITLE_TEMPLATES_NEUTRAL[(clip_index - 1) % len(TITLE_TEMPLATES_NEUTRAL)]

            hook = HOOK_TEMPLATES_NEUTRAL[(clip_index - 1) % len(HOOK_TEMPLATES_NEUTRAL)]
            reason = ai_rationale or "Clip selected from observed audio dynamics, speech context, and visual cues."
            hashtags = ["#Shorts", "#Viral", "#Clips", "#Highlights", "#Moments"]
            description = (
                f"{title}\n\n"
                f"What did you think of this moment? Let us know in the comments!\n\n"
                + " ".join(hashtags)
            )

        return {
            "title": title,
            "hook": hook,
            "description": description,
            "hashtags": hashtags,
            "reason": reason,
            "content_type": ctype,
            "virality_score": clip.get("virality_score", 0.0),
            "start": clip["start"],
            "end": clip["end"],
            "duration": clip["duration"],
        }

    def _generate_with_gemini(self, clip: Dict[str, Any], ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from google import genai
        client = genai.Client(api_key=self.api_key)
        ai_rationale = clip.get("ai_rationale", "")
        main_event = clip.get("main_event", "")
        source_title = clip.get("source_title", "")
        ctype = ctx["content_type"]
        subject = ctx.get("subject")

        if ctype == "gta6":
            guidance = "Evidence indicates GTA 6 gameplay; write tailored GTA 6 Shorts metadata."
        elif ctype == "other_game" and subject:
            guidance = f"Evidence indicates {subject} gameplay (NOT GTA 6). Write metadata specifically for {subject}."
        elif ctype == "real_life":
            guidance = "Evidence indicates real-life / non-gaming footage. NEVER mention GTA 6 or any video game."
        else:
            guidance = (
                "The game or subject is uncertain. Write accurate, engaging neutral metadata grounded ONLY in the "
                "observed transcript and visual rationale without inventing any game or subject."
            )

        prompt = (
            f"Act as a viral YouTube Shorts / TikTok content strategist.\n"
            f"Content classification: {ctype} ({guidance})\n"
            f"Analyze this clip data:\n"
            f"- Source title (if known): \"{source_title}\"\n"
            f"- Observed main event: \"{main_event}\"\n"
            f"- Visual analysis rationale: \"{ai_rationale}\"\n"
            f"- AI quality label: \"{clip.get('ai_label', '')}\"\n"
            f"- Transcript dialogue: \"{clip.get('transcript_text', '')}\"\n"
            f"- Keywords: {clip.get('detected_keywords', [])}\n"
            f"- Virality score: {clip.get('virality_score', 0)}\n"
            f"- Duration: {clip.get('duration')}s\n\n"
            f"Rules:\n"
            f"- Do NOT assume GTA 6 or any video game unless clearly supported by the evidence above.\n"
            f"- Never label real-life footage as GTA 6.\n"
            f"- Generate a JSON response with:\n"
            f"  1. 'title': Punchy Shorts title (under 55 chars, max 1 emoji).\n"
            f"  2. 'hook': 1-sentence opening hook for the first 3 seconds.\n"
            f"  3. 'description': Engaging Shorts description with call to action.\n"
            f"  4. 'hashtags': Array of 5-7 relevant hashtags.\n"
            f"  5. 'reason': Concise 1-sentence explanation grounded in the evidence.\n\n"
            f"Return ONLY raw valid JSON, no markdown formatting."
        )
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        raw = response.text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        data = json.loads(raw.strip())
        data["virality_score"] = clip.get("virality_score", 0.0)
        data["start"] = clip["start"]
        data["end"] = clip["end"]
        data["duration"] = clip["duration"]
        if ai_rationale:
            data["reason"] = ai_rationale
        return data
