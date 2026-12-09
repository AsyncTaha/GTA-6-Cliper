import csv
import shutil
from pathlib import Path

registry = Path("work/video_registry.csv")
video = Path("inputs/videos/ymCHX_Dcc-U.mp4")
target_key = "local_6083e04c"

if not video.exists():
    raise SystemExit(f"Video not found: {video}")

backup = registry.with_suffix(".csv.bak")
shutil.copy2(registry, backup)

with registry.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)
    headers = reader.fieldnames
    rows = list(reader)

found = False

for row in rows:
    if row["video_key"] == target_key:
        row["video_file"] = str(video.resolve())
        found = True
        print("Updated:", row["video_key"], row["video_file"])

if not found:
    raise SystemExit(f"Registry key not found: {target_key}")

with registry.open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)

print("Registry repaired.")
print("Backup saved:", backup)