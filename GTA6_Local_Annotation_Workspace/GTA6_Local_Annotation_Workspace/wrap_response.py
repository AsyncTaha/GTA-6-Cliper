import json
from pathlib import Path

segment_id = "local_6083e04c_00338_00371"

response = json.loads(
    Path("claude_response.json").read_text(encoding="utf-8")
)

entry = {
    "segment_id": segment_id,
    "response": response,
    "model": "Claude"
}

Path("my_answers.jsonl").write_text(
    json.dumps(entry, ensure_ascii=False) + "\n",
    encoding="utf-8"
)

print("Created my_answers.jsonl")
print("Segment:", segment_id)