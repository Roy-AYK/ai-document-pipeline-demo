"""PostgreSQL access: documents, ocr_lines, extractions."""
from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://demo:demo@127.0.0.1:5432/docpipe",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id SERIAL PRIMARY KEY,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    content_type TEXT,
    page_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ocr_lines (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    line_no INTEGER NOT NULL,
    text TEXT NOT NULL,
    x0 DOUBLE PRECISION,
    y0 DOUBLE PRECISION,
    x1 DOUBLE PRECISION,
    y1 DOUBLE PRECISION
);

CREATE INDEX IF NOT EXISTS idx_ocr_lines_document ON ocr_lines(document_id);

CREATE TABLE IF NOT EXISTS extractions (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    sku TEXT,
    watt DOUBLE PRECISION,
    price DOUBLE PRECISION,
    currency TEXT,
    source TEXT,
    page INTEGER,
    x0 DOUBLE PRECISION,
    y0 DOUBLE PRECISION,
    x1 DOUBLE PRECISION,
    y1 DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_extractions_document ON extractions(document_id);
"""


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute(SCHEMA_SQL)


def create_document(
    filename: str,
    stored_path: str,
    content_type: str | None,
    page_count: int,
) -> int:
    with connect() as conn:
        row = conn.execute(
            """
            INSERT INTO documents (filename, stored_path, content_type, page_count)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (filename, stored_path, content_type, page_count),
        ).fetchone()
        return int(row["id"])


def update_document_path(document_id: int, stored_path: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE documents SET stored_path = %s WHERE id = %s",
            (stored_path, document_id),
        )


def insert_ocr_lines(document_id: int, lines: list[dict[str, Any]]) -> int:
    if not lines:
        return 0
    with connect() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO ocr_lines
                    (document_id, page, line_no, text, x0, y0, x1, y1)
                VALUES
                    (%(document_id)s, %(page)s, %(line_no)s, %(text)s,
                     %(x0)s, %(y0)s, %(x1)s, %(y1)s)
                """,
                [
                    {
                        "document_id": document_id,
                        "page": int(line["page"]),
                        "line_no": int(line["line_no"]),
                        "text": line["text"],
                        "x0": line.get("x0"),
                        "y0": line.get("y0"),
                        "x1": line.get("x1"),
                        "y1": line.get("y1"),
                    }
                    for line in lines
                ],
            )
            return len(lines)


def insert_extractions(
    document_id: int,
    products: list[dict[str, Any]],
    source: str,
) -> int:
    if not products:
        return 0
    rows = []
    for p in products:
        bbox = p.get("bbox") or {}
        rows.append(
            {
                "document_id": document_id,
                "name": p["name"],
                "sku": p.get("sku"),
                "watt": p.get("watt"),
                "price": p.get("price"),
                "currency": p.get("currency") or "USD",
                "source": source,
                "page": bbox.get("page") if isinstance(bbox, dict) else None,
                "x0": bbox.get("x0") if isinstance(bbox, dict) else None,
                "y0": bbox.get("y0") if isinstance(bbox, dict) else None,
                "x1": bbox.get("x1") if isinstance(bbox, dict) else None,
                "y1": bbox.get("y1") if isinstance(bbox, dict) else None,
            }
        )
    with connect() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO extractions
                    (document_id, name, sku, watt, price, currency, source,
                     page, x0, y0, x1, y1)
                VALUES
                    (%(document_id)s, %(name)s, %(sku)s, %(watt)s, %(price)s,
                     %(currency)s, %(source)s, %(page)s, %(x0)s, %(y0)s, %(x1)s, %(y1)s)
                """,
                rows,
            )
            return len(rows)


def list_documents() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT d.*,
                   (SELECT COUNT(*) FROM ocr_lines o WHERE o.document_id = d.id) AS ocr_count,
                   (SELECT COUNT(*) FROM extractions e WHERE e.document_id = d.id) AS extraction_count
            FROM documents d
            ORDER BY d.id DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def get_document(document_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        doc = conn.execute(
            "SELECT * FROM documents WHERE id = %s", (document_id,)
        ).fetchone()
        if not doc:
            return None
        ocr = conn.execute(
            """
            SELECT id, page, line_no, text, x0, y0, x1, y1
            FROM ocr_lines WHERE document_id = %s
            ORDER BY page, line_no
            """,
            (document_id,),
        ).fetchall()
        extractions = conn.execute(
            """
            SELECT id, name, sku, watt, price, currency, source,
                   page, x0, y0, x1, y1, created_at
            FROM extractions WHERE document_id = %s
            ORDER BY id
            """,
            (document_id,),
        ).fetchall()
        out = dict(doc)
        out["ocr_lines"] = [dict(r) for r in ocr]
        out["extractions"] = [dict(r) for r in extractions]
        return out


def document_exists(document_id: int) -> bool:
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM documents WHERE id = %s", (document_id,)
        ).fetchone()
        return row is not None


def list_extractions() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, document_id, name, sku, watt, price, currency, source,
                   page, x0, y0, x1, y1, created_at
            FROM extractions
            ORDER BY id
            """
        ).fetchall()
        return [dict(r) for r in rows]


def clear_all() -> None:
    with connect() as conn:
        conn.execute("DELETE FROM extractions")
        conn.execute("DELETE FROM ocr_lines")
        conn.execute("DELETE FROM documents")
