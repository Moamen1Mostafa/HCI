"""
Export the experiment logs from SQLite to CSV files (experiments/data/).

    python -m tools.export_experiments

Files:
  participants.csv     pid, condition order, age group, gender, tech experience
  trials.csv           one row per task attempt: time, success, errors, recognition failures, actions, gaze file
  events.csv           every interaction event during the trials
  questionnaires.csv   SUS / UES-SF / satisfaction answers (one row per item)
  emotions.csv         emotion timeline (our CNN) during the trials
Gaze points are already written live to experiments/gaze/<pid>_<condition>_<task>.csv  (x, y like labs/data-6.csv)
"""
import csv
import os
import sqlite3

from common.protocol import ROOT

OUT = os.path.join(ROOT, "experiments", "data")
TABLES = {"participants": "exp_participants", "trials": "exp_trials", "events": "exp_events",
          "questionnaires": "exp_questionnaires", "emotions": "exp_emotions"}


def export(db_path=os.path.join(ROOT, "data", "restaurant.db"), out=OUT):
    os.makedirs(out, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    for name, table in TABLES.items():
        rows = con.execute(f"SELECT * FROM {table}").fetchall()
        path = os.path.join(out, name + ".csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            cols = [d[0] for d in con.execute(f"SELECT * FROM {table} LIMIT 0").description]
            w.writerow(cols)
            for r in rows:
                w.writerow([r[c] for c in cols])
        print(f"{path}: {len(rows)} rows")
    return out


if __name__ == "__main__":
    export()
