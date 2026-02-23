from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from src.models import ActionType, JobEvaluation, JobListing, JobRecord, JobStatus

DB_PATH = Path(__file__).parent.parent / "fitcheck.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            url TEXT,
            company_name TEXT,
            role_title TEXT,
            raw_data JSON,
            evaluation JSON,
            overall_score INTEGER,
            verdict TEXT,
            status TEXT DEFAULT 'pending',
            tailored_resume_path TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS application_log (
            id TEXT PRIMARY KEY,
            job_id TEXT REFERENCES jobs(id),
            action TEXT,
            details TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


def insert_job(job: JobListing, evaluation: JobEvaluation) -> str:
    conn = get_connection()
    conn.execute(
        """INSERT INTO jobs
           (id, url, company_name, role_title, raw_data, evaluation,
            overall_score, verdict, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            job.id,
            job.url,
            job.company_name,
            job.role_title,
            json.dumps(job.model_dump()),
            json.dumps(evaluation.model_dump()),
            evaluation.overall_score,
            evaluation.verdict.value,
            JobStatus.PENDING.value,
            datetime.utcnow().isoformat(),
            datetime.utcnow().isoformat(),
        ),
    )
    conn.commit()
    _log_action(conn, job.id, ActionType.EVALUATED, f"Score: {evaluation.overall_score}")
    conn.commit()
    conn.close()
    return job.id


def update_job_status(job_id: str, status: JobStatus, resume_path: str | None = None) -> None:
    conn = get_connection()
    params: list = [status.value, datetime.utcnow().isoformat()]
    sql = "UPDATE jobs SET status = ?, updated_at = ?"
    if resume_path:
        sql += ", tailored_resume_path = ?"
        params.append(resume_path)
    sql += " WHERE id = ?"
    params.append(job_id)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def update_job_notes(job_id: str, notes: str) -> None:
    conn = get_connection()
    conn.execute(
        "UPDATE jobs SET notes = ?, updated_at = ? WHERE id = ?",
        (notes, datetime.utcnow().isoformat(), job_id),
    )
    conn.commit()
    conn.close()


def get_job(job_id: str) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    return dict(row)


def get_job_by_url(url: str) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM jobs WHERE url = ?", (url,)).fetchone()
    conn.close()
    if row is None:
        return None
    return dict(row)


def list_jobs(status: JobStatus | None = None, limit: int = 50) -> list[dict]:
    conn = get_connection()
    if status:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
            (status.value, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats() -> dict:
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    by_status = {}
    for row in conn.execute("SELECT status, COUNT(*) as cnt FROM jobs GROUP BY status").fetchall():
        by_status[row["status"]] = row["cnt"]
    by_verdict = {}
    for row in conn.execute("SELECT verdict, COUNT(*) as cnt FROM jobs GROUP BY verdict").fetchall():
        by_verdict[row["verdict"]] = row["cnt"]
    avg_score = conn.execute("SELECT AVG(overall_score) FROM jobs WHERE overall_score IS NOT NULL").fetchone()[0]
    conn.close()
    return {
        "total": total,
        "by_status": by_status,
        "by_verdict": by_verdict,
        "avg_score": round(avg_score, 1) if avg_score else 0,
    }


def log_action(job_id: str, action: ActionType, details: str | None = None) -> None:
    conn = get_connection()
    _log_action(conn, job_id, action, details)
    conn.commit()
    conn.close()


def _log_action(conn: sqlite3.Connection, job_id: str, action: ActionType, details: str | None = None) -> None:
    conn.execute(
        "INSERT INTO application_log (id, job_id, action, details) VALUES (?, ?, ?, ?)",
        (str(uuid.uuid4()), job_id, action.value, details),
    )
