# BMC Agent

一個能操作 NVIDIA 交換器 BMC（Tool Calling），並能查詢 BMC 使用手冊（RAG）的 AI 維運助理。
模型使用本地執行的 Qwen 3.5（透過 Ollama），BMC 以照官方手冊格式模擬的伺服器代替。

## 功能

| 功能 | 例子 | 做法 |
| --- | --- | --- |
| 查詢即時狀態 | 「現在溫度幾度？」「漏水感測器都正常嗎？」 | Tool calling：呼叫 BMC 的 Redfish API |
| 查詢手冊 | 「溫度超過多少算危險？」「主系統要怎麼重開機？」 | RAG：搜尋手冊段落，回答並標出頁碼 |
| 結合兩者 | 「現在溫度危險嗎？」 | 同時查即時溫度和手冊門檻，比較後回答 |
| 執行操作 | 「幫我把主系統重開」 | 呼叫重開機 API，**執行前由程式強制人工確認** |

### 安全設計

- **人工確認寫在程式裡**：會改變設備狀態的工具（目前是重開機），執行前一定顯示確認畫面，輸入 `yes` 才會送出。不管模型有沒有遵守 prompt 規則都一定會攔下
- **確認畫面用固定文字**：對象、API、影響都由程式產生，不使用模型的描述，避免模型說錯時誤導使用者
- **引用檢查**：回答中的頁碼如果不是這次實際查到的手冊段落，會在回答後面附上警告
- **找不到就說找不到**：手冊沒有答案時，模型回答「手冊中找不到相關資訊」，不自己猜

## 架構

```mermaid
flowchart LR
    U[使用者] --> M[agent/main.py<br/>agent 迴圈]
    M <--> Q[Qwen 3.5 4B<br/>Ollama]
    M --> T[agent/tools.py]
    T -->|即時狀態、重開機| B[mock_bmc/server.py<br/>模擬 Redfish API]
    T -->|search_manual| R[rag/retrieve.py]
    R --> C[(Chroma<br/>向量資料庫)]
```

每個情境的完整執行順序（查即時狀態、查手冊、重開機確認）見 [docs/architecture.md](docs/architecture.md)。

RAG 的資料準備（只需要做一次）：

```
手冊 PDF → rag/ingest.py（清洗、切成 61 段）→ rag/build_index.py（BGE-M3 轉向量、存進 Chroma）
```

## 進度

- [x] 假 BMC 伺服器（模擬 Redfish API：溫度、漏水感測器、重開機）
- [x] Tool calling agent
- [x] RAG（查詢 BMC 手冊）
- [x] 整合 RAG 與 Tool、重開機人工確認
- [ ] 評估與改進
- [ ] 韌體更新工具

## 專案結構

```
bmc-agent/
├── agent/
│   ├── main.py              Agent 主程式（tool calling 循環、人工確認、引用檢查）
│   └── tools.py             工具函式、給模型看的工具說明、需要確認的工具清單
├── mock_bmc/
│   └── server.py            假 BMC 伺服器（FastAPI）
├── rag/
│   ├── ingest.py            讀 PDF、清洗、切段，附自動檢查
│   ├── build_index.py       段落轉向量，建立 Chroma 資料庫
│   ├── retrieve.py          輸入問題，找出最相關的 3 段手冊
│   ├── ask.py               單獨測試 RAG 問答
│   └── compare_context.py   實驗用：比較段落加不加上下文的檢索效果
├── docs/
│   └── experiments.md       實驗與測試紀錄
├── data/                    手冊與產生的資料（不上傳 GitHub）
└── test_ollama.py           測試能否呼叫 Ollama
```

## 環境需求

- Python 3.11
- [Ollama](https://ollama.com)，並下載模型：`ollama pull qwen3.5:4b`
- 約 5 GB 硬碟空間（embedding 模型 BGE-M3）

## 安裝

```bash
conda create -n bmc-agent python=3.11 -y
conda activate bmc-agent
python -m pip install -r requirements.txt
```

## 準備手冊資料（第一次執行前）

手冊 PDF 版權屬於 NVIDIA，未包含在此專案中。

1. 從 NVIDIA 官方文件下載 NVIDIA Switch BMC User Manual v88.0002.0931，存成 `data/manual.pdf`
2. 切段：

```bash
python rag/ingest.py
```

應該會切成 61 段，所有檢查顯示 ✅。

3. 建立向量資料庫（第一次會下載 BGE-M3，約 2.2 GB）：

```bash
python rag/build_index.py
```

最後 3 項檢查都顯示 ✅ 就完成了。

## 執行

開兩個終端機，都要先 `conda activate bmc-agent`。

終端機 1：啟動假 BMC 伺服器

```bash
python -m uvicorn mock_bmc.server:app --reload --port 8000
```

終端機 2：啟動 agent

```bash
python agent/main.py
```

可以試著問：

- 「現在 BMC 幾度？」「漏水感測器都正常嗎？」（即時狀態）
- 「溫度超過多少算危險？」「主系統要怎麼重開機？」（查手冊）
- 「現在溫度危險嗎？」（兩者結合）
- 「幫我把主系統重開」（會出現確認畫面，輸入 `yes` 才執行，其他輸入都會取消）

測試漏水異常的情況，用這行啟動伺服器，固定讓 3 號感測器異常：

```bash
MOCK_LEAK=leakage3 python -m uvicorn mock_bmc.server:app --reload --port 8000
```

只測試 RAG 問答（不經過 agent）：

```bash
python rag/ask.py
```

## 測試結果摘要

詳細紀錄見 [docs/experiments.md](docs/experiments.md)。

| 項目 | 結果 |
| --- | --- |
| 檢索（6 題） | Hit@1 50%、Hit@3 83%、MRR 0.64 |
| 手冊沒有答案的問題 | 2/2 正確回答「手冊中找不到」 |
| agent 工具選擇（9 題） | 8 題符合預期；1 題（「現在溫度危險嗎？」）答案正確，但有一次只查了即時溫度、沒查手冊 |
| 人工確認 | 實際擋下一次模型誤把「重開 BMC」當成重開主系統 |

已知問題：PDF 表格中的長字詞會被斷開（例如 `L eakDetection`），導致回答中的指令無法直接使用，列為下一階段第一優先處理。

## 參考資料

BMC 的 API 格式依照 NVIDIA Switch BMC User Manual v88.0002.0931。
手冊 PDF 版權屬於 NVIDIA，未包含在此專案中。