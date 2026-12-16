"""API tests with mocked DB / OCR (no live Postgres or Ollama required)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import main  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    with patch.object(main.db, "init_db", return_value=None):
        return TestClient(main.app)


def test_health_ok(client: TestClient) -> None:
    with patch.object(main.db, "init_db", return_value=None):
        r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["db"] == "ok"


def test_health_degraded(client: TestClient) -> None:
    with patch.object(main.db, "init_db", side_effect=RuntimeError("down")):
        r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"


def test_list_documents(client: TestClient) -> None:
    with patch.object(main.db, "list_documents", return_value=[{"id": 1, "filename": "a.pdf"}]):
        r = client.get("/api/documents")
    assert r.status_code == 200
    assert r.json()["documents"][0]["id"] == 1


def test_list_documents_db_error(client: TestClient) -> None:
    with patch.object(main.db, "list_documents", side_effect=RuntimeError("db")):
        r = client.get("/api/documents")
    assert r.status_code == 503


def test_get_document_404(client: TestClient) -> None:
    with patch.object(main.db, "get_document", return_value=None):
        r = client.get("/api/documents/99")
    assert r.status_code == 404


def test_get_document_ok(client: TestClient) -> None:
    doc = {"id": 2, "filename": "x.pdf", "ocr_lines": [], "extractions": []}
    with patch.object(main.db, "get_document", return_value=doc):
        r = client.get("/api/documents/2")
    assert r.status_code == 200
    assert r.json()["id"] == 2


def test_confirm_no_products(client: TestClient) -> None:
    r = client.post("/api/confirm", json={"document_id": 1, "products": []})
    assert r.status_code == 400


def test_confirm_missing_document(client: TestClient) -> None:
    with patch.object(main.db, "document_exists", return_value=False):
        r = client.post(
            "/api/confirm",
            json={
                "document_id": 1,
                "products": [{"name": "Widget", "sku": "W1"}],
            },
        )
    assert r.status_code == 404


def test_confirm_ok(client: TestClient) -> None:
    with (
        patch.object(main.db, "document_exists", return_value=True),
        patch.object(main.db, "insert_extractions", return_value=1) as ins,
    ):
        r = client.post(
            "/api/confirm",
            json={
                "document_id": 5,
                "products": [
                    {
                        "name": "Lamp",
                        "sku": "L1",
                        "watt": 10,
                        "price": 9.9,
                        "currency": "USD",
                        "bbox": {"page": 1, "x0": 0, "y0": 0, "x1": 1, "y1": 1},
                    }
                ],
            },
        )
    assert r.status_code == 200
    assert r.json()["saved"] == 1
    assert r.json()["document_id"] == 5
    ins.assert_called_once()


def test_extract_rejects_non_pdf(client: TestClient) -> None:
    r = client.post(
        "/api/extract",
        files={"file": ("note.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 400


def test_extract_empty_file(client: TestClient) -> None:
    r = client.post(
        "/api/extract",
        files={"file": ("a.pdf", b"", "application/pdf")},
    )
    assert r.status_code == 400


def test_extract_success_mocked(client: TestClient, tmp_path: Path) -> None:
    fake = {
        "page_count": 1,
        "ocr_lines": [
            {"page": 1, "line_no": 1, "text": "SKU-1", "x0": 0, "y0": 0, "x1": 1, "y1": 1}
        ],
        "products": [{"name": "Item", "sku": "SKU-1"}],
        "mode": "mock",
        "model": "test",
        "pages": [],
    }
    mock_mod = MagicMock()
    mock_mod.extract_pdf_ocr_llm.return_value = fake
    with (
        patch.dict(sys.modules, {"extract_ocr_llm": mock_mod}),
        patch.object(main.db, "create_document", return_value=7),
        patch.object(main.db, "update_document_path"),
        patch.object(main.db, "insert_ocr_lines", return_value=1),
        patch.object(main, "UPLOADS", tmp_path),
        patch.object(main, "ROOT", tmp_path),
    ):
        r = client.post(
            "/api/extract",
            files={"file": ("cat.pdf", b"%PDF-1.4 mock", "application/pdf")},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"] == 7
    assert body["ocr_line_count"] == 1
    assert body["products"][0]["sku"] == "SKU-1"


def test_list_products_builds_bbox(client: TestClient) -> None:
    rows = [
        {
            "id": 1,
            "document_id": 1,
            "name": "A",
            "sku": "S",
            "watt": 1.0,
            "price": 2.0,
            "currency": "USD",
            "source": "ocr_llm",
            "page": 1,
            "x0": 0.1,
            "y0": 0.2,
            "x1": 0.3,
            "y1": 0.4,
            "created_at": None,
        }
    ]
    with patch.object(main.db, "list_extractions", return_value=rows):
        r = client.get("/api/products")
    assert r.status_code == 200
    assert r.json()["products"][0]["bbox"]["page"] == 1


def test_clear_products(client: TestClient) -> None:
    with patch.object(main.db, "clear_all"):
        r = client.delete("/api/products")
    assert r.status_code == 200
    assert r.json()["status"] == "cleared"


def test_clean_export_preview(client: TestClient) -> None:
    r = client.get("/api/clean-export/preview")
    assert r.status_code == 200
    assert "buckets" in r.json()
    assert "total" in r.json()


def test_index_serves_frontend(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("content-type", "")
