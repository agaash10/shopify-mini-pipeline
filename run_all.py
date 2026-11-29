"""
Run the whole project in order with one command:

    python run_all.py

Each step is a separate script so you can also run (and debug) them one by one.
If any step fails, we stop immediately: there's no point building reports on
top of data that failed its quality checks.
"""

import subprocess
import sys

STEPS = [
    ("1. Generate raw data", "src/generate_data.py"),
    ("2. Run ETL pipeline", "src/pipeline.py"),
    ("3. Data quality checks", "src/quality_checks.py"),
    ("4. Analytics + charts", "src/run_analytics.py"),
]

for title, script in STEPS:
    print(f"\n===== {title} =====")
    result = subprocess.run([sys.executable, script])
    if result.returncode != 0:
        print(f"\nStopped: '{script}' failed (exit code {result.returncode}).")
        sys.exit(result.returncode)

print("\nAll steps finished. See outputs/ for results and charts.")
