# BMC Agent

一個能操作 NVIDIA 交換器 BMC（Tool Calling），並能查詢 BMC 使用手冊（RAG）的 AI 維運助理。
模型可切換本機的 Qwen 3.5 4B（透過 Ollama）或遠端的 Qwen 35B-A3B，BMC 以照官方手冊格式模擬的伺服器代替。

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

agent 由五個組成部分構成：

![整體架構](docs/images/arch-0-overview.svg)

| 組成部分 | 負責什麼 |
| --- | --- |
| ① Agent 核心（`agent/main.py`） | agent 迴圈、12 條規則、人工確認與引用檢查 |
| ② 模型（`agent/llm.py`） | 統一介面，可切換本機 Qwen 3.5 4B 或遠端 Qwen 35B-A3B |
| ③ 工具（`agent/tools.py`） | 給模型看的工具說明書，以及查溫度、查漏水、重開機、查手冊 4 個工具 |
| ④ RAG（`rag/`） | 離線把手冊清洗、切段、轉向量存進 Chroma；線上找出最相關的 3 段 |
| ⑤ 評估（`eval/`） | 32 題評估集，自動計算檢索與 agent 的指標 |

更多圖（執行流程、三個情境的執行順序、各組成部分的放大圖）見 [docs/architecture.md](docs/architecture.md)。

## 進度

- [x] 模擬伺服器（BMC）：照手冊格式模擬 Redfish API（溫度、漏水感測器、重開機），沒有真的設備也能開發測試
- [x] Tool calling agent
- [x] RAG（查詢 BMC 手冊）
- [x] 整合 RAG 與 Tool、重開機人工確認
- [x] 評估與改進（32 題評估集、檢索改進、本機 4B vs 遠端 35B）
- [ ] 韌體更新工具

## 專案結構

```
bmc-agent/
├── agent/
│   ├── main.py              Agent 主程式（tool calling 循環、人工確認、引用檢查）
│   ├── llm.py               呼叫模型：可切換本機 Ollama 或遠端 OpenAI 格式 API
│   └── tools.py             工具函式、給模型看的工具說明、需要確認的工具清單
├── mock_bmc/
│   └── server.py            模擬伺服器（BMC），用 FastAPI 模擬 Redfish API
├── rag/
│   ├── ingest.py            讀 PDF、清洗、切段，附自動檢查
│   ├── build_index.py       段落轉向量，建立 Chroma 資料庫
│   ├── retrieve.py          輸入問題，找出最相關的 3 段手冊
│   ├── ask.py               單獨測試 RAG 問答
│   └── compare_context.py   實驗用：比較段落加不加上下文的檢索效果
├── eval/
│   ├── eval_set.json        評估集（32 題：問題、該用的工具、正確頁碼、答案關鍵字）
│   └── run_eval.py          自動評估：檢索（Hit@1/3、MRR、Hit@k 曲線）與 agent（工具、答案）
├── docs/
│   ├── architecture.md      架構與流程：整體架構、執行流程、三個情境、各組成部分放大
│   ├── experiments.md       實驗與測試紀錄
│   ├── make_diagrams.py     產生 images/ 裡的所有圖
│   └── images/              圖檔：arch-（架構）、flow-（流程）、scenario-（情境）
├── data/                    手冊與產生的資料（不上傳 GitHub）
├── test_ollama.py           測試能否呼叫 Ollama
└── test_remote.py           測試遠端模型 API 能否連線、是否支援 tool calling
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

終端機 1：啟動模擬伺服器（BMC）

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

### 使用遠端模型（選用）

可以改用 OpenAI 相容格式的遠端 API。在專案根目錄建立 `.env`（已在 `.gitignore`，不會上傳）：

```
REMOTE_BASE_URL=https://你的 API 網址/v1
REMOTE_MODEL=模型名稱
REMOTE_API_KEY=你的 key
```

先確認能連線、支援 tool calling：

```bash
python test_remote.py
```

再用 `LLM_BACKEND=remote` 啟動（不加就是本機）：

```bash
LLM_BACKEND=remote python agent/main.py
```

`rag/ask.py` 也可以這樣切換：

```bash
LLM_BACKEND=remote python rag/ask.py
```

### 評估

模擬伺服器（BMC）要用固定的漏水狀態啟動，結果才能比較：

```bash
MOCK_LEAK=leakage3 python -m uvicorn mock_bmc.server:app --port 8000
```

```bash
python eval/run_eval.py --retrieval
```

多抓前 20 段，看 Hit@5、10、20，以及沒找到的題目正確段落排第幾名（加 `--verbose` 會列出每一題）：

```bash
python eval/run_eval.py --retrieval --depth 20
```

```bash
python eval/run_eval.py --agent
```

```bash
LLM_BACKEND=remote python eval/run_eval.py --agent
```

結果存在 `eval/results/`（不上傳）。

### 只測試 RAG 問答（不經過 agent）



```bash
python rag/ask.py
```

## 測試結果摘要

詳細紀錄見 [docs/experiments.md](docs/experiments.md)。評估集 32 題（`eval/eval_set.json`），用 `eval/run_eval.py` 自動評估。

**檢索**（25 題有正確頁碼）：Hit@1 88%、Hit@3 92%、MRR 0.89（修正搜尋用文字的截短方式前為 80%、84%、0.82）。擴大到前 10 段時 Hit@10 為 100%，代表剩下的錯誤是排序問題，不是找不到，所以下一步是 reranker

**agent**（32 題，每題 1 次）：

| 指標 | 本機 Qwen 3.5 4B | 遠端 Qwen 35B-A3B |
| --- | --- | --- |
| 工具選擇正確率 | 75% | 97% |
| 答案關鍵字命中率 | 78% | 91% |
| 沒查手冊就引用／說找不到（引用檢查警告） | 6 次 | 0 次 |
| 平均每題秒數 | 約 6 秒 | 約 11 秒 |

主要發現：

- 4B 的錯誤主要是**不查手冊就回答**，35B 的錯誤主要是**檢索沒找到正確段落**；同一個檢索改進讓 35B 的答案命中率從 88% 升到 91%，4B 則沒有變化
- 引用檢查實際抓到 4B 沒查手冊卻編出 API 和頁碼的情況
- 人工確認實際擋下一次模型把「重開 BMC」誤用成重開主系統

限制：每題只跑 1 次、答案用關鍵字判斷；評估集在開發中被反覆用來調整，作用接近驗證集，分數可能偏樂觀；遠端模型會把問題和手冊內容送到外部伺服器。

## 參考資料

BMC 的 API 格式依照 NVIDIA Switch BMC User Manual v88.0002.0931。
手冊 PDF 版權屬於 NVIDIA，未包含在此專案中。