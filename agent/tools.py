"""
tools.py：agent 可以使用的工具

這個檔案有四個部分：
    1. 工具函式：真正執行的程式（查 BMC、查手冊、重開機）
    2. 需要人工確認的工具：清單，以及確認畫面要顯示的固定說明
    3. TOOLS：給 Qwen 看的「說明書」，Qwen 根據它決定要用哪個工具、傳什麼參數
    4. TOOL_FUNCTIONS：工具名稱 → 函式的對照表，main.py 用它找到要執行的函式

新增工具時，1、3、4 都要加；會改變設備狀態的工具，2 也要加。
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


def reset_system(reset_type: str) -> dict:
    """
    重新啟動主系統（手冊 p.51 Apply Reset）

    ⚠️ 會改變設備狀態的操作。這個函式本身不做確認，
       確認由 main.py 在呼叫之前強制執行（見 REQUIRES_CONFIRMATION）
    """
    # 在送出前再檢查一次參數。Qwen 有可能傳錯（例如 "Restart"），
    # 不在清單裡就直接拒絕，不送到 BMC
    if reset_type not in RESET_EFFECTS:
        return {"error": f"不支援的 reset_type：{reset_type}，只能是 {list(RESET_EFFECTS)}"}
    r = httpx.post(
        f"{BMC_URL}/redfish/v1/Systems/System_0/Actions/ComputerSystem.Reset",
        json={"ResetType": reset_type},
        auth=AUTH, timeout=10,
    )
    r.raise_for_status()
    return {"executed": True, "reset_type": reset_type, "bmc_response": r.json()}


# ===== 2. 需要人工確認的工具 =====

# 每種 reset_type 的影響，依照手冊 p.51 整理
# 確認畫面顯示的是這裡「寫死的文字」，不是 Qwen 產生的描述。
# 原因：RAG 測試時，Qwen 曾把「重啟主系統」說成「重啟 BMC」（experiments.md 發現 2），
#       所以使用者做決定時看到的資訊，不能依賴 Qwen 說得對不對
RESET_EFFECTS = {
    "ForceRestart": "強制重新啟動主系統的 COMe CPU 與 ASICs。手冊建議只在 CPU 或 ASICs 卡住時使用。",
    "PowerCycle": "主系統斷電後再重新上電（系統復原用）。",
    "ForceOn": "立即開啟主系統的 COMe CPU 與 ASICs。",
    "ForceOff": "立即關閉主系統的 COMe CPU 與 ASICs，交換器會停止運作。",
}

# 呼叫前必須由使用者確認的工具名稱。main.py 會檢查這個集合
# 以後新增韌體更新、恢復原廠設定等操作，也要加進來
REQUIRES_CONFIRMATION = {"reset_system"}


def describe_action(name: str, args: dict) -> str:
    """
    產生確認畫面要顯示的說明：對象、API、影響
    全部由程式根據參數組出來，不使用 Qwen 的文字
    """
    if name == "reset_system":
        reset_type = args.get("reset_type")
        effect = RESET_EFFECTS.get(reset_type, "（不支援的 reset_type，執行時會被拒絕）")
        return (
            f"  操作：重新啟動主系統（手冊 p.51 Apply Reset）\n"
            f"  對象：主系統 System_0 的 COMe CPU 與 ASICs（不是 BMC 本身）\n"
            f"  API ：POST {BMC_URL}/redfish/v1/Systems/System_0/Actions/ComputerSystem.Reset\n"
            f"  參數：{{\"ResetType\": \"{reset_type}\"}}\n"
            f"  影響：{effect}"
        )
    # 防呆：如果有工具被加進 REQUIRES_CONFIRMATION，卻忘了在這裡寫說明，
    # 至少顯示工具名稱和參數，不會讓確認畫面空白
    return f"  操作：{name}\n  參數：{args}"


def warm_up():
    """
    預先載入 BGE-M3 和 Chroma

    retrieve.py 是第一次搜尋時才載入模型（要好幾秒）。
    main.py 啟動時先呼叫這個函式，第一個問題就不用多等
    """
    search("BMC", k=1)


# ===== 3. 給模型看的說明書 =====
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
    {
        "type": "function",
        "function": {
            "name": "reset_system",
            # 說明裡強調三件事：
            #   1. 重啟的是主系統，不是 BMC → 避免 Qwen 拿它來「重啟 BMC」
            #   2. 只在使用者明確要求「執行」時使用 → 問「怎麼重開」應該用 search_manual
            #   3. 系統會自動要求確認 → 避免 Qwen 自己先在對話中問一次，變成確認兩次
            # 刻意不寫手冊頁碼：測試時 Qwen 沒查手冊，卻抄了這裡的頁碼回答「根據手冊 p.51」，
            #   讓沒查證的內容看起來像有出處。頁碼只留在給人看的確認畫面（describe_action）
            "description": "重新啟動主系統 System_0 的 COMe CPU 與 ASICs，不是重新啟動 BMC 本身。只有在使用者明確要求「執行」重開機、開機或關機時才使用；如果使用者只是詢問方法，請改用 search_manual。呼叫後系統會自動向使用者確認，你不需要先在對話中詢問。",
            "parameters": {
                "type": "object",
                "properties": {
                    "reset_type": {
                        "type": "string",
                        # enum：限定只能是這 4 個值，Qwen 比較不會自己編一個
                        "enum": ["ForceRestart", "PowerCycle", "ForceOn", "ForceOff"],
                        "description": "ForceRestart：強制重啟（CPU/ASICs 卡住時）；PowerCycle：斷電再上電；ForceOn：開機；ForceOff：關機。使用者沒有指定時用 PowerCycle。",
                    }
                },
                "required": ["reset_type"],
            },
        },
    },
]

# ===== 4. 名稱 → 實際執行的函式 =====
TOOL_FUNCTIONS = {
    "get_temperature": get_temperature,
    "check_leak_sensors": check_leak_sensors,
    "search_manual": search_manual,
    "reset_system": reset_system,
}