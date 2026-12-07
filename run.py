"""
AI Timetable Generator — Entry Point
Run this file to start the application server.
"""
import uvicorn
import os
import sys

# Add the app directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  AEVUM — AI TIME ENGINE")
    print("  Centre for Artificial Intelligence")
    print("=" * 60)
    print("\n  Starting server...")
    print("  Open your browser at: http://localhost:8000")
    print("  Press Ctrl+C to stop\n")

    port = int(os.environ.get("PORT", 8000))
    is_prod = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("PORT"))

    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=port,
        reload=not is_prod,
        reload_excludes=["config.json", "timetable.db", "*.db", "*.db-journal", "*.db-wal", "*.db-shm"],
        log_level="info"
    )
