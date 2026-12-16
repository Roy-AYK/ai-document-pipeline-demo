"""OCR (PyMuPDF text / pytesseract) then Ollama text model → products JSON with bbox."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx
import pymupdf

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "llama3.2"
TIMEOUT = 120.0

EXTRACT_PROMPT = """Extract product rows from the catalogue OCR lines below.
Each OCR line may include a bounding box as [page=N bbox=x0,y0,x1,y1] in PDF points (origin top-left).

Return ONLY valid JSON with this shape:
{"products":[{"name":"string","sku":"string","watt":number|null,"price":number|null,"currency":"USD","bbox":{"page":1,"x0":0,"y0":0,"x1":0,"y1":0}}]}

Rules:
- Use Fake Co. catalogue lines when present
- sku like FK-XXX-NNN when available
- For each product, copy the matching OCR line bbox into "bbox" (page, x0, y0, x1, y1 as numbers)
- If no matching bbox exists, set "bbox" to null
- No markdown fences, no commentary

OCR lines:
"""


def _format_line(page_no: int, text: str, bbox: tuple[float, float, float, float] | None) -> str:
    text = " ".join(text.split())
    if not text:
        return ""
    if bbox is None:
        return f"[page={page_no} bbox=null] {text}"
    x0, y0, x1, y1 = bbox
    return f"[page={page_no} bbox={x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}] {text}"


def ocr_pdf_structured(pdf_bytes: bytes) -> tuple[list[dict[str, Any]], int]:
    """Return (ocr_lines, page_count). Each line has page, line_no, text, x0,y0,x1,y1."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    all_lines: list[dict[str, Any]] = []
    try:
        page_count = len(doc)
        for page_index, page in enumerate(doc):
            page_no = page_index + 1
            page_lines: list[dict[str, Any]] = []
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    text = "".join(s.get("text", "") for s in spans).strip()
                    text = " ".join(text.split())
                    if not text:
                        continue
                    bbox = tuple(float(v) for v in line.get("bbox", (0, 0, 0, 0)))
                    page_lines.append(
                        {
                            "page": page_no,
                            "text": text,
                            "x0": bbox[0],
                            "y0": bbox[1],
                            "x1": bbox[2],
                            "y1": bbox[3],
                        }
                    )

            if sum(len(x["text"]) for x in page_lines) < 20:
                try:
                    import pytesseract
                    from PIL import Image
                except ImportError as e:
                    raise RuntimeError(
                        "pytesseract/Pillow required for scanned pages"
                    ) from e
                matrix = pymupdf.Matrix(2, 2)
                pix = page.get_pixmap(matrix=matrix)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                tsv = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                scale = 2.0
                n = len(tsv.get("text", []))
                groups: dict[tuple[int, int], list[int]] = {}
                for i in range(n):
                    if int(tsv["conf"][i]) < 0:
                        continue
                    word = (tsv["text"][i] or "").strip()
                    if not word:
                        continue
                    key = (int(tsv["block_num"][i]), int(tsv["line_num"][i]))
                    groups.setdefault(key, []).append(i)
                page_lines = []
                for idxs in groups.values():
                    words = [tsv["text"][i].strip() for i in idxs]
                    text = " ".join(words)
                    xs0 = [tsv["left"][i] for i in idxs]
                    ys0 = [tsv["top"][i] for i in idxs]
                    xs1 = [tsv["left"][i] + tsv["width"][i] for i in idxs]
                    ys1 = [tsv["top"][i] + tsv["height"][i] for i in idxs]
                    page_lines.append(
                        {
                            "page": page_no,
                            "text": text,
                            "x0": min(xs0) / scale,
                            "y0": min(ys0) / scale,
                            "x1": max(xs1) / scale,
                            "y1": max(ys1) / scale,
                        }
                    )

            for i, line in enumerate(page_lines, start=1):
                line["line_no"] = i
                all_lines.append(line)
    finally:
        doc.close()
    return all_lines, page_count


def pages_prompt_text(ocr_lines: list[dict[str, Any]]) -> dict[int, str]:
    """Group OCR lines into per-page prompt strings."""
    by_page: dict[int, list[str]] = {}
    for line in ocr_lines:
        page = int(line["page"])
        bbox = (line.get("x0"), line.get("y0"), line.get("x1"), line.get("y1"))
        if None in bbox:
            formatted = _format_line(page, line["text"], None)
        else:
            formatted = _format_line(
                page,
                line["text"],
                (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
            )
        if formatted:
            by_page.setdefault(page, []).append(formatted)
    return {p: "\n".join(lines) for p, lines in by_page.items()}


def _normalize_bbox(raw: Any, default_page: int | None = None) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.replace("[", "").replace("]", "").split(",")]
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            return None
        if len(nums) == 5:
            return {
                "page": int(nums[0]),
                "x0": nums[1],
                "y0": nums[2],
                "x1": nums[3],
                "y1": nums[4],
            }
        if len(nums) == 4:
            return {
                "page": default_page or 1,
                "x0": nums[0],
                "y0": nums[1],
                "x1": nums[2],
                "y1": nums[3],
            }
        return None
    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        if len(raw) >= 5:
            return {
                "page": int(raw[0]),
                "x0": float(raw[1]),
                "y0": float(raw[2]),
                "x1": float(raw[3]),
                "y1": float(raw[4]),
            }
        return {
            "page": default_page or 1,
            "x0": float(raw[0]),
            "y0": float(raw[1]),
            "x1": float(raw[2]),
            "y1": float(raw[3]),
        }
    if isinstance(raw, dict):
        try:
            return {
                "page": int(raw.get("page") or default_page or 1),
                "x0": float(raw["x0"]),
                "y0": float(raw["y0"]),
                "x1": float(raw["x1"]),
                "y1": float(raw["y1"]),
            }
        except (KeyError, TypeError, ValueError):
            return None
    return None


def _parse_products_json(raw: str, default_page: int | None = None) -> list[dict[str, Any]]:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    data = json.loads(raw)
    products = data.get("products", data if isinstance(data, list) else [])
    out = []
    for p in products:
        if not isinstance(p, dict):
            continue
        bbox = _normalize_bbox(p.get("bbox") or p.get("bounding_box") or p.get("box"), default_page)
        out.append(
            {
                "name": p.get("name") or "",
                "sku": p.get("sku"),
                "watt": p.get("watt"),
                "price": p.get("price"),
                "currency": p.get("currency") or "USD",
                "bbox": bbox,
            }
        )
    return out


def call_ollama(page_text: str, page_no: int) -> list[dict[str, Any]]:
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "user",
                "content": EXTRACT_PROMPT + page_text[:8000],
            }
        ],
    }
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            r = client.post(OLLAMA_URL, json=payload)
    except httpx.ConnectError as e:
        raise RuntimeError(
            "Ollama not reachable at 127.0.0.1:11434. Start Ollama and run: ollama pull llama3.2"
        ) from e
    if r.status_code >= 400:
        raise RuntimeError(f"Ollama error {r.status_code}: {r.text[:300]}")
    body = r.json()
    content = body.get("message", {}).get("content") or body.get("response") or ""
    return _parse_products_json(content, default_page=page_no)


def extract_pdf_ocr_llm(pdf_bytes: bytes) -> dict[str, Any]:
    ocr_lines, page_count = ocr_pdf_structured(pdf_bytes)
    if not ocr_lines:
        raise RuntimeError("OCR produced empty text for all pages")
    by_page = pages_prompt_text(ocr_lines)
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    page_logs = []
    for page_no in sorted(by_page.keys()):
        text = by_page[page_no]
        if not text.strip():
            page_logs.append({"page": page_no, "products": 0, "note": "empty ocr"})
            continue
        products = call_ollama(text, page_no)
        page_logs.append({"page": page_no, "products": len(products)})
        for p in products:
            key = (p.get("sku") or "") + "|" + (p.get("name") or "")
            if key in seen:
                continue
            seen.add(key)
            if p.get("bbox") is None:
                p["bbox"] = None
            elif p["bbox"].get("page") is None:
                p["bbox"]["page"] = page_no
            merged.append(p)
    return {
        "products": merged,
        "ocr_lines": ocr_lines,
        "page_count": page_count,
        "mode": "ocr_llm",
        "model": OLLAMA_MODEL,
        "pages": page_logs,
    }
