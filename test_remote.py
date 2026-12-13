"""
test_remote.py：測試遠端模型 API 能不能用、支不支援 tool calling

API key 不寫在程式裡，從專案根目錄的 .env 檔讀取。.env 的內容（三行，等號兩邊不要空格）：
    REMOTE_BASE_URL=https://...
    REMOTE_MODEL=模型名稱
    REMOTE_API_KEY=你的 key

.env 必須在 .gitignore 裡，絕對不能 commit。

執行方式（在專案根目錄）：
    python test_remote.py

這支程式只送出兩個測試問題，不會送出手冊內容。
"""

import os

from dotenv import load_dotenv   # 讀取 .env 檔，把裡面的設定變成環境變數
from openai import OpenAI         # 這個 API 跟 OpenAI 格式相容，所以用 OpenAI 的套件連線

# 讀取 .env。找不到檔案不會報錯，所以下面要自己檢查設定有沒有讀到
load_dotenv()

BASE_URL = os.getenv("REMOTE_BASE_URL")
MODEL = os.getenv("REMOTE_MODEL")
API_KEY = os.getenv("REMOTE_API_KEY")

missing = [name for name, value in
           (("REMOTE_BASE_URL", BASE_URL), ("REMOTE_MODEL", MODEL), ("REMOTE_API_KEY", API_KEY))
           if not value]
if missing:
    raise SystemExit(f".env 裡缺少：{missing}，請確認 .env 在專案根目錄，而且名稱拼對")

# 只印出 key 的前 4 碼和長度，確認有讀到，但不印出完整 key
print(f"網址：{BASE_URL}")
print(f"模型：{MODEL}")
print(f"key ：{API_KEY[:4]}...（共 {len(API_KEY)} 字元）")

client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=60)

# ===== 測試 1：一般對話 =====
print("\n[測試 1] 一般對話")
response = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "用一句繁體中文介紹你自己。"}],
    temperature=0,
)
print("回答：", response.choices[0].message.content)

# ===== 測試 2：tool calling =====
# 用跟 agent/tools.py 一樣格式的工具說明，看模型會不會要求呼叫工具
# 只是看模型「說」要用哪個工具，不會真的執行，也不需要開模擬伺服器（BMC）
print("\n[測試 2] tool calling")
tools = [{
    "type": "function",
    "function": {
        "name": "get_temperature",
        "description": "查詢 BMC「目前」的溫度讀數與警告門檻（即時資料）。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]
response = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "現在 BMC 溫度幾度？"}],
    tools=tools,
    temperature=0,
)
message = response.choices[0].message
if message.tool_calls:
    for call in message.tool_calls:
        print(f"✅ 模型要求呼叫工具：{call.function.name}({call.function.arguments})")
else:
    # 沒有要求呼叫工具：可能是伺服器沒開啟 tool calling 功能，或模型直接用文字回答
    print("❌ 模型沒有要求呼叫工具，直接回答：", message.content)