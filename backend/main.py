"""AI document pipeline: OCR → Ollama extract → review → confirm → PostgreSQL."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from pydantic import BaseModel, Field

import db

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample"
UPLOADS = ROOT / "data" / "uploads"
FRONTEND = ROOT / "frontend"
TOOLS = ROOT / "tools"
OLLAMA_BASE = "http://127.0.0.1:11434"
OLLAMA_MODEL = "llama3.2"

app = FastAPI(title="ai-document-pipeline-demo")


@app.on_event("startup")
def on_startup() -> None:
    UPLOADS.mkdir(parents=True, exist_ok=True)
    try:
        db.init_db()
    except Exception as e:
        # Allow process to start; API calls will surface DB errors clearly
        print(f"WARNING: PostgreSQL init failed: {e}")


class BBoxIn(BaseModel):
    page: int = 1
    x0: float
    y0: float
    x1: float
    y1: float


class ProductIn(BaseModel):
    name: str
    sku: str | None = None
    watt: float | None = None
    price: float | None = None
    currency: str = "USD"
    bbox: BBoxIn | None = None


class ConfirmBody(BaseModel):
    document_id: int
    products: list[ProductIn] = Field(default_factory=list)
    source: str = "ocr_llm"


def _safe_filename(name: str) -> str:
    base = Path(name or "upload.pdf").name
    return re.sub(r"[^\w.\-]+", "_", base)[:180] or "upload.pdf"


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        db.init_db()
        return {"status": "ok", "db": "ok"}
    except Exception as e:
        return {"status": "degraded", "db": str(e)}


@app.get("/api/ollama/status")
def ollama_status() -> dict[str, Any]:
    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{OLLAMA_BASE}/api/tags")
        if r.status_code >= 400:
            return {"ok": False, "reachable": True, "model": OLLAMA_MODEL, "has_model": False}
        names = [m.get("name", "") for m in r.json().get("models", [])]
        has = any(n == OLLAMA_MODEL or n.startswith(OLLAMA_MODEL + ":") for n in names)
        return {
            "ok": has,
            "reachable": True,
            "model": OLLAMA_MODEL,
            "has_model": has,
            "models": names,
        }
    except Exception:
        return {
            "ok": False,
            "reachable": False,
            "model": OLLAMA_MODEL,
            "has_model": False,
            "detail": "Ollama not reachable at 127.0.0.1:11434",
        }


@app.post("/api/extract")
async def extract(file: UploadFile = File(...)) -> dict[str, Any]:
    """Save document, OCR lines (with coords) to Postgres, then Ollama → products."""
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty file")
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Upload a PDF file")

    try:
        from extract_ocr_llm import extract_pdf_ocr_llm

        result = extract_pdf_ocr_llm(raw)
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    except Exception as e:
        raise HTTPException(500, f"OCR/LLM extract failed: {e}") from e

    page_count = int(result.get("page_count") or 0)
    ocr_lines = result.get("ocr_lines") or []

    try:
        # Temporary path until we have document_id
        tmp_name = _safe_filename(filename)
        # Insert document with placeholder path, then rename
        doc_id = db.create_document(
            filename=filename,
            stored_path="pending",
            content_type=file.content_type or "application/pdf",
            page_count=page_count,
        )
        stored = UPLOADS / f"{doc_id}_{tmp_name}"
        stored.write_bytes(raw)
        db.update_document_path(
            doc_id, str(stored.relative_to(ROOT)).replace("\\", "/")
        )
        ocr_saved = db.insert_ocr_lines(doc_id, ocr_lines)
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL save failed: {e}") from e

    return {
        "document_id": doc_id,
        "products": result.get("products") or [],
        "ocr_line_count": ocr_saved,
        "page_count": page_count,
        "mode": result.get("mode"),
        "model": result.get("model"),
        "pages": result.get("pages") or [],
    }


@app.get("/api/documents")
def list_documents() -> dict[str, Any]:
    try:
        return {"documents": db.list_documents()}
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL error: {e}") from e


@app.get("/api/documents/{document_id}")
def get_document(document_id: int) -> dict[str, Any]:
    try:
        doc = db.get_document(document_id)
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL error: {e}") from e
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/api/products")
def list_products() -> dict[str, Any]:
    """Alias: list confirmed extractions (with coordinate columns)."""
    try:
        rows = db.list_extractions()
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL error: {e}") from e
    products = []
    for r in rows:
        item = dict(r)
        if item.get("page") is not None:
            item["bbox"] = {
                "page": item.get("page"),
                "x0": item.get("x0"),
                "y0": item.get("y0"),
                "x1": item.get("x1"),
                "y1": item.get("y1"),
            }
        products.append(item)
    return {"products": products}


@app.post("/api/confirm")
def confirm(body: ConfirmBody) -> dict[str, Any]:
    if not body.products:
        raise HTTPException(400, "No products to save")
    try:
        if not db.document_exists(body.document_id):
            raise HTTPException(404, f"document_id {body.document_id} not found")
        payload = []
        for p in body.products:
            item = p.model_dump()
            payload.append(item)
        saved = db.insert_extractions(body.document_id, payload, body.source)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL save failed: {e}") from e
    return {"saved": saved, "document_id": body.document_id}


@app.delete("/api/products")
def clear_products() -> dict[str, str]:
    try:
        db.clear_all()
    except Exception as e:
        raise HTTPException(503, f"PostgreSQL error: {e}") from e
    return {"status": "cleared"}


def classify_row(r: dict[str, Any]) -> str:
    if str(r.get("status") or "").lower() == "error":
        return "error"
    date = str(r.get("date") or "").strip()
    amount = str(r.get("total_amount") or "").strip()
    if not date:
        return "null_date"
    if not amount:
        return "null_amount"
    if date == "not-a-date" or date.startswith("2099"):
        return "error"
    try:
        float(amount)
    except ValueError:
        return "error"
    return "ok"


@app.get("/api/clean-export/preview")
def clean_preview() -> dict[str, Any]:
    raw_xlsx = SAMPLE / "fake_extraction_raw.xlsx"
    records: list[dict[str, Any]] = []
    if raw_xlsx.exists():
        wb = load_workbook(raw_xlsx, read_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        wb.close()
        headers = [str(h) for h in rows[0]]
        for row in rows[1:]:
            records.append({headers[i]: row[i] for i in range(len(headers))})
    else:
        js = SAMPLE / "fake_extraction_raw.json"
        records = json.loads(js.read_text(encoding="utf-8")).get("records", [])

    buckets: dict[str, list] = {
        "ok": [],
        "null_date": [],
        "null_amount": [],
        "error": [],
    }
    for r in records:
        b = classify_row(r)
        item = dict(r)
        item["bucket"] = b
        buckets.setdefault(b, []).append(item)
    return {"buckets": buckets, "total": len(records)}


@app.post("/api/clean-export/run")
def clean_run() -> dict[str, Any]:
    from openpyxl import Workbook

    preview = clean_preview()
    out_dir = ROOT / "data" / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, rows in preview["buckets"].items():
        csv_path = out_dir / f"{name}.csv"
        if rows:
            headers = list(rows[0].keys())
            lines = [",".join(headers)]
            for r in rows:
                lines.append(",".join(str(r.get(h, "")).replace(",", ";") for h in headers))
            csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            written.append(str(csv_path.name))

    wb = Workbook()
    first = True
    for name, rows in preview["buckets"].items():
        ws = wb.active if first else wb.create_sheet(name)
        if first:
            ws.title = name
            first = False
        if rows:
            headers = list(rows[0].keys())
            ws.append(headers)
            for r in rows:
                ws.append([r.get(h) for h in headers])
    xlsx_path = out_dir / "cleaned.xlsx"
    wb.save(xlsx_path)
    written.append(xlsx_path.name)
    return {"written": written, "dir": str(out_dir)}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
app.mount(
    "/tools/schema-builder",
    StaticFiles(directory=TOOLS / "schema-builder", html=True),
    name="schema_builder",
)
app.mount(
    "/tools/clean-export",
    StaticFiles(directory=TOOLS / "clean-export", html=True),
    name="clean_export",
)
app.mount("/sample", StaticFiles(directory=SAMPLE), name="sample")
