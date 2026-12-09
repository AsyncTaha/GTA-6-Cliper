import csv

INPUT = "work/preannotated/batch_001_preannotated.csv"
OUTPUT = "work/preannotated/batch_001_ranked.csv"

# Weighted scoring: more important viral characteristics receive higher weights.
WEIGHTS = {
    "hook_strength": 1.5,
    "action": 1.2,
    "chaos": 1.0,
    "surprise": 1.0,
    "humor": 0.8,
    "suspense": 1.0,
    "emotional_reaction": 1.0,
    "visual_interest": 0.8,
    "unpredictability": 1.0,
    "replay_potential": 1.3,
    "shareability": 1.3,
    "story_clarity": 1.2,
    "standalone_context": 1.0,
    "retention_potential": 1.3,
    "payoff_strength": 1.4,
    "clip_completeness": 1.3,
    "ending_quality": 1.0,
    "event_intensity": 1.2,
    "understandable_without_full_video": 1.0,
    "strong_beginning": 0.8,
    "satisfying_payoff": 1.2,
    "suitable_for_15_60s_short": 0.8,
    "has_natural_cut_point": 0.8,
    "ending_encourages_replay": 0.8,
}

with open(INPUT, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

ranked = []

for row in rows:
    weighted_total = 0
    weight_used = 0
    available = 0

    for field, weight in WEIGHTS.items():
        raw = row.get(field, "").strip()

        if raw.lower() in ("", "na", "none", "unknown"):
            continue

        try:
            value = float(raw)
        except ValueError:
            continue

        # Boolean-style fields are converted to 10 or 0.
        if field in (
            "understandable_without_full_video",
            "strong_beginning",
            "satisfying_payoff",
            "suitable_for_15_60s_short",
            "has_natural_cut_point",
            "ending_encourages_replay",
        ):
            value = 10 if value >= 1 else 0

        weighted_total += value * weight
        weight_used += weight
        available += 1

    if weight_used:
        score = weighted_total / weight_used

        # Completeness factor prevents sparse scoring from dominating.
        completeness = available / len(WEIGHTS)
        adjusted_score = score * (0.85 + 0.15 * completeness)

        ranked.append({
            "rank": 0,
            "score": round(adjusted_score, 2),
            "raw_score": round(score, 2),
            "rating_completeness": round(completeness * 100, 1),
            "segment_id": row.get("segment_id", ""),
            "start_hms": row.get("start_hms", ""),
            "start_seconds": row.get("start_seconds", ""),
            "end_seconds": row.get("end_seconds", ""),
            "label": row.get("ai_suggested_label", ""),
            "main_event": row.get("main_event", ""),
            "transcript_excerpt": row.get("transcript_excerpt", ""),
            "ai_rationale": row.get("ai_rationale", ""),
            "source_video_id": row.get("source_video_id", ""),
            "video_file": row.get("video_file", ""),
        })

ranked.sort(key=lambda x: x["score"], reverse=True)

for i, item in enumerate(ranked, 1):
    item["rank"] = i

print("\n" + "=" * 100)
print("             WEIGHTED GTA 6 VIRAL CLIP RANKING")
print("=" * 100)

for item in ranked:
    print(f"\nRank: {item['rank']} | Score: {item['score']}/10")
    print(f"Rating coverage: {item['rating_completeness']}%")
    print(f"Start: {item['start_hms']}")
    print(f"Segment: {item['segment_id']}")
    print(f"AI label: {item['label']}")
    print(f"Event: {item['main_event']}")
    print(f"Rationale: {item['ai_rationale']}")

if ranked:
    with open(OUTPUT, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ranked[0].keys())
        writer.writeheader()
        writer.writerows(ranked)

    print("\nRanked CSV saved to:", OUTPUT)