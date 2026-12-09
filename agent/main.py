import json
import re
import ollama
import json
import ollama
from tools import TOOLS, TOOL_FUNCTIONS

MODEL = "qwen3.5:4b"

SYSTEM_PROMPT = """你是 NVIDIA GB200 交換器 BMC 的維運助理。
規則：
1. 需要即時狀態（溫度、漏水）時，一定要使用工具查詢，不要自己猜數字。
2. 一般問候或閒聊不需要使用工具。
3. 用繁體中文簡潔回答。
4. 輸出會顯示在終端機，不要使用 Markdown 格式（不要用 ** 或 *）。
5. 工具回傳錯誤時，只能說明「無法取得資料」，並請使用者確認 BMC 伺服器是否運作。不可以推測狀態是否正常，也不要自己編造其他建議。"""


def run_tool(name: str, args: dict) -> dict:
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"未知的工具：{name}"}
    try:
        return func(**(args or {}))
    except Exception as e:
        return {"error": str(e)}  # 錯誤也回傳給模型，讓它能告訴使用者


def chat(user_message: str, max_steps: int = 5) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    for _ in range(max_steps):
        response = ollama.chat(model=MODEL, messages=messages, tools=TOOLS, think=False)
        message = response.message
        messages.append(message)

        # 模型沒有要用工具 → 這就是最終回答
        if not message.tool_calls:
            return re.sub(r"\*+", "", message.content)

        # 模型要用工具 → 幫它執行，把結果放回對話
        for call in message.tool_calls:
            name = call.function.name
            args = call.function.arguments
            print(f"  🔧 呼叫工具：{name}({args})")
            result = run_tool(name, args)
            print(f"  📦 工具結果：{result}")
            messages.append({
                "role": "tool",
                "tool_name": name,
                "content": json.dumps(result, ensure_ascii=False),
            })

    return "（超過最大步數，停止）"


if __name__ == "__main__":
    print("BMC 維運助理（輸入 exit 離開）")
    while True:
        question = input("\n你：").strip()
        if question in ("", "exit", "quit"):
            break
        print(f"助理：{chat(question)}")