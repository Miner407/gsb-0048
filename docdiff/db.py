"""
数据库层 - SQLite schema 和 CRUD 操作
"""
import sqlite3
import os
import hashlib
from contextlib import contextmanager
from typing import List, Dict, Any, Optional, Tuple


def get_default_db_path() -> str:
    return os.path.join(os.getcwd(), "docdiff.db")


class Database:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or get_default_db_path()
        self._init_db()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.executescript("""
            CREATE TABLE IF NOT EXISTS versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                title TEXT,
                tags TEXT DEFAULT '',
                file_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (version_id) REFERENCES versions(id) ON DELETE CASCADE,
                UNIQUE(version_id, file_path)
            );

            CREATE TABLE IF NOT EXISTS paragraphs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                heading_level INTEGER DEFAULT 0,
                heading_text TEXT,
                paragraph_number INTEGER NOT NULL,
                content TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                section_path TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_paragraphs_doc ON paragraphs(document_id);
            CREATE INDEX IF NOT EXISTS idx_paragraphs_hash ON paragraphs(content_hash);
            CREATE INDEX IF NOT EXISTS idx_paragraphs_section ON paragraphs(section_path);

            CREATE TABLE IF NOT EXISTS diffs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                old_version_id INTEGER,
                new_version_id INTEGER NOT NULL,
                diff_type TEXT NOT NULL,
                file_path TEXT NOT NULL,
                old_section_path TEXT,
                new_section_path TEXT,
                old_heading_level INTEGER,
                new_heading_level INTEGER,
                old_paragraph_number INTEGER,
                new_paragraph_number INTEGER,
                old_content TEXT,
                new_content TEXT,
                old_content_hash TEXT,
                new_content_hash TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (old_version_id) REFERENCES versions(id) ON DELETE SET NULL,
                FOREIGN KEY (new_version_id) REFERENCES versions(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_diffs_type ON diffs(diff_type);
            CREATE INDEX IF NOT EXISTS idx_diffs_file ON diffs(file_path);

            CREATE TABLE IF NOT EXISTS diff_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diff_id INTEGER NOT NULL UNIQUE,
                impact_level TEXT DEFAULT 'medium',
                assignee TEXT,
                review_status TEXT DEFAULT 'pending',
                comment TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (diff_id) REFERENCES diffs(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_reviews_status ON diff_reviews(review_status);
            CREATE INDEX IF NOT EXISTS idx_reviews_impact ON diff_reviews(impact_level);
            CREATE INDEX IF NOT EXISTS idx_reviews_assignee ON diff_reviews(assignee);

            CREATE TABLE IF NOT EXISTS review_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                old_version_id INTEGER,
                new_version_id INTEGER NOT NULL,
                owner TEXT NOT NULL,
                deadline DATE,
                target_completion_rate REAL DEFAULT 1.0,
                status TEXT DEFAULT 'active',
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (old_version_id) REFERENCES versions(id) ON DELETE SET NULL,
                FOREIGN KEY (new_version_id) REFERENCES versions(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_batches_status ON review_batches(status);
            CREATE INDEX IF NOT EXISTS idx_batches_owner ON review_batches(owner);
            CREATE INDEX IF NOT EXISTS idx_batches_versions ON review_batches(old_version_id, new_version_id);

            CREATE TABLE IF NOT EXISTS batch_diff_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                diff_id INTEGER NOT NULL,
                assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (batch_id) REFERENCES review_batches(id) ON DELETE CASCADE,
                FOREIGN KEY (diff_id) REFERENCES diffs(id) ON DELETE CASCADE,
                UNIQUE(batch_id, diff_id)
            );
            CREATE INDEX IF NOT EXISTS idx_assignments_batch ON batch_diff_assignments(batch_id);
            CREATE INDEX IF NOT EXISTS idx_assignments_diff ON batch_diff_assignments(diff_id);

            CREATE TABLE IF NOT EXISTS diff_quality (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diff_id INTEGER NOT NULL UNIQUE,
                risk_score INTEGER DEFAULT 0,
                risk_level TEXT DEFAULT 'low',
                content_length_change_ratio REAL DEFAULT 0.0,
                is_cross_file_move INTEGER DEFAULT 0,
                has_no_assignee INTEGER DEFAULT 0,
                directory_weight INTEGER DEFAULT 0,
                type_weight INTEGER DEFAULT 0,
                level_change_weight INTEGER DEFAULT 0,
                analyzed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (diff_id) REFERENCES diffs(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_quality_risk ON diff_quality(risk_level);
            CREATE INDEX IF NOT EXISTS idx_quality_score ON diff_quality(risk_score);
            """)

    # ---------- Version ----------
    def create_version(self, name: str, description: str = "") -> int:
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO versions (name, description) VALUES (?, ?)",
                (name, description)
            )
            return cursor.lastrowid

    def get_version(self, version_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM versions WHERE id = ?", (version_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_version_by_name(self, name: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM versions WHERE name = ?", (name,)
            ).fetchone()
            return dict(row) if row else None

    def list_versions(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM versions ORDER BY created_at"
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------- Document ----------
    def add_document(self, version_id: int, file_path: str, title: str,
                     tags: str, file_hash: str) -> int:
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO documents (version_id, file_path, title, tags, file_hash)
                VALUES (?, ?, ?, ?, ?)
            """, (version_id, file_path, title, tags, file_hash))
            return cursor.lastrowid

    def get_documents(self, version_id: int) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE version_id = ?", (version_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------- Paragraph ----------
    def add_paragraph(self, document_id: int, heading_level: int,
                      heading_text: str, paragraph_number: int,
                      content: str, section_path: str) -> int:
        content_hash = hashlib.sha256(content.strip().encode("utf-8")).hexdigest()
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO paragraphs (document_id, heading_level, heading_text,
                    paragraph_number, content, content_hash, section_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (document_id, heading_level, heading_text,
                  paragraph_number, content, content_hash, section_path))
            return cursor.lastrowid

    def get_paragraphs(self, document_id: int) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT * FROM paragraphs
                WHERE document_id = ? ORDER BY paragraph_number
            """, (document_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_all_paragraphs_by_version(self, version_id: int) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT p.*, d.file_path, d.tags FROM paragraphs p
                JOIN documents d ON p.document_id = d.id
                WHERE d.version_id = ?
                ORDER BY d.file_path, p.paragraph_number
            """, (version_id,)).fetchall()
            return [dict(r) for r in rows]

    # ---------- Diff ----------
    def clear_diffs(self, new_version_id: int, old_version_id: Optional[int] = None):
        with self._conn() as conn:
            if old_version_id:
                conn.execute("""
                    DELETE FROM diffs WHERE new_version_id = ? AND old_version_id = ?
                """, (new_version_id, old_version_id))
            else:
                conn.execute("DELETE FROM diffs WHERE new_version_id = ?", (new_version_id,))

    def add_diff(self, **kwargs) -> int:
        columns = ", ".join(kwargs.keys())
        placeholders = ", ".join(["?"] * len(kwargs))
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"INSERT INTO diffs ({columns}) VALUES ({placeholders})",
                tuple(kwargs.values())
            )
            return cursor.lastrowid

    def get_diffs(self, new_version_id: int,
                  old_version_id: Optional[int] = None) -> List[Dict]:
        with self._conn() as conn:
            if old_version_id:
                rows = conn.execute("""
                    SELECT d.*, r.impact_level, r.assignee, r.review_status, r.comment
                    FROM diffs d LEFT JOIN diff_reviews r ON d.id = r.diff_id
                    WHERE d.new_version_id = ? AND d.old_version_id = ?
                    ORDER BY d.file_path, d.id
                """, (new_version_id, old_version_id)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT d.*, r.impact_level, r.assignee, r.review_status, r.comment
                    FROM diffs d LEFT JOIN diff_reviews r ON d.id = r.diff_id
                    WHERE d.new_version_id = ? AND d.old_version_id IS NULL
                    ORDER BY d.file_path, d.id
                """, (new_version_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_diff_by_id(self, diff_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("""
                SELECT d.*, r.impact_level, r.assignee, r.review_status, r.comment
                FROM diffs d LEFT JOIN diff_reviews r ON d.id = r.diff_id
                WHERE d.id = ?
            """, (diff_id,)).fetchone()
            return dict(row) if row else None

    # ---------- Diff Review ----------
    def upsert_review(self, diff_id: int, impact_level: Optional[str] = None,
                      assignee: Optional[str] = None,
                      review_status: Optional[str] = None,
                      comment: Optional[str] = None):
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT id FROM diff_reviews WHERE diff_id = ?", (diff_id,)
            ).fetchone()

            updates = {}
            if impact_level is not None:
                updates["impact_level"] = impact_level
            if assignee is not None:
                updates["assignee"] = assignee
            if review_status is not None:
                updates["review_status"] = review_status
            if comment is not None:
                updates["comment"] = comment

            if existing:
                if updates:
                    set_clause = ", ".join(f"{k} = ?" for k in updates)
                    params = list(updates.values()) + [diff_id]
                    conn.execute(
                        f"UPDATE diff_reviews SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE diff_id = ?",
                        params
                    )
            else:
                columns = ["diff_id"] + list(updates.keys())
                placeholders = ", ".join(["?"] * len(columns))
                params = [diff_id] + list(updates.values())
                conn.execute(
                    f"INSERT INTO diff_reviews ({', '.join(columns)}) VALUES ({placeholders})",
                    params
                )

    # ---------- Filter ----------
    def filter_diffs(self, new_version_id: int,
                     old_version_id: Optional[int] = None,
                     directory: Optional[str] = None,
                     tags: Optional[List[str]] = None,
                     impact_level: Optional[str] = None,
                     review_status: Optional[str] = None,
                     diff_type: Optional[str] = None) -> List[Dict]:
        query = """
            SELECT DISTINCT d.*, r.impact_level, r.assignee, r.review_status, r.comment
            FROM diffs d
            LEFT JOIN diff_reviews r ON d.id = r.diff_id
            WHERE d.new_version_id = ?
        """
        params: List[Any] = [new_version_id]

        if old_version_id is not None:
            query += " AND d.old_version_id = ?"
            params.append(old_version_id)
        else:
            query += " AND d.old_version_id IS NULL"

        if directory:
            query += " AND d.file_path LIKE ?"
            params.append(f"{directory}%")

        if tags and len(tags) > 0:
            # join to get tags from documents
            query = query.replace(
                "FROM diffs d",
                "FROM diffs d JOIN documents doc ON doc.file_path = d.file_path AND doc.version_id = d.new_version_id"
            )
            tag_conditions = " OR ".join(["doc.tags LIKE ?" for _ in tags])
            query += f" AND ({tag_conditions})"
            for t in tags:
                params.append(f"%{t}%")

        if impact_level:
            query += " AND r.impact_level = ?"
            params.append(impact_level)

        if review_status:
            query += " AND r.review_status = ?"
            params.append(review_status)

        if diff_type:
            query += " AND d.diff_type = ?"
            params.append(diff_type)

        query += " ORDER BY d.file_path, d.id"

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    # ---------- Review Batches ----------
    def create_batch(self, name: str, new_version_id: int, owner: str,
                     old_version_id: Optional[int] = None,
                     deadline: Optional[str] = None,
                     target_completion_rate: float = 1.0,
                     status: str = "active",
                     description: str = "") -> int:
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO review_batches
                (name, old_version_id, new_version_id, owner, deadline,
                 target_completion_rate, status, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, old_version_id, new_version_id, owner, deadline,
                  target_completion_rate, status, description))
            return cursor.lastrowid

    def get_batch(self, batch_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("""
                SELECT b.*,
                       v_old.name as old_version_name,
                       v_new.name as new_version_name
                FROM review_batches b
                LEFT JOIN versions v_old ON b.old_version_id = v_old.id
                LEFT JOIN versions v_new ON b.new_version_id = v_new.id
                WHERE b.id = ?
            """, (batch_id,)).fetchone()
            return dict(row) if row else None

    def get_batch_by_name(self, name: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("""
                SELECT b.*,
                       v_old.name as old_version_name,
                       v_new.name as new_version_name
                FROM review_batches b
                LEFT JOIN versions v_old ON b.old_version_id = v_old.id
                LEFT JOIN versions v_new ON b.new_version_id = v_new.id
                WHERE b.name = ?
            """, (name,)).fetchone()
            return dict(row) if row else None

    def list_batches(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT b.*,
                       v_old.name as old_version_name,
                       v_new.name as new_version_name
                FROM review_batches b
                LEFT JOIN versions v_old ON b.old_version_id = v_old.id
                LEFT JOIN versions v_new ON b.new_version_id = v_new.id
                ORDER BY b.created_at DESC
            """).fetchall()
            return [dict(r) for r in rows]

    def update_batch(self, batch_id: int, **kwargs) -> None:
        if not kwargs:
            return
        kwargs["updated_at"] = "CURRENT_TIMESTAMP"
        set_clause = ", ".join(f"{k} = ?" for k in kwargs.keys())
        params = list(kwargs.values()) + [batch_id]
        with self._conn() as conn:
            conn.execute(f"""
                UPDATE review_batches SET {set_clause} WHERE id = ?
            """, params)

    def delete_batch(self, batch_id: int) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM review_batches WHERE id = ?", (batch_id,))

    # ---------- Batch Diff Assignments ----------
    def assign_diff_to_batch(self, batch_id: int, diff_id: int) -> None:
        with self._conn() as conn:
            conn.execute("""
                INSERT OR IGNORE INTO batch_diff_assignments (batch_id, diff_id)
                VALUES (?, ?)
            """, (batch_id, diff_id))

    def unassign_diff_from_batch(self, batch_id: int, diff_id: int) -> None:
        with self._conn() as conn:
            conn.execute("""
                DELETE FROM batch_diff_assignments
                WHERE batch_id = ? AND diff_id = ?
            """, (batch_id, diff_id))

    def get_batch_diffs(self, batch_id: int) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT d.*, r.impact_level, r.assignee, r.review_status, r.comment,
                       q.risk_score, q.risk_level
                FROM batch_diff_assignments ba
                JOIN diffs d ON ba.diff_id = d.id
                LEFT JOIN diff_reviews r ON d.id = r.diff_id
                LEFT JOIN diff_quality q ON d.id = q.diff_id
                WHERE ba.batch_id = ?
                ORDER BY d.file_path, d.id
            """, (batch_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_batch_diff_ids(self, batch_id: int) -> List[int]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT diff_id FROM batch_diff_assignments WHERE batch_id = ?
                ORDER BY diff_id
            """, (batch_id,)).fetchall()
            return [r["diff_id"] for r in rows]

    def get_diff_batches(self, diff_id: int) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT b.* FROM batch_diff_assignments ba
                JOIN review_batches b ON ba.batch_id = b.id
                WHERE ba.diff_id = ?
                ORDER BY b.created_at
            """, (diff_id,)).fetchall()
            return [dict(r) for r in rows]

    # ---------- Batch Statistics ----------
    def get_batch_stats(self, batch_id: int) -> Dict[str, Any]:
        with self._conn() as conn:
            diffs = self.get_batch_diffs(batch_id)
            stats = {
                "total": len(diffs),
                "pending": 0,
                "reviewing": 0,
                "approved": 0,
                "rejected": 0,
                "resolved": 0,
                "by_type": {},
                "by_assignee": {}
            }
            for d in diffs:
                status = d.get("review_status") or "pending"
                stats[status] = stats.get(status, 0) + 1
                dtype = d.get("diff_type") or "unknown"
                stats["by_type"][dtype] = stats["by_type"].get(dtype, 0) + 1
                assignee = d.get("assignee") or "未分配"
                stats["by_assignee"][assignee] = stats["by_assignee"].get(assignee, 0) + 1
            completed = stats["approved"] + stats["resolved"]
            stats["completion_rate"] = completed / stats["total"] if stats["total"] > 0 else 0.0
            return stats

    # ---------- Diff Quality ----------
    def upsert_quality(self, diff_id: int, **kwargs) -> None:
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT id FROM diff_quality WHERE diff_id = ?", (diff_id,)
            ).fetchone()
            kwargs["analyzed_at"] = "CURRENT_TIMESTAMP"
            if existing:
                set_clause = ", ".join(f"{k} = ?" for k in kwargs.keys())
                params = list(kwargs.values()) + [diff_id]
                conn.execute(f"""
                    UPDATE diff_quality SET {set_clause}, analyzed_at = CURRENT_TIMESTAMP
                    WHERE diff_id = ?
                """, params)
            else:
                columns = ["diff_id"] + list(kwargs.keys())
                placeholders = ", ".join(["?"] * len(columns))
                params = [diff_id] + list(kwargs.values())
                conn.execute(f"""
                    INSERT INTO diff_quality ({', '.join(columns)})
                    VALUES ({placeholders})
                """, params)

    def get_quality(self, diff_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("""
                SELECT q.*, d.*, r.impact_level, r.assignee, r.review_status, r.comment
                FROM diff_quality q
                JOIN diffs d ON q.diff_id = d.id
                LEFT JOIN diff_reviews r ON d.id = r.diff_id
                WHERE q.diff_id = ?
            """, (diff_id,)).fetchone()
            return dict(row) if row else None

    def list_quality(self, new_version_id: Optional[int] = None,
                     old_version_id: Optional[int] = None,
                     batch_id: Optional[int] = None,
                     directory: Optional[str] = None,
                     risk_level: Optional[str] = None,
                     no_assignee: bool = False) -> List[Dict]:
        query = """
            SELECT DISTINCT q.*, d.*, r.impact_level, r.assignee, r.review_status, r.comment
            FROM diff_quality q
            JOIN diffs d ON q.diff_id = d.id
            LEFT JOIN diff_reviews r ON d.id = r.diff_id
        """
        params: List[Any] = []
        conditions = []

        if batch_id is not None:
            query += " JOIN batch_diff_assignments ba ON d.id = ba.diff_id "
            conditions.append("ba.batch_id = ?")
            params.append(batch_id)

        if new_version_id is not None:
            conditions.append("d.new_version_id = ?")
            params.append(new_version_id)

        if old_version_id is not None:
            conditions.append("d.old_version_id = ?")
            params.append(old_version_id)
        elif old_version_id is None and new_version_id is not None:
            conditions.append("d.old_version_id IS NULL")

        if directory:
            conditions.append("d.file_path LIKE ?")
            params.append(f"{directory}%")

        if risk_level:
            conditions.append("q.risk_level = ?")
            params.append(risk_level)

        if no_assignee:
            conditions.append("(r.assignee IS NULL OR r.assignee = '')")

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY q.risk_score DESC, d.file_path, d.id"

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
