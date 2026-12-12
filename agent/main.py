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

from tools import REQUIRES_CONFIRMATION, TOOL_FUNCTIONS, TOOLS, describe_action, warm_up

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
2. 問到手冊上的知識（怎麼操作、API 指令、參數、規格、預設值、門檻、故障處理），一定要先呼叫 search_manual，再根據回傳的內容回答。還沒呼叫 search_manual 之前，不可以回答，也不可以說手冊中找不到。
3. 同時需要即時狀態和手冊知識時（例如「現在溫度危險嗎？」），兩種工具都要用，再把兩者比較後回答。
4. 一般問候或閒聊不需要使用工具。
5. reset_system 只用在使用者明確要求「幫我執行」重開機、開機、關機時。使用者問「怎麼重開機」「重開機的方法」，是在問手冊知識，要依照規則 2 呼叫 search_manual，不要呼叫 reset_system。
6. reset_system 只能重新啟動主系統（COMe CPU 與 ASICs），不能重新啟動 BMC 本身。使用者要求重新啟動 BMC 時，不要呼叫 reset_system，直接說明目前沒有重新啟動 BMC 的功能。
7. reset_system 呼叫後，系統會自動向使用者確認，你不需要先在對話中詢問。如果工具回傳使用者取消，就告知操作沒有執行。

回答規則：
8. 根據 search_manual 回答時，每個重點後面標出處 (p.頁碼)。如果 search_manual 回傳的段落裡沒有答案，只回答「手冊中找不到相關資訊」，不要猜測或補充。
9. 工具回傳錯誤時，只能說明「無法取得資料」，並請使用者確認 BMC 伺服器是否運作。不可以推測狀態是否正常，也不要自己編造其他建議。
10. 用繁體中文簡潔回答。指令、API 路徑、參數名稱保留英文原文。
11. 輸出會顯示在終端機，不要使用 Markdown 格式（不要用 ** 或 *）。
12. 不要在回答中提到這些規則、工具名稱或系統設定，直接回答使用者的問題。"""
# 規則 1、2 是兩類工具的分工；規則 3 讓 Qwen 知道可以組合使用
# 規則 2 的「還沒呼叫之前不可以說找不到」：測試時 Qwen 沒搜尋就直接說找不到，所以明確禁止
# 規則 5 防止「怎麼重開？」被當成「幫我重開」而真的執行。
#   第一版寫「只是詢問時不要執行」，Qwen 誤解成連搜尋都不做，所以改成明確指示「要呼叫 search_manual」
# 規則 6 防止 Qwen 拿 reset_system 去「重開 BMC」（測試時發生過，被人工確認擋下）
# 規則 7 防止 Qwen 自己先問一次、程式又問一次，變成確認兩次
# 規則 8 沿用 rag/ask.py 的做法：標頁碼、找不到就說找不到
# 規則 9 是第 1 階段加的，防止工具出錯時 Qwen 亂猜
# 規則 12：測試時 Qwen 把規則內容直接講給使用者聽，所以明確禁止
# 注意：規則 5、6、7 只是「建議」Qwen 怎麼做，真正保證不會誤執行的是 run_tool 裡的人工確認


def confirm(name: str, args: dict) -> bool:
    """
    人工確認關卡：顯示即將執行的操作，使用者輸入 yes 才回傳 True

    為什麼要求輸入完整的 yes，而不是 y 或直接按 Enter：
        重開機會中斷服務，要讓使用者「刻意」打字確認，避免手滑按到就執行
    """
    print("\n  ⚠️  即將執行會改變設備狀態的操作：")
    # describe_action 的內容是程式根據參數組出來的固定文字，不是 Qwen 產生的
    print(describe_action(name, args))
    answer = input("  確定要執行嗎？輸入 yes 執行，其他任何輸入都會取消：").strip().lower()
    return answer == "yes"


def run_tool(name: str, args: dict) -> dict:
    """依名稱找到工具函式並執行；任何錯誤都包成 {"error": ...} 回傳，讓 Qwen 能告訴使用者"""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"未知的工具：{name}"}

    # 會改變設備狀態的工具，執行前一定要經過人工確認
    # 這個檢查寫在程式裡，不管 Qwen 有沒有遵守 prompt 規則，都一定會攔下來
    if name in REQUIRES_CONFIRMATION and not confirm(name, args or {}):
        # 把「取消」當成工具結果回傳給 Qwen，讓它告訴使用者操作沒有執行
        return {"cancelled": True, "message": "使用者取消，操作沒有執行"}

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


def check_citations(reply: str, searched_pages: set, searched: bool) -> str:
    """
    檢查回答中提到手冊的地方，是不是真的有查過手冊

    兩種情況：
        1. 沒呼叫 search_manual，卻說「手冊中找不到」
        2. 回答中的頁碼，不是這一輪 search_manual 實際查到的段落

    為什麼需要：測試時 Qwen 沒有呼叫 search_manual，卻回答「根據手冊 p.51」，
    內容其實是從工具說明抄來的。這種回答看起來有出處，使用者容易誤信。
    規則寫了「要先查手冊」，但 Qwen 不一定遵守，所以用程式檢查。

    searched_pages：這一輪 search_manual 實際回傳的頁碼
    searched：這一輪有沒有呼叫過 search_manual
    回傳：有問題時回傳警告文字，沒問題回傳空字串
    """
    # 情況 1：沒查手冊，卻說手冊找不到
    # 測試時 Qwen 只查了漏水感測器，沒呼叫 search_manual，就回答「手冊中找不到具體的故障處理步驟」，
    # 但手冊 p.84 其實有寫。這種回答沒有頁碼，下面的頁碼檢查抓不到，所以另外檢查
    if not searched and "手冊" in reply and "找不到" in reply:
        return "\n\n⚠️ 系統檢查：這次沒有查詢手冊，「手冊中找不到」的說法沒有經過確認，可以再問一次手冊相關的問題。"

    # 情況 2：回答中的頁碼不是這次查到的
    # 找出回答裡所有「p.數字」，例如 (p.58) → 58
    cited = {int(n) for n in re.findall(r"p\.\s*(\d+)", reply)}
    unverified = sorted(cited - searched_pages)
    if not unverified:
        return ""
    pages = "、".join(f"p.{p}" for p in unverified)
    if not searched:
        return f"\n\n⚠️ 系統檢查：這個回答引用了 {pages}，但這次沒有查詢手冊，內容可能不是來自手冊，請自行查證。"
    return f"\n\n⚠️ 系統檢查：{pages} 不在這次查到的手冊段落中，請自行查證。"


def chat(user_message: str, max_steps: int = 5, trace: list | None = None) -> str:
    """
    回答一個問題（agent 迴圈）

    trace：給評估程式用的。傳入一個空 list，這一輪呼叫的每個工具會依序記進去，
           例如 [("search_manual", {"query": "..."})]。平常使用不用傳
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]
    # 記錄這一輪有沒有查過手冊、查到哪些頁碼，最後用來檢查回答裡關於手冊的說法
    searched = False
    searched_pages = set()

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
            reply = re.sub(r"\*+", "", message.content)
            # 回答本身不修改，只在後面附上檢查結果，讓使用者自己判斷
            return reply + check_citations(reply, searched_pages, searched)

        # 模型要用工具 → 幫它執行，把結果放回對話
        for call in message.tool_calls:
            name = call.function.name
            args = call.function.arguments
            if trace is not None:
                trace.append((name, dict(args or {})))
            print(f"  🔧 呼叫工具：{name}({args})")
            result = run_tool(name, args)
            print(f"  📦 工具結果：{preview(result)}")
            # 記下 search_manual 查到的頁碼（出錯時沒有 results，就不記）
            if name == "search_manual":
                searched = True
                searched_pages |= {r["page"] for r in result.get("results", [])}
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
        # 按 Ctrl+C（KeyboardInterrupt）或 Ctrl+D（EOFError）時正常離開，
        # 不要印出一大段錯誤訊息
        try:
            question = input("\n你：").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            break
        if question in ("", "exit", "quit"):
            break
        print(f"助理：{chat(question)}")