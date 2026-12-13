"""
llm.py：呼叫語言模型。把「本機 Ollama」和「遠端 OpenAI 格式 API」的差異包起來

main.py 只呼叫這裡的三個函式，不需要知道背後用哪一種：
    complete(messages, tools) → 問模型，回傳 Reply（回答文字 + 要呼叫的工具）
    assistant_message(reply)  → 把模型的回覆轉成可以放回對話紀錄的格式
    tool_message(call, text)  → 把工具結果轉成可以放回對話紀錄的格式

用環境變數 LLM_BACKEND 切換（沒設定就用本機）：
    python agent/main.py                         → 本機 Ollama（qwen3.5:4b）
    LLM_BACKEND=remote python agent/main.py      → 遠端 API（網址、模型、key 從 .env 讀）

為什麼本機不也改用 OpenAI 格式：
    Ollama 也有 OpenAI 格式的網址，但用那個網址時不能在程式裡設定 num_ctx，
    會回到預設的 4096，手冊段落會被默默截掉，跟之前的評估結果就不能比較了。
    所以本機維持原本的 ollama.chat 寫法，只在遠端時用 OpenAI 格式。
"""

import json
import os
import re
from dataclasses import dataclass, field

from dotenv import load_dotenv

# 讀取專案根目錄的 .env（遠端 API 的網址、模型名稱、key）
# 如果在指令前面已經設定了同名的環境變數，以指令前面的為準（load_dotenv 預設不覆蓋）
load_dotenv()

BACKEND = os.getenv("LLM_BACKEND", "ollama")

if BACKEND == "ollama":
    import ollama
    MODEL = "qwen3.5:4b"
    # Qwen 一次能讀的文字長度上限（token）。Ollama 預設只有 4096，超過會被「默默」截掉。
    # search_manual 回傳 3 段手冊原文，最長可能 3,600 token，加上規則、問題、其他工具結果會超過，
    # 被截掉的話 Qwen 就讀不到完整手冊內容，所以調高到 8192（跟 rag/ask.py 一樣）
    NUM_CTX = 8192
elif BACKEND == "remote":
    from openai import OpenAI
    MODEL = os.getenv("REMOTE_MODEL")
    if not (MODEL and os.getenv("REMOTE_BASE_URL") and os.getenv("REMOTE_API_KEY")):
        raise SystemExit("LLM_BACKEND=remote 需要 .env 裡有 REMOTE_BASE_URL、REMOTE_MODEL、REMOTE_API_KEY")
    _client = OpenAI(base_url=os.getenv("REMOTE_BASE_URL"), api_key=os.getenv("REMOTE_API_KEY"), timeout=120)
else:
    raise SystemExit(f"LLM_BACKEND 只能是 ollama 或 remote，目前是 {BACKEND!r}")


@dataclass
class ToolCall:
    """模型要求呼叫的一個工具"""
    id: str          # OpenAI 格式用來對應「哪個結果屬於哪次呼叫」；Ollama 沒有，自己編號
    name: str
    args: dict


@dataclass
class Reply:
    """模型的一次回覆：可能是最終回答（content），也可能是要求呼叫工具（tool_calls）"""
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def complete(messages: list[dict], tools: list[dict]) -> Reply:
    """把對話紀錄和工具說明交給模型，回傳模型的回覆"""
    if BACKEND == "ollama":
        response = ollama.chat(
            model=MODEL,
            messages=messages,
            tools=tools or None,         # 沒有工具（例如 rag/ask.py）就不傳
            think=False,                 # 關閉思考模式，回答比較快
            options={
                # 0：每次選機率最高的字，讓回答盡量穩定（GPU 計算仍可能有微小差異）
                "temperature": 0,
                "num_ctx": NUM_CTX,
            },
        )
        m = response.message
        calls = [
            ToolCall(id=f"call_{i}", name=c.function.name, args=dict(c.function.arguments or {}))
            for i, c in enumerate(m.tool_calls or [])
        ]
        return Reply(content=m.content or "", tool_calls=calls)

    # ===== 遠端：OpenAI 格式 =====
    # 沒有工具時不能傳空的 tools，OpenAI 格式會拒絕 []，所以只在有工具時才加上
    extra = {"tools": tools} if tools else {}
    response = _client.chat.completions.create(
        model=MODEL, messages=messages, temperature=0, **extra,
    )
    m = response.choices[0].message
    calls = []
    for c in m.tool_calls or []:
        # OpenAI 格式的工具參數是 JSON「字串」，要轉成 dict。
        # 模型偶爾會產生格式錯誤的 JSON，轉不了就當成沒有參數，交給工具函式自己報錯
        try:
            args = json.loads(c.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        calls.append(ToolCall(id=c.id, name=c.function.name, args=args))
    # 有些伺服器會把模型的思考過程用 <think>...</think> 包在回答裡，拿掉
    content = re.sub(r"<think>.*?</think>", "", m.content or "", flags=re.S).strip()
    return Reply(content=content, tool_calls=calls)


def assistant_message(reply: Reply) -> dict:
    """模型的回覆要放回對話紀錄，下一輪模型才知道自己剛剛要求了哪些工具"""
    if BACKEND == "ollama":
        return {
            "role": "assistant", "content": reply.content,
            "tool_calls": [{"function": {"name": c.name, "arguments": c.args}} for c in reply.tool_calls],
        }
    msg = {"role": "assistant", "content": reply.content}
    if reply.tool_calls:
        # OpenAI 格式：參數要轉回 JSON 字串，而且要附上 id
        msg["tool_calls"] = [
            {"id": c.id, "type": "function",
             "function": {"name": c.name, "arguments": json.dumps(c.args, ensure_ascii=False)}}
            for c in reply.tool_calls
        ]
    return msg


def tool_message(call: ToolCall, content: str) -> dict:
    """工具結果放回對話紀錄。兩種格式的差別在於怎麼標示「這是哪一次呼叫的結果」"""
    if BACKEND == "ollama":
        return {"role": "tool", "tool_name": call.name, "content": content}
    return {"role": "tool", "tool_call_id": call.id, "content": content}