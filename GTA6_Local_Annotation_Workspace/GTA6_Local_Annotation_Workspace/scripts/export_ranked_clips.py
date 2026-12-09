
import csv
import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RANKED = ROOT / "work" / "preannotated" / "batch_001_ranked.csv"
REGISTRY = ROOT / "work" / "video_registry.csv"
OUT = ROOT / "work" / "clips_test"


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=3)
    args = parser.parse_args()

    ranked = read_csv(RANKED)
    registry = {r["video_key"]: r for r in read_csv(REGISTRY)}

    OUT.mkdir(parents=True, exist_ok=True)
    exported = 0

    for row in ranked[:args.top]:
        video_id = row["source_video_id"]
        source = registry.get(video_id, {}).get("video_file", "")
        start = float(row["start_seconds"])
        end = float(row["end_seconds"])
        rank = row["rank"]
        segment = row["segment_id"]

        if not source or not Path(source).exists():
            print(f"SKIP Rank {rank}: source file missing")
            continue

        duration = end - start
        output = OUT / f"rank_{int(rank):02d}_{segment}.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start),
            "-i", source,
            "-t", str(duration),
            "-map", "0:v:0",
            "-map", "0:a:0?",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "23",
            "-c:a", "aac",
            "-b:a", "128k",
            "-movflags", "+faststart",
            str(output)
        ]

        print(f"\nExporting Rank {rank}: {start:.1f}s - {end:.1f}s")
        result = subprocess.run(cmd)

        if result.returncode == 0 and output.exists():
            print(f"SUCCESS: {output.name}")
            exported += 1
        else:
            print(f"FAILED: Rank {rank}")

    print(f"\nFinished: {exported}/{args.top} clips exported")
    print(f"Output folder: {OUT}")


if __name__ == "__main__":
    main()
