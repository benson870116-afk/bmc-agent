"""
ask.py：RAG 問答。搜尋手冊 → 交給 Qwen → 根據手冊內容回答並標出頁碼

整體流程：
    使用者問題
        ↓ 1. retrieve.py 的 search()：找出最相關的 3 段手冊（完整原文 + 頁碼）
        ↓ 2. 把 3 段整理成「參考資料」，跟問題一起交給 Qwen
        ↓ 3. Qwen 只根據參考資料回答，每個重點標出 (p.頁碼)；資料裡沒有就說找不到
        ↓ 4. 檢查 Qwen 引用的頁碼，是不是真的在交給它的 3 段裡面
    回答 + 出處

為什麼「找不到」交給 Qwen 判斷，而不是用分數門檻：
    基準測試發現，Wi-Fi 問題（手冊沒有）分數 0.501，比溫度問題（手冊有）的 0.479 還高，
    分數門檻無法區分。所以改成讓 Qwen 讀過內容後，判斷裡面有沒有答案。
    詳見 docs/experiments.md 的「基準測試」。

這是第 2 階段做的獨立版本，用來單獨測試 RAG（不經過 agent、不選工具，每題一定先查手冊）。
第 3 階段已經把搜尋包成 search_manual 工具接進 agent/main.py。

呼叫模型用的是 agent/llm.py，跟 agent 共用同一套設定，所以也能切換本機／遠端：
    python rag/ask.py                                   → 本機 Ollama，跑內建的測試問題
    python rag/ask.py "溫度超過多少算危險？"               → 問你輸入的問題
    LLM_BACKEND=remote python rag/ask.py                → 改用遠端模型（設定放在 .env）
"""

import re
import sys
from pathlib import Path

# 讓這個檔案能匯入 agent/llm.py（呼叫模型的共用程式）
# Path(__file__).resolve().parent.parent 是專案根目錄，底下的 agent/ 加進匯入的搜尋路徑
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
from llm import MODEL, complete  # noqa: E402  （要放在加路徑之後）

# 匯入同一個資料夾的 retrieve.py
# 兩種執行方式的匯入路徑不同，所以兩種都試：
#   python rag/ask.py   → Python 從 rag/ 資料夾找檔案，要寫 from retrieve
#   從 main.py 匯入      → Python 從專案根目錄找檔案，要寫 from rag.retrieve
try:
    from rag.retrieve import search
except ModuleNotFoundError:
    from retrieve import search

# ===== 設定 =====
# 模型名稱、temperature、num_ctx（Qwen 能讀的長度上限）都在 agent/llm.py 統一設定，
# 這裡不另外寫，避免兩個地方設定不一致

# 交給 Qwen 幾段手冊。跟 agent 的 search_manual 一樣用 3 段
TOP_K = 3

# Qwen 找不到答案時要說的固定句子。
# 固定成同一句，程式才能判斷「這題 Qwen 說找不到」，第 4 階段評估時要用
NOT_FOUND = "手冊中找不到相關資訊"

# 給 Qwen 的規則。每條規則都對應一個要防止的問題
SYSTEM_PROMPT = f"""你是 NVIDIA GB200 交換器 BMC 的操作助理，負責根據使用手冊回答問題。

規則：
1. 只能根據「參考資料」的內容回答，不可以使用你自己原本知道的知識。
2. 每個重點後面都要標出處，格式是 (p.頁碼)，頁碼要跟參考資料標示的一樣。
3. 如果參考資料裡沒有答案，只回答「{NOT_FOUND}」，不要猜測，也不要補充其他內容。
4. 用繁體中文回答。指令、API 路徑、參數名稱保留英文原文，不要翻譯。
5. 回答簡潔，直接回答問題。不要使用 Markdown 符號（例如 ** 或 #）。"""
# 規則 1：防止 Qwen 用自己的知識亂答（幻覺），RAG 的重點就是答案要有依據
# 規則 2：讓使用者能回去查手冊確認，也讓程式能檢查引用對不對
# 規則 3：取代分數門檻，由 Qwen 判斷有沒有答案
# 規則 4：curl 指令、reset_type 這類參數翻成中文就不能用了
# 規則 5：終端機不會顯示 Markdown 格式，** 會直接印出來，跟 main.py 的規則一樣


def build_context(hits):
    """
    把搜尋到的段落整理成交給 Qwen 的「參考資料」

    每段前面標上編號和出處，例如：
        [參考資料 1] 出處：p.58 Show Temperature Sensor Information
        （完整原文）
    Qwen 回答時就能照著標出 (p.58)
    """
    parts = []
    for i, hit in enumerate(hits, start=1):
        parts.append(f"[參考資料 {i}] 出處：p.{hit['page']} {hit['title']}\n{hit['text']}")
    # 段落之間空兩行，讓 Qwen 比較容易分辨是不同段落
    return "\n\n\n".join(parts)


def check_citations(reply, hits):
    """
    檢查 Qwen 引用的頁碼，是不是都在交給它的段落裡

    回傳：引用了、但不在參考資料裡的頁碼（list）。空的代表全部正確
    例如交給它 p.58、p.41、p.95，它卻寫了 (p.60)，就代表它在編造出處
    """
    # 找出回答裡所有「p.數字」，例如 (p.58) → 58
    cited = {int(n) for n in re.findall(r"p\.\s*(\d+)", reply)}
    given = {hit["page"] for hit in hits}
    return sorted(cited - given)


def ask(question, k=TOP_K):
    """
    RAG 問答主函式

    回傳：(回答文字, 搜尋到的段落 list)
    段落也一起回傳，讓呼叫的程式可以顯示出處或做檢查
    """
    hits = search(question, k)
    context = build_context(hits)

    # 參考資料放在問題前面：先讀資料、再看問題，是 RAG 常見的排法
    user_message = f"參考資料：\n\n{context}\n\n\n問題：{question}"

    # 呼叫模型（本機或遠端由 agent/llm.py 決定）。這裡不給工具（tools 是空的），
    # 因為 ask.py 一定先查手冊，模型只需要根據參考資料回答
    message = complete(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        tools=[],
    )
    # 跟 main.py 一樣，移除 Qwen 偶爾還是會加的 ** 粗體符號
    reply = re.sub(r"\*+", "", message.content).strip()
    return reply, hits


def show(question):
    """印出問題、回答、交給 Qwen 的段落，以及引用檢查結果"""
    print(f"\n{'=' * 60}")
    print(f"問題：{question}")
    reply, hits = ask(question)
    print(f"\n回答：\n{reply}")

    print("\n交給 Qwen 的參考資料：")
    for hit in hits:
        print(f"  [{hit['score']:.3f}] p.{hit['page']} {hit['title']}")

    if NOT_FOUND in reply:
        print("  → Qwen 判斷：手冊中找不到")
    else:
        wrong = check_citations(reply, hits)
        if wrong:
            print(f"  ⚠️ 引用了參考資料裡沒有的頁碼：{wrong}")
        else:
            print("  ✅ 引用的頁碼都在參考資料裡")


# 內建測試問題：跟 retrieve.py 的基準測試一樣，方便對照
# 前 6 題手冊有答案（其中「韌體更新失敗」搜尋時沒找到正確段落，看 Qwen 會怎麼回答）
# 後 2 題手冊沒有答案，Qwen 應該回答找不到
TEST_QUESTIONS = [
    "BMC 的預設密碼是什麼？",
    "溫度超過多少算危險？",
    "韌體更新失敗要怎麼處理？",
    "偵測到漏水該怎麼辦？",
    "怎麼重新啟動 BMC？",
    "怎麼查看韌體版本？",
    "今天台北天氣如何？",
    "怎麼設定 Wi-Fi 密碼？",
]


if __name__ == "__main__":
    print(f"使用模型：{MODEL}")
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        for q in TEST_QUESTIONS:
            show(q)