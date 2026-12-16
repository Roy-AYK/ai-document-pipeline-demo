"""Generate synthetic PDFs and Excel/JSON fixtures into sample/."""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample"
SAMPLE.mkdir(parents=True, exist_ok=True)

# Catalogue rows used only to build sample PDFs (not a mock extract source).
CATALOGUE = [
    {"name": "LED Driver 30W", "sku": "FK-LD-030", "price": 12.5},
    {"name": "LED Driver 50W", "sku": "FK-LD-050", "price": 18.0},
    {"name": "LED Driver 75W", "sku": "FK-LD-075", "price": 24.0},
    {"name": "LED Driver 100W", "sku": "FK-LD-100", "price": 29.9},
    {"name": "LED Driver 150W", "sku": "FK-LD-150", "price": 38.5},
    {"name": "Panel Light 40W", "sku": "FK-PL-040", "price": 22.0},
    {"name": "Panel Light 60W", "sku": "FK-PL-060", "price": 31.5},
    {"name": "Panel Light 72W", "sku": "FK-PL-072", "price": 36.0},
    {"name": "Flood Light 100W", "sku": "FK-FL-100", "price": 34.0},
    {"name": "Flood Light 150W", "sku": "FK-FL-150", "price": 45.0},
    {"name": "Flood Light 200W", "sku": "FK-FL-200", "price": 58.0},
    {"name": "Street Light 80W", "sku": "FK-SL-080", "price": 55.0},
    {"name": "Street Light 120W", "sku": "FK-SL-120", "price": 72.0},
    {"name": "Downlight 12W", "sku": "FK-DL-012", "price": 6.8},
    {"name": "Downlight 18W", "sku": "FK-DL-018", "price": 8.2},
    {"name": "Downlight 24W", "sku": "FK-DL-024", "price": 9.9},
    {"name": "Sensor Module A", "sku": "FK-SN-A01", "price": 4.5},
    {"name": "Sensor Module B", "sku": "FK-SN-B02", "price": 5.1},
    {"name": "Sensor Module C", "sku": "FK-SN-C03", "price": 6.0},
    {"name": "Controller Hub", "sku": "FK-CH-001", "price": 39.0},
    {"name": "Controller Hub Pro", "sku": "FK-CH-002", "price": 52.0},
    {"name": "Dimmer Switch", "sku": "FK-DM-010", "price": 7.5},
]

RAW_ROWS = [
    {"request_id": "req-001", "date": "2025-03-15", "total_amount": "1200.00", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-002", "date": "", "total_amount": "880.50", "vendor": "Dummy Supplies", "status": "completed"},
    {"request_id": "req-003", "date": "2025-04-01", "total_amount": "", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-004", "date": "not-a-date", "total_amount": "100.00", "vendor": "Acme Demo", "status": "completed"},
    {"request_id": "req-005", "date": "2025-05-20", "total_amount": "abc", "vendor": "Dummy Supplies", "status": "completed"},
    {"request_id": "req-006", "date": "2025-06-01", "total_amount": "50.00", "vendor": "Fake Co. Ltd", "status": "error"},
    {"request_id": "req-007", "date": "2099-01-01", "total_amount": "10.00", "vendor": "Future Vendor", "status": "completed"},
    {"request_id": "req-008", "date": "2025-07-12", "total_amount": "250.00", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-009", "date": "", "total_amount": "", "vendor": "Dummy Supplies", "status": "completed"},
    {"request_id": "req-010", "date": "2025-08-01", "total_amount": "999.99", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-011", "date": "2025-08-15", "total_amount": "15.00", "vendor": "Acme Demo", "status": "error"},
    {"request_id": "req-012", "date": "15/08/2025", "total_amount": "40.00", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-013", "date": "2025-09-01", "total_amount": "N/A", "vendor": "Dummy Supplies", "status": "completed"},
    {"request_id": "req-014", "date": "2025-09-20", "total_amount": "320.10", "vendor": "Fake Co. Ltd", "status": "completed"},
    {"request_id": "req-015", "date": "", "total_amount": "75.00", "vendor": "Acme Demo", "status": "completed"},
    {"request_id": "req-016", "date": "2025-10-05", "total_amount": "110.00", "vendor": "Fake Co. Ltd", "status": "completed"},
]


def _classify(r: dict) -> str:
    if r.get("status") == "error":
        return "error"
    date = (r.get("date") or "").strip()
    amount = (r.get("total_amount") or "").strip()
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


def write_raw_xlsx() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "raw"
    ws.append(["request_id", "date", "total_amount", "vendor", "status"])
    for r in RAW_ROWS:
        ws.append([r["request_id"], r["date"], r["total_amount"], r["vendor"], r["status"]])
    wb.save(SAMPLE / "fake_extraction_raw.xlsx")


def write_clean_xlsx() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "clean"
    ws.append(["request_id", "date", "total_amount", "vendor", "status", "bucket"])
    for r in RAW_ROWS:
        ws.append([r["request_id"], r["date"], r["total_amount"], r["vendor"], r["status"], _classify(r)])
    wb.save(SAMPLE / "fake_extraction_clean.xlsx")


def write_json() -> None:
    (SAMPLE / "fake_extraction_raw.json").write_text(
        json.dumps({"records": RAW_ROWS}, indent=2), encoding="utf-8"
    )


def _write_pdf(path: Path, lines: list[str], title: str) -> None:
    text_lines = [f"BT /F1 12 Tf 50 750 Td ({title}) Tj"]
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_lines.append(f"0 -18 Td ({safe}) Tj")
    text_lines.append("ET")
    content = "\n".join(text_lines).encode("latin-1", errors="replace")
    stream = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content)
    objects = [
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n",
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n",
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n",
        b"4 0 obj" + stream + b"endobj\n",
        b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(b"xref\n0 %d\n" % (len(objects) + 1))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(b"%010d 00000 n \n" % off)
    out.extend(
        b"trailer<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref_pos)
    )
    path.write_bytes(bytes(out))


def write_pdfs() -> None:
    lines1 = [f"SKU {p['sku']} {p['name']} USD {p['price']}" for p in CATALOGUE[:8]]
    lines2 = [f"SKU {p['sku']} {p['name']} USD {p['price']}" for p in CATALOGUE[8:16]]
    _write_pdf(SAMPLE / "fake_catalogue.pdf", lines1, "Fake Co. Ltd - Product Catalogue")
    _write_pdf(SAMPLE / "fake_catalogue_p2.pdf", lines2, "Fake Co. Ltd - Catalogue Page 2")


def remove_dead_mock_files() -> None:
    for name in ("fake_products.xlsx", "fake_products.json"):
        path = SAMPLE / name
        if path.exists():
            path.unlink()


def main() -> None:
    write_raw_xlsx()
    write_clean_xlsx()
    write_json()
    write_pdfs()
    remove_dead_mock_files()
    print("Wrote sample files to", SAMPLE)


if __name__ == "__main__":
    main()
