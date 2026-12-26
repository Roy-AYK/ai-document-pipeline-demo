# ai-document-pipeline-demo

> **已合併：** 呢個 repo 已併入 [Roy-AYK/document-ai-platform](https://github.com/Roy-AYK/document-ai-platform)。請用新 repo 做 HITL pipeline、RAG 同 Docker Compose。

OCR → Ollama (`llama3.2`) extract → **human review** → confirm → **PostgreSQL**  
（`documents`、`ocr_lines` 含座標、`extractions` 含座標）

GitHub：https://github.com/Roy-AYK/ai-document-pipeline-demo  
架構圖：見 [`ARCHITECTURE.md`](./ARCHITECTURE.md)

## Setup

1. Start Postgres:
```bash
docker compose up -d
```

2. Install [Ollama](https://ollama.com), then:
```bash
ollama pull llama3.2
```

3. Run the app:
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r ../requirements.txt
python ../scripts/generate_sample_data.py
uvicorn main:app --reload --port 8000
```

Copy `.env.example` → `.env` if needed.  
Optional: `DATABASE_URL=postgresql://demo:demo@127.0.0.1:5432/docpipe`

Open http://localhost:8000/

- Schema builder: http://localhost:8000/tools/schema-builder/  
- Clean export: http://localhost:8000/tools/clean-export/

## Tests

```bash
cd backend
# activate venv, pip install -r ../requirements.txt
cd ..
pytest -q
```

目標：≥15 個自動化測試（classify + API，mock DB／OCR，唔使起 Ollama）。

## 面試口述（5–10 分鐘）

對齊 **Oursky** HITL review 與 **Deep Bridge** Handle Files（extract → staging → confirm／save）：

1. PDF upload 後 OCR 行連 bbox 寫入 Postgres（可 click-to-source）。  
2. LLM 只產生 **草稿** products；人工改完先 `POST /api/confirm` 落 `extractions`。  
3. 三表：`documents` 1—N `ocr_lines`／`extractions`；index 在 `document_id`。  
4. Clean-export 把 dirty Excel 分桶（ok／null／error）— 同 ground-truth 清潔紀律。  
5. 有 API 測試覆蓋 health、list、confirm 驗證、extract 檔案類型、clean-export。

**唔主動強調仲讀書**；被問先講。
