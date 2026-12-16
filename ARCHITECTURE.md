# Architecture — ai-document-pipeline-demo

面試用：15 分鐘內講完資料流 + ERD。

## 資料流（HITL）

```mermaid
flowchart TD
  Upload[PDF_upload] --> OCR[OCR_lines_with_bbox]
  OCR --> LLM[Ollama_or_extract]
  LLM --> Review[Human_review_UI]
  Review -->|confirm| Save[extractions_PostgreSQL]
  Review -->|edit_reject| Review
  OCR --> PG[(PostgreSQL)]
  Save --> PG
```

1. **Upload** `POST /api/extract`：存 PDF → OCR 行（含座標）→ LLM 抽產品草稿  
2. **Review**：前端對照 bbox／欄位（人工覆核，類似 FormX HITL）  
3. **Confirm** `POST /api/confirm`：把確認後的 products 寫入 `extractions`  
4. **Clean-export**：對假 Excel ground-truth 做分桶（ok／null／error）— 對齊 eval 紀律  

**Staging vs save：** extract 階段只寫 `documents` + `ocr_lines`（＋回傳未落庫的 products 草稿）；**confirm 才持久化 extractions**。未 confirm 的草稿不算正式產品資料。

## ERD

```mermaid
erDiagram
  documents ||--o{ ocr_lines : has
  documents ||--o{ extractions : has
  documents {
    int id PK
    text filename
    text stored_path
    text content_type
    int page_count
    timestamptz created_at
  }
  ocr_lines {
    int id PK
    int document_id FK
    int page
    int line_no
    text text
    float x0
    float y0
    float x1
    float y1
  }
  extractions {
    int id PK
    int document_id FK
    text name
    text sku
    float watt
    float price
    text currency
    text source
    int page
    float x0
    float y0
    float x1
    float y1
    timestamptz created_at
  }
```

## 元件

| 層 | 技術 |
|----|------|
| UI | `frontend/` 靜態 HTML/CSS + FastAPI 靜態掛載 |
| API | FastAPI（`backend/main.py`） |
| DB | PostgreSQL 16（`docker compose`） |
| LLM | 本機 Ollama `llama3.2`（可不可用時 API 回 503） |

## 面試口述（約 5–10 分鐘）

> I built a document HITL pipeline: PDF in, OCR lines with coordinates into Postgres, LLM draft products, human review, then confirm writes extractions. Staging extract is separate from save—same idea as production review workflows at Oursky/Deep Bridge. I can draw the three tables and explain indexes on `document_id`, and I have automated API tests around health, list, confirm validation, and clean-export bucketing.
