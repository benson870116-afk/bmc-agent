import os
import random
from datetime import datetime

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

app = FastAPI(title="Mock NVIDIA Switch BMC")
security = HTTPBasic()

# 手冊 p.8：預設 root 帳號密碼
USERS = {"root": "0penBmc"}


def check_auth(credentials: HTTPBasicCredentials = Depends(security)):
    """模擬手冊裡 curl -u <user>:<p/w> 的帳密驗證"""
    if USERS.get(credentials.username) != credentials.password:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return credentials.username


# 手冊 p.57：Show Temperature Sensor Information
@app.get("/redfish/v1/Chassis/MGX_BMC_0/Sensors/BMC_TEMP")
def get_bmc_temperature(user: str = Depends(check_auth)):
    reading = round(random.uniform(38.0, 45.0), 3)  # 模擬溫度在 38–45°C 之間浮動
    return {
        "@odata.id": "/redfish/v1/Chassis/MGX_BMC_0/Sensors/BMC_TEMP",
        "@odata.type": "#Sensor.v1_2_0.Sensor",
        "Id": "BMC_TEMP",
        "Name": "BMC TEMP",
        "Reading": reading,
        "ReadingRangeMax": 127.0,
        "ReadingRangeMin": -128.0,
        "ReadingType": "Temperature",
        "ReadingUnits": "Cel",
        "Status": {"Health": "OK", "HealthRollup": "OK", "State": "Enabled"},
        "Thresholds": {
            "LowerCaution": {"Reading": 5.0},
            "UpperCaution": {"Reading": 105.0},
            "UpperCritical": {"Reading": 108.0},
        },
    }

# 手冊 p.86：Leakage Sensor Status
LEAK_SENSORS = [f"leakage{i}" for i in range(1, 7)]  # leakage1 ~ leakage6


@app.get("/redfish/v1/Chassis/MGX_BMC_0/ThermalSubsystem/LeakDetection/LeakDetectors/{sensor_id}")
def get_leak_detector(sensor_id: str, user: str = Depends(check_auth)):
    if sensor_id not in LEAK_SENSORS:
        raise HTTPException(status_code=404, detail=f"Leak detector {sensor_id} not found")

    # 測試用：設定環境變數 MOCK_LEAK=leakage3，就固定讓 3 號感測器異常
    forced = os.getenv("MOCK_LEAK")
    if forced:
        state = "Critical" if sensor_id == forced else "OK"
    else:
        state = "Critical" if random.random() < 0.1 else "OK"  # 平常 10% 機率異常

    return {
        "@odata.id": f"/redfish/v1/Chassis/MGX_BMC_0/ThermalSubsystem/LeakDetection/LeakDetectors/{sensor_id}",
        "@odata.type": "#LeakDetector.v1_0_1.LeakDetector",
        "DetectorState": state,
        "Id": sensor_id,
        "LeakDetectorType": "Moisture",
        "Name": "Leak Detector",
        "Status": {"Health": state, "State": "Enabled"},
    }

# 手冊 p.51：Apply Reset
# 重新啟動「主系統」（COMe CPU 與 ASICs），不是重新啟動 BMC 本身
# curl -X POST .../Systems/System_0/Actions/ComputerSystem.Reset -d '{"ResetType": "<reset_type>"}'
RESET_TYPES = {"ForceRestart", "PowerCycle", "ForceOn", "ForceOff"}

# 記錄收到的重開機請求，方便測試時確認「到底有沒有真的送出」
RESET_LOG = []


@app.post("/redfish/v1/Systems/System_0/Actions/ComputerSystem.Reset")
def reset_system(payload: dict = Body(...), user: str = Depends(check_auth)):
    reset_type = payload.get("ResetType")
    # 不認得的 ResetType 回傳 400（請求格式錯誤），跟真的 BMC 一樣拒絕執行
    if reset_type not in RESET_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ResetType: {reset_type}. Allowed: {sorted(RESET_TYPES)}",
        )

    # 這是模擬伺服器，不會真的重開任何東西，只記錄下來並印在終端機
    entry = {"time": datetime.now().isoformat(timespec="seconds"), "user": user, "ResetType": reset_type}
    RESET_LOG.append(entry)
    print(f"⚡ [mock BMC] 收到重開機請求：{entry}")

    # 簡化的回應：真正的 BMC 可能回傳不同格式，這裡只回傳是否受理
    return {"ResetType": reset_type, "Result": "Accepted"}