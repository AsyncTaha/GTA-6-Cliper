import csv

INPUT = "work/preannotated/batch_001_preannotated.csv"

SCORES = [
    "hook_strength", "surprise", "humor", "chaos", "action",
    "suspense", "emotional_reaction", "visual_interest",
    "unpredictability", "replay_potential", "shareability",
    "retention_potential", "payoff_strength", "clip_completeness",
    "event_intensity", "ending_quality", "story_clarity"
]

with open(INPUT, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

ranked = []

for row in rows:
    values = []

    for field in SCORES:
        value = row.get(field, "").strip()
        try:
            if value:
                values.append(float(value))
        except ValueError:
            pass

    if values:
        ranked.append((sum(values) / len(values), row))

ranked.sort(key=lambda x: x[0], reverse=True)

for rank, (score, row) in enumerate(ranked[:5], 1):
    print("\n" + "=" * 90)
    print(f"RANK {rank} | SCORE {score:.2f}/10")
    print("ID:", row.get("segment_id"))
    print("START:", row.get("start_hms"))
    print("LABEL:", row.get("ai_suggested_label"))
    print("TRANSCRIPT:", row.get("transcript_excerpt"))
    print("AI RATIONALE:", row.get("ai_rationale"))
    print("EVENT:", row.get("event_description"))
    print("NOTES:", row.get("notes"))

    print("\nINDIVIDUAL SCORES:")
    for field in SCORES:
        print(f"{field}: {row.get(field, '')}")

    print("=" * 90)