import os
import random
from fastapi import FastAPI, Depends, HTTPException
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