# 運作流程

這份文件說明 BMC Agent 的程式之間怎麼互相呼叫。先看整體架構圖了解有哪些組成部分，再看執行流程圖了解平常怎麼運作，接著看三個情境的具體例子，最後放大 Agent 核心、模型、工具和 RAG 的細節。情境圖的數字代表執行順序，顏色代表角色：綠色是自己寫的程式、紫色是模型、灰色是外部服務或資料、橘色是人工確認或檢查。圖下方的表格補充每一步「為什麼」這樣做。

圖片由 `docs/make_diagrams.py` 產生。流程改變時，修改那支程式後執行 `python docs/make_diagrams.py` 重新產生。

---

## 角色

| 角色 | 檔案 | 負責什麼 |
| --- | --- | --- |
| 使用者 | — | 在終端機輸入問題 |
| 總管 | `agent/main.py` | 管理對話、把問題交給 Qwen、執行 Qwen 要用的工具、人工確認、引用檢查 |
| 呼叫模型 | `agent/llm.py` | 把對話和工具說明交給模型、把模型的回覆轉成 main.py 用的格式；處理本機和遠端兩種 API 格式的差異 |
| 模型 | Qwen 3.5 4B（本機 Ollama，預設）或 Qwen 35B-A3B（遠端 API） | 決定要不要用工具、用哪個；讀工具結果後產生回答。**只會「說」要用工具，不會自己執行** |
| 手腳 | `agent/tools.py` | 工具函式，真正去呼叫 BMC 或搜尋手冊 |
| 模擬伺服器（BMC） | `mock_bmc/server.py` | 模擬 Redfish API（localhost:8000） |
| 手冊搜尋 | `rag/retrieve.py` | 用 BGE-M3 把問題轉成向量，在 Chroma 找最相關的 3 段 |

---

## 整體架構

agent 由五個組成部分構成，每個虛線框是一個部分，框裡是它包含的細項。箭頭是「呼叫方向」，結果沿原路回傳；這張圖不標執行順序，執行順序見後面三個情境。

![整體架構](images/arch-0-overview.svg)

| 組成部分 | 包含什麼 | 作用 |
| --- | --- | --- |
| ① Agent 核心 | `main.py` 的 agent 迴圈、`SYSTEM_PROMPT`、`confirm()`、`check_citations()` | 總管：管理對話紀錄、把問題交給模型、執行模型要的工具，並在程式裡強制安全檢查 |
| ② 模型 | `llm.py`、Qwen 4B（本機）、Qwen 35B（遠端） | 大腦：決定要不要用工具、用哪個，讀完工具結果後回答。`llm.py` 讓 Agent 核心不用管接的是哪一個 |
| ③ 工具 | `tools.py` 的 `TOOLS` 說明書和 4 個工具函式 | 手腳：說明書給模型看；函式由 Agent 核心呼叫，真的去查 BMC 或查手冊 |
| ④ RAG | `retrieve.py`、Chroma；離線的 `ingest.py`、`build_index.py` | 知識：把手冊變成可以搜尋的資料庫，用 `search_manual` 工具接進 agent |
| ⑤ 評估 | `run_eval.py`、`eval_set.json` | 直接呼叫 `main.chat()` 和 `retrieve.search()` 打分數，不經過終端機 |

模擬伺服器（BMC）是外部服務，不屬於 agent 本身；換成真的 BMC 時，只要改 `tools.py` 的網址和帳密。

---

## 執行流程

平常問一個問題時，實際會跑到的部分（不含評估和資料準備）。數字是執行順序，橘色虛線的步驟 0 只在啟動時跑 1 次。

![執行流程](images/flow-runtime.svg)

第 2～8 步是 agent 迴圈：模型還要用工具，就執行工具、把結果放回對話、再問一次模型，直到模型直接回答（最多 5 輪）。閒聊這種不用工具的問題，只會跑 1～5 和 9。

後面三個情境，就是這張圖在不同問題下的具體走法：第 7 步去模擬伺服器（情境 1、3），或去 RAG（情境 2）；情境 3 在第 6 步前多了人工確認。

---

## 步驟 0：啟動時（三個情境共用）

`python agent/main.py` 啟動時，在使用者輸入任何問題之前：

| # | 動作 |
| --- | --- |
| 0-0 | `main.py` 從 `llm.py` 匯入呼叫模型的函式。`llm.py` 被匯入時讀取環境變數 `LLM_BACKEND`，決定這次用本機還是遠端模型（遠端的網址、模型名稱、key 從 `.env` 讀） |
| 0-1 | `main.py` 從 `tools.py` 匯入 5 樣東西：`TOOLS`（給 Qwen 看的工具說明書）、`TOOL_FUNCTIONS`（工具名稱 → 函式對照表）、`REQUIRES_CONFIRMATION`（需要人工確認的工具清單）、`describe_action`（產生確認畫面的文字）、`warm_up`（預先載入模型） |
| 0-2 | `tools.py` 被匯入時，同時匯入 `rag/retrieve.py` 的 `search()` |
| 0-3 | `warm_up()` 預先載入 BGE-M3 模型和 Chroma 資料庫，第一個問題就不用多等幾秒 |

---

## 情境 1：查即時狀態——「現在溫度幾度？」

![情境 1：查即時狀態](images/scenario-1-realtime.svg)

| # | 從 → 到 | 傳了什麼 |
| --- | --- | --- |
| 1 | 使用者 → main.py | 問題：「現在溫度幾度？」 |
| 2 | main.py → Qwen | 問題 + `TOOLS` 說明書 + 系統規則 |
| 3 | Qwen → main.py | **工具呼叫請求**：「請呼叫 `get_temperature`」。Qwen 不會自己執行，只是回報想用哪個工具 |
| 4 | main.py → tools.py | 依照 `TOOL_FUNCTIONS` 找到函式並執行 |
| 5 | tools.py → 模擬伺服器 | HTTP GET，帶帳號密碼（root / 0penBmc） |
| 6 | 模擬伺服器 → tools.py | 完整的 Redfish JSON |
| 7 | tools.py → main.py | 只留 4 個欄位：溫度、健康狀態、警戒門檻、危險門檻。整包 JSON 給 Qwen 會浪費長度，也容易讓它分心 |
| 8 | main.py → Qwen | 原本的對話 + 工具結果（`role: tool`）。模型沒有記憶，所以 `TOOLS` 說明書和規則會再附一次 |
| 9 | Qwen → main.py | 最終回答。沒有工具呼叫，代表 Qwen 認為資訊夠了 |
| 10 | main.py → 使用者 | 移除 `**` 等符號後顯示 |

第 2～9 步是一個**迴圈**：只要 Qwen 還要用工具，main.py 就執行、把結果放回對話、再問 Qwen 一次，最多 5 輪（`max_steps`），避免無限循環。

---

## 情境 2：查手冊——「溫度超過多少算危險？」

跟情境 1 的差別：工具換成 `search_manual`，手腳去的地方從 BMC 換成手冊資料庫，最後多一步引用檢查。

![情境 2：查手冊](images/scenario-2-manual.svg)

| # | 從 → 到 | 傳了什麼 |
| --- | --- | --- |
| 1～4 | | 同情境 1，只是 Qwen 選的是 `search_manual`，並附上要搜尋的問題 |
| 5 | tools.py → retrieve.py | 呼叫 `search()`，要 3 段 |
| 6 | retrieve.py 內部 | BGE-M3 把問題轉成向量。必須跟建資料庫時用同一個模型，向量才能比較 |
| 7 | retrieve.py → Chroma | 用 cosine 距離找最接近的 3 個向量 |
| 8 | Chroma → retrieve.py | 3 段的**完整原文** `text`（搜尋用的是截短的 `embed_text`，回答用的是完整原文） |
| 9～10 | → main.py | 頁碼、標題、原文。不給相似度分數，因為測試證明分數無法判斷手冊有沒有答案 |
| 11 | main.py 內部 | 記下這次查到的頁碼，最後檢查用 |
| 12～13 | main.py ↔ Qwen | Qwen 讀 3 段手冊，回答並標頁碼。沒有答案就說「手冊中找不到相關資訊」 |
| 14 | main.py 內部 | **引用檢查**：回答裡的 `p.數字` 如果不在第 11 步記下的頁碼中，附上警告 |
| 15 | main.py → 使用者 | 顯示回答 |

「現在溫度危險嗎？」這種問題，Qwen 會在第 3 步**同時**要求 `get_temperature` 和 `search_manual`，main.py 依序執行兩個工具，Qwen 拿到兩邊的結果後比較再回答。

---

## 情境 3：執行操作——「幫我把主系統重開」

跟前兩個情境最大的差別：**main.py 在執行工具之前會停下來問使用者**。

![情境 3：執行操作](images/scenario-3-reset.svg)

| # | 從 → 到 | 傳了什麼 |
| --- | --- | --- |
| 1～3 | | 同情境 1，Qwen 選的是 `reset_system` |
| 4 | main.py 內部 | 檢查工具是否在 `REQUIRES_CONFIRMATION`。**這是程式的檢查，不管 Qwen 有沒有遵守 prompt 都一定會執行** |
| 5～6 | main.py ↔ tools.py | `describe_action()` 根據參數產生確認畫面：對象（主系統，不是 BMC 本身）、API、影響。這些是寫死在程式裡、依照手冊整理的文字 |
| 7 | main.py → 使用者 | 顯示確認畫面 |
| yes | | 才會真的呼叫 `reset_system`，送出 POST 到 BMC |
| 其他輸入 | | 完全不呼叫工具，BMC 不會收到任何請求。結果改成「使用者取消」交給 Qwen |
| 最後 | main.py ↔ Qwen → 使用者 | Qwen 根據結果告訴使用者已執行或已取消 |

為什麼確認畫面不用 Qwen 的描述：測試時，Qwen 曾把「重開主系統」說成「重開 BMC」。確認畫面是使用者做決定的依據，所以必須用一定正確的固定文字。

---

## ① Agent 核心放大：agent 迴圈與安全機制

把整體架構圖的「① Agent 核心」放大來看：一個問題進來後，`chat()` 的迴圈怎麼跑、什麼時候結束、安全機制在哪一步。

![Agent 核心放大](images/arch-1-core.svg)

| 問題 | 答案 |
| --- | --- |
| 迴圈什麼時候結束？ | 模型每一圈只有兩種回覆：要求用工具（`tool_calls`），或直接回答。程式只看有沒有 `tool_calls`，資料夠不夠由模型自己判斷 |
| 為什麼最多 5 圈？ | 模型判斷錯誤、一直要求工具時強制停止（`max_steps`），回傳「超過最大步數，停止」 |
| 會記得上一個問題嗎？ | 不會。同一個問題裡，每圈的工具結果都會累積在對話紀錄；但每個新問題都重新建立對話紀錄 |
| 為什麼 prompt 寫了規則，還要程式檢查？ | 模型不一定遵守 prompt。prompt 降低出錯的機率，人工確認和引用檢查用程式保證出錯時會被擋下或標出來 |

---

## ② 模型放大：切換本機與遠端模型

把整體架構圖的「② 模型」放大來看。情境圖中所有「main.py ↔ Qwen」的箭頭，實際上都經過 `agent/llm.py`。

![模型放大](images/arch-2-model.svg)

main.py 只呼叫 `llm.py` 的三個函式，不需要知道背後是哪一種模型：

| 函式 | 做什麼 |
| --- | --- |
| `complete(messages, tools)` | 把對話和工具說明交給模型，回傳模型的回覆（回答文字 + 要呼叫的工具） |
| `assistant_message(reply)` | 把模型的回覆轉成能放回對話紀錄的格式 |
| `tool_message(call, text)` | 把工具結果轉成能放回對話紀錄的格式 |

兩種模型的 API 格式不同，差異都在 `llm.py` 裡處理：

| | 本機（預設） | 遠端（`LLM_BACKEND=remote`） |
| --- | --- | --- |
| 模型 | Qwen 3.5 4B | Qwen 35B-A3B |
| API 格式 | Ollama 原生 API（`ollama.chat`） | OpenAI 相容 API（`openai` 套件） |
| 工具參數 | 已經是 dict | JSON 字串，要轉成 dict |
| 工具結果怎麼對應到哪次呼叫 | 用工具名稱 | 用 `tool_call_id` |
| 讀取長度上限 | 程式設定 `num_ctx = 8192` | 由伺服器決定 |

本機刻意維持 `ollama.chat`，沒有改用 Ollama 也提供的 OpenAI 相容網址：那個網址不能在程式裡設定 `num_ctx`，會回到預設的 4096，手冊段落可能被截掉。

`rag/ask.py`（單獨測試 RAG）也透過 `llm.py` 呼叫模型，所以一樣能用 `LLM_BACKEND` 切換。

---

## ③ 工具放大：模型看說明書，程式執行函式

把整體架構圖的「③ 工具」放大來看。`tools.py` 裡有兩份東西容易混淆：

![工具放大](images/arch-3-tools.svg)

| 名稱 | 給誰用 | 內容 |
| --- | --- | --- |
| `TOOLS` | 模型 | 工具說明書：名稱、什麼時候用、參數格式。模型只看得到這份，看不到程式碼 |
| `TOOL_FUNCTIONS` | `main.py` | 工具名稱 → 真正執行的函式。模型說要用哪個工具後，`run_tool()` 用它找到函式來執行 |
| `REQUIRES_CONFIRMATION` | `main.py` | 需要人工確認的工具清單，目前只有 `reset_system`。以後新增韌體更新、恢復原廠設定等操作也要加進來 |

圖中 1～6 是 agent 迴圈的一圈：模型看說明書（1）→ 說要用哪個工具（2）→ `main.py` 找到函式並執行（3）→ 工具去 BMC 或 RAG 查資料（4）→ 結果交回 `main.py`（5）→ 放回對話交給模型（6）。模型看到結果後再判斷：還要用工具就再來一圈，資料夠了就直接回答。

注意：模型沒有記憶，`TOOLS` 和規則每一圈呼叫模型時都會重新附上。步驟 0 只是讓「程式」把 `TOOLS` 載入記憶體，不是讓模型記住。

---

## ④ RAG 放大：離線建資料庫、線上搜尋

把整體架構圖的「④ RAG」放大來看。上面是離線階段（只在第一次、或手冊更新時跑），下面是線上階段（模型呼叫 `search_manual` 時），兩邊靠 Chroma 接起來。

![RAG 放大](images/arch-4-rag.svg)

離線階段的兩支程式：

| 程式 | 做什麼 | 產生什麼 |
| --- | --- | --- |
| `rag/ingest.py` | 讀 PDF → 清掉頁尾、隱形字元 → 用每個字的座標重建表格 → 依指令標題切成 61 段 → 每段存完整原文 `text` 和截短 JSON 的 `embed_text` → 自動檢查 | `data/chunks.json` |
| `rag/build_index.py` | 把每段的「上下文 + `embed_text`」轉成向量 → 連同完整原文、頁碼存進 Chroma → 自動檢查 | `data/chroma/` |

這兩個檔案都含有 NVIDIA 手冊原文，已加入 `.gitignore`，不會上傳到 GitHub。