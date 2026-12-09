import os
import sys
import time
from app.pipeline import ClippingPipeline

def main():
    print("==================================================")
    print(" TESTING VIRAL GTA 6 CLIPPER PIPELINE ON STREAM")
    print(" Target File: dwitch_3gxk0n64.mp4")
    print("==================================================")

    target_video = os.path.abspath("dwitch_3gxk0n64.mp4")
    if not os.path.exists(target_video):
        print(f"Error: {target_video} not found!")
        return

    pipeline = ClippingPipeline(base_output_dir="output")

    # Configure job: Extract 3-4 viral clips for efficient testing on 8GB RAM
    settings = {
        "min_clips": 3,
        "max_clips": 4,
        "min_duration": 20.0,
        "max_duration": 35.0,
        "target_duration": 28.0,
        "layout": "blurred_background",
        "whisper_model": "tiny"
    }

    job_id = pipeline.create_job(target_video, is_youtube=False, settings=settings)
    print(f"Created Job ID: {job_id}")

    # Run pipeline synchronously in test script
    pipeline._execute_pipeline(job_id)

    job = pipeline.get_job(job_id)
    print(f"\nPipeline Final Status: {job.get('status')}")
    if job.get("status") == "completed":
        clips = job.get("clips", [])
        print(f"\nSUCCESS! Generated {len(clips)} viral clips:")
        for i, c in enumerate(clips, 1):
            print(f"\n--- Clip #{i}: {c['title']} ---")
            print(f"  Virality Score: {c['virality_score']}/100")
            print(f"  Gemini Evaluated: {c.get('is_gemini_evaluated')} ({c.get('evaluation_mode')})")
            print(f"  AI Label: {c.get('ai_label')} | 24-Factor Rubric: {c.get('score_0_to_10')}/10 (Completeness: {c.get('rating_completeness_pct')}%)")
            print(f"  Timestamp: {c['start']:.1f}s -> {c['end']:.1f}s (Duration: {c['duration']:.1f}s)")
            print(f"  Hook: {c['hook']}")
            print(f"  AI Rationale: {c['reason']}")
            print(f"  Metrics: {c.get('metrics')}")
            print(f"  Rendered MP4: {c['file_path']} (Exists: {os.path.exists(c['file_path'])})")
            print(f"  File Size: {os.path.getsize(c['file_path'])/(1024*1024):.2f} MB")
            print(f"  Subtitles: {c['subtitles_file']} (Exists: {os.path.exists(c['subtitles_file'])})")

        zip_file = pipeline.create_zip_package(job_id)
        if zip_file and os.path.exists(zip_file):
            print(f"\nZIP Archive Created: {zip_file} (Size: {os.path.getsize(zip_file)/(1024*1024):.2f} MB)")
    else:
        print(f"Error: {job.get('error')}")

if __name__ == "__main__":
    main()
