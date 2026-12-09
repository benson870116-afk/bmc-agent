import os
import httpx

BMC_URL = os.getenv("BMC_URL", "http://localhost:8000")
AUTH = (os.getenv("BMC_USER", "root"), os.getenv("BMC_PASSWORD", "0penBmc"))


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


# ---------- 給模型看的說明書 ----------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_temperature",
            "description": "查詢 BMC 目前的溫度與警告門檻。使用者問到溫度、過熱、散熱時使用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_leak_sensors",
            "description": "檢查 6 個漏水感測器（leakage1~leakage6）的狀態，回傳每個感測器狀態與異常清單。使用者問到漏水、液冷、感測器異常時使用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

# 名稱 → 實際執行的函式
TOOL_FUNCTIONS = {
    "get_temperature": get_temperature,
    "check_leak_sensors": check_leak_sensors,
}