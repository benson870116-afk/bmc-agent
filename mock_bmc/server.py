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