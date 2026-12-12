"""
tools.py：agent 可以使用的工具

這個檔案有三個部分：
    1. 工具函式：真正執行的程式（查 BMC、查手冊）
    2. TOOLS：給 Qwen 看的「說明書」，Qwen 根據它決定要用哪個工具、傳什麼參數
    3. TOOL_FUNCTIONS：工具名稱 → 函式的對照表，main.py 用它找到要執行的函式

新增工具時，三個部分都要加。
"""

import os
import sys
from pathlib import Path

import httpx

# 讓這個檔案能匯入專案根目錄底下的 rag/ 資料夾
# 原因：執行 python agent/main.py 時，Python 只會在 agent/ 資料夾裡找要匯入的檔案，
#       找不到旁邊的 rag/。所以把專案根目錄（agent/ 的上一層）加進搜尋路徑
# Path(__file__)：這個檔案的位置 → .resolve()：轉成完整路徑 → .parent.parent：往上兩層
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from rag.retrieve import search  # noqa: E402  （這行要放在上面加路徑之後，所以不在檔案開頭）

BMC_URL = os.getenv("BMC_URL", "http://localhost:8000")
AUTH = (os.getenv("BMC_USER", "root"), os.getenv("BMC_PASSWORD", "0penBmc"))

# search_manual 一次回傳幾段手冊。跟 RAG 基準測試一樣用 3 段（Hit@3 = 83%）
MANUAL_TOP_K = 3


# ===== 1. 工具函式 =====

def get_temperature() -> dict:
    """查詢 BMC 溫度感測器"""
    r = httpx.get(f"{BMC_URL}/redfish/v1/Chassis/MGX_BMC_0/Sensors/BMC_TEMP", auth=AUTH, timeout=10)
    r.raise_for_status()
    data = r.json()
    t = data["Thresholds"]
    # 只回傳模型需要的欄位，不要把整包 JSON 丟給它
    return {
        "reading_celsius": data["Reading"],
        "health": data["Status"]["Health"],
        "upper_caution_celsius": t["UpperCaution"]["Reading"],
        "upper_critical_celsius": t["UpperCritical"]["Reading"],
    }


def check_leak_sensors() -> dict:
    """一次查詢 6 個漏水感測器"""
    states = {}
    for i in range(1, 7):
        sensor_id = f"leakage{i}"
        r = httpx.get(
            f"{BMC_URL}/redfish/v1/Chassis/MGX_BMC_0/ThermalSubsystem/LeakDetection/LeakDetectors/{sensor_id}",
            auth=AUTH, timeout=10,
        )
        r.raise_for_status()
        states[sensor_id] = r.json()["DetectorState"]
    abnormal = [s for s, state in states.items() if state != "OK"]
    return {"sensors": states, "abnormal": abnormal}


def search_manual(query: str) -> dict:
    """
    搜尋 BMC 使用手冊，回傳最相關的 3 段原文和頁碼

    回傳的是「手冊段落」，不是答案：
        由 agent 的 Qwen 讀段落後回答。這樣 Qwen 可以同時看到手冊和 BMC 即時資料，
        例如「現在溫度危險嗎？」可以拿即時溫度跟手冊的門檻比較，一次回答。
        如果改成呼叫 rag/ask.py 直接拿答案，Qwen 要跑兩次，而且看不到即時資料。

    不回傳相似度分數：
        基準測試證明分數無法判斷「手冊有沒有答案」，給 Qwen 看反而可能誤導它
    """
    hits = search(query, k=MANUAL_TOP_K)
    return {
        "results": [
            {"page": h["page"], "title": h["title"], "text": h["text"]}
            for h in hits
        ]
    }


def warm_up():
    """
    預先載入 BGE-M3 和 Chroma

    retrieve.py 是第一次搜尋時才載入模型（要好幾秒）。
    main.py 啟動時先呼叫這個函式，第一個問題就不用多等
    """
    search("BMC", k=1)


# ===== 2. 給模型看的說明書 =====
# description 是 Qwen 決定「要不要用、用哪個」的唯一依據，所以要寫清楚各工具的分工：
#   get_temperature / check_leak_sensors → 「現在」的即時狀態
#   search_manual                        → 手冊上寫的知識（怎麼做、規格、門檻、故障處理）
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_temperature",
            "description": "查詢 BMC「目前」的溫度讀數、健康狀態與警告門檻（即時資料）。使用者問到現在的溫度、是否過熱時使用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_leak_sensors",
            "description": "檢查 6 個漏水感測器（leakage1~leakage6）「目前」的狀態，回傳每個感測器狀態與異常清單（即時資料）。使用者問到現在有沒有漏水、液冷是否正常時使用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_manual",
            "description": "搜尋 NVIDIA Switch BMC 使用手冊，回傳最相關的 3 段原文與頁碼。使用者問到操作方法、Redfish API 指令、參數、規格、預設值、門檻定義、故障處理步驟等「手冊上寫的內容」時使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        # 叫它保留原本的問題：BGE-M3 本來就支援中文，
                        # Qwen 自己改寫或縮短，反而可能漏掉關鍵字
                        "description": "要在手冊中搜尋的問題，直接使用使用者原本的問題，不要改寫。",
                    }
                },
                "required": ["query"],
            },
        },
    },
]

# ===== 3. 名稱 → 實際執行的函式 =====
TOOL_FUNCTIONS = {
    "get_temperature": get_temperature,
    "check_leak_sensors": check_leak_sensors,
    "search_manual": search_manual,
}