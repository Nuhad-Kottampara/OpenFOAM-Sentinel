import sqlite3
from pathlib import Path


# --------------------------------------------------
# Database location
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATABASE_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATABASE_DIR / "sentinel.db"


# --------------------------------------------------
# Database connection
# --------------------------------------------------

def get_connection():

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    return connection


# --------------------------------------------------
# Database schema
# --------------------------------------------------

def initialize_database():

    schema = """

    CREATE TABLE IF NOT EXISTS simulations (

        run_id TEXT PRIMARY KEY,
        simulation_key TEXT NOT NULL,
        solver TEXT NOT NULL,
        case_path TEXT NOT NULL,
        log_path TEXT,
        status TEXT NOT NULL,
        evidence TEXT,
        started_at TEXT NOT NULL,
        last_seen_at TEXT,
        finished_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );


    CREATE TABLE IF NOT EXISTS process_samples (

        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        pid INTEGER NOT NULL,
        sampled_at TEXT NOT NULL,
        cpu_percent REAL,
        memory_rss_mb REAL,
        memory_vms_mb REAL,
        process_uptime_seconds REAL,
        thread_count INTEGER,

        FOREIGN KEY (run_id)
            REFERENCES simulations(run_id)
            ON DELETE CASCADE
    );


    CREATE TABLE IF NOT EXISTS log_records (

        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        captured_at TEXT NOT NULL,
        record_type TEXT,
        time_label TEXT,
        record_json TEXT NOT NULL,

        FOREIGN KEY (run_id)
            REFERENCES simulations(run_id)
            ON DELETE CASCADE
    );


    CREATE TABLE IF NOT EXISTS analysis_snapshots (

        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        captured_at TEXT NOT NULL,
        analysis_json TEXT NOT NULL,

        FOREIGN KEY (run_id)
            REFERENCES simulations(run_id)
            ON DELETE CASCADE
    );


    CREATE TABLE IF NOT EXISTS run_events (

        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        event_time TEXT NOT NULL,
        description TEXT,

        FOREIGN KEY (run_id)
            REFERENCES simulations(run_id)
            ON DELETE CASCADE
    );


    CREATE INDEX IF NOT EXISTS idx_process_samples_run
        ON process_samples(run_id);

    CREATE INDEX IF NOT EXISTS idx_log_records_run
        ON log_records(run_id);

    CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_run
        ON analysis_snapshots(run_id);

    CREATE INDEX IF NOT EXISTS idx_run_events_run
        ON run_events(run_id);

    """

    with get_connection() as connection:
        connection.executescript(schema)

    return DATABASE_PATH
