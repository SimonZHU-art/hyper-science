"""Report the actual project commit count for today's Los Angeles date.

Scheduled development must run this before committing. Exit 1 means the daily
limit has been reached; exit 2 means history could not be inspected. No history
or timestamps are changed. Existing commits across local and remote refs count
once each, regardless of author.
"""

from datetime import datetime
import json
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo


def count_commits(log: str, today) -> int:
    zone = ZoneInfo("America/Los_Angeles")
    commits = set()
    for line in log.splitlines():
        sha, timestamp = line.split()
        if datetime.fromtimestamp(int(timestamp), zone).date() == today:
            commits.add(sha)
    return len(commits)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    zone = ZoneInfo("America/Los_Angeles")
    today = datetime.now(zone).date()
    result = subprocess.run(
        ["git", "log", "--all", "--format=%H %ct"], cwd=root,
        text=True, capture_output=True,
    )
    if result.returncode:
        print(json.dumps({"allowed": False, "error": "Could not inspect Git history."}))
        return 2
    try:
        count = count_commits(result.stdout, today)
    except (ValueError, OverflowError, OSError):
        print(json.dumps({"allowed": False, "error": "Could not interpret Git history."}))
        return 2
    print(json.dumps({
        "date": today.isoformat(), "timezone": zone.key,
        "commits_today": count, "limit": 3, "allowed": count < 3,
    }))
    return 0 if count < 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
