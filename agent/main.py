"""
main.py：BMC 維運助理的主程式（agent 迴圈）

流程：
    使用者問題 → Qwen 判斷要不要用工具、用哪個
        → 要用：執行工具，把結果放回對話，再問 Qwen 一次（最多 MAX_STEPS 輪）
        → 不用：Qwen 的回答就是最終答案

執行方式（在專案根目錄，Ollama 和 mock BMC 都要開著）：
    python agent/main.py
"""

import json
import re

import ollama

from tools import TOOLS, TOOL_FUNCTIONS, warm_up

MODEL = "qwen3.5:4b"

# Qwen 一次能讀的文字長度上限（token）。Ollama 預設只有 4096，超過會被「默默」截掉。
# search_manual 回傳 3 段手冊原文，最長可能 3,600 token，加上規則、問題、其他工具結果會超過，
# 被截掉的話 Qwen 就讀不到完整手冊內容，所以調高到 8192（跟 rag/ask.py 一樣）
NUM_CTX = 8192

# 工具結果印在終端機時最多顯示幾個字。手冊段落很長，全部印出來會洗版
PREVIEW_CHARS = 300

SYSTEM_PROMPT = """你是 NVIDIA GB200 交換器 BMC 的維運助理。

工具使用規則：
1. 問到「現在」的狀態（目前溫度、有沒有漏水），一定要用 get_temperature 或 check_leak_sensors 查詢，不要自己猜數字。
2. 問到手冊上的知識（操作方法、API 指令、參數、規格、預設值、門檻、故障處理），一定要用 search_manual 查詢，不可以用你自己原本知道的知識回答。
3. 同時需要即時狀態和手冊知識時（例如「現在溫度危險嗎？」），兩種工具都要用，再把兩者比較後回答。
4. 一般問候或閒聊不需要使用工具。

回答規則：
5. 根據 search_manual 回答時，每個重點後面標出處 (p.頁碼)。如果回傳的段落裡沒有答案，只回答「手冊中找不到相關資訊」，不要猜測或補充。
6. 工具回傳錯誤時，只能說明「無法取得資料」，並請使用者確認 BMC 伺服器是否運作。不可以推測狀態是否正常，也不要自己編造其他建議。
7. 用繁體中文簡潔回答。指令、API 路徑、參數名稱保留英文原文。
8. 輸出會顯示在終端機，不要使用 Markdown 格式（不要用 ** 或 *）。"""
# 規則 1、2 是兩類工具的分工；規則 3 讓 Qwen 知道可以組合使用
# 規則 5 沿用 rag/ask.py 的做法：標頁碼、找不到就說找不到
# 規則 6 是第 1 階段加的，防止工具出錯時 Qwen 亂猜


def run_tool(name: str, args: dict) -> dict:
    """依名稱找到工具函式並執行；任何錯誤都包成 {"error": ...} 回傳，讓 Qwen 能告訴使用者"""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"未知的工具：{name}"}
    try:
        return func(**(args or {}))
    except Exception as e:
        return {"error": str(e)}


def preview(result: dict) -> str:
    """把工具結果轉成文字，太長就截斷，只用在終端機顯示（交給 Qwen 的仍是完整內容）"""
    text = json.dumps(result, ensure_ascii=False)
    if len(text) > PREVIEW_CHARS:
        return text[:PREVIEW_CHARS] + f"...（共 {len(text)} 字，已截斷顯示）"
    return text


def chat(user_message: str, max_steps: int = 5) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    for _ in range(max_steps):
        response = ollama.chat(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            think=False,
            options={
                # 0：每次選機率最高的字，讓回答盡量穩定（GPU 計算仍可能有微小差異）
                "temperature": 0,
                "num_ctx": NUM_CTX,
            },
        )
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
            print(f"  📦 工具結果：{preview(result)}")
            messages.append({
                "role": "tool",
                "tool_name": name,
                # 交給 Qwen 的是完整結果，不是上面截斷的預覽
                "content": json.dumps(result, ensure_ascii=False),
            })

    return "（超過最大步數，停止）"


if __name__ == "__main__":
    print("載入手冊搜尋模型...")
    warm_up()
    print("BMC 維運助理（輸入 exit 離開）")
    while True:
        question = input("\n你：").strip()
        if question in ("", "exit", "quit"):
            break
        print(f"助理：{chat(question)}")