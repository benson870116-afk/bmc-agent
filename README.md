# BMC Agent

一個能操作 NVIDIA 交換器 BMC（Tool Calling），並能查詢 BMC 手冊（RAG）的 AI 維運助理。
模型使用本地執行的 Qwen 3.5（透過 Ollama），BMC 以照官方手冊格式模擬的伺服器代替。

## 進度
- [x] 假 BMC 伺服器（模擬 Redfish API：溫度、漏水感測器）
- [x] Tool calling agent
- [ ] RAG（查詢 BMC 手冊）
- [ ] 整合 RAG 與 Tool
- [ ] 評估

## 專案結構
```
bmc-agent/
├── mock_bmc/server.py   假 BMC 伺服器（FastAPI）
├── agent/tools.py       Tool 函式、說明書、對照表
├── agent/main.py        Agent 主程式（tool calling 循環）
└── test_ollama.py       測試能否呼叫 Ollama
```

## 環境需求
- Python 3.11
- [Ollama](https://ollama.com)，並下載模型：`ollama pull qwen3.5:4b`

## 安裝
```bash
conda create -n bmc-agent python=3.11 -y
conda activate bmc-agent
python -m pip install -r requirements.txt
```

## 執行
開兩個終端機。

終端機 1：啟動假 BMC 伺服器
```bash
python -m uvicorn mock_bmc.server:app --reload --port 8000
```

終端機 2：啟動 agent
```bash
python agent/main.py
```

可以試著問：「現在 BMC 幾度？」「漏水感測器都正常嗎？」

測試漏水異常的情況，用這行啟動伺服器，固定讓 3 號感測器異常：
```bash
MOCK_LEAK=leakage3 python -m uvicorn mock_bmc.server:app --reload --port 8000
```

## 參考資料
BMC 的 API 格式依照 NVIDIA Switch BMC User Manual v88.0002.0931。
手冊 PDF 版權屬於 NVIDIA，未包含在此專案中。