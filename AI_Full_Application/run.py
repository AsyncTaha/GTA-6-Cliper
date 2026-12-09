import os
import sys
import uvicorn

if __name__ == "__main__":
    print("=" * 60)
    print("  AI VIRAL GTA 6 STREAM CLIPPER - LAUNCHING SERVER")
    print("=" * 60)
    print("  Local UI: http://127.0.0.1:8000")
    print("  API Docs: http://127.0.0.1:8000/docs")
    print("  Default Video: dwitch_3gxk0n64.mp4")
    print("=" * 60)
    uvicorn.run("app.server:app", host="127.0.0.1", port=8000, reload=False)
