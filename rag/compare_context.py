"""比較：embedding 時「不加上下文」vs「加上下文」，哪一種比較容易找到正確段落"""
import json
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-m3"  # 多語言 embedding 模型：中文問題也能對應到英文段落
# 專案根目錄：用「這個檔案的位置」往上一層算出來（rag/ 的上一層）。
# 這樣不管從哪個資料夾執行都找得到 data/；寫成 Path("data/...") 的話，只有在專案根目錄執行才找得到
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHUNKS = json.loads((PROJECT_ROOT / "data" / "chunks.json").read_text(encoding="utf-8"))

# 評估集：問題 → 正確答案所在的段落標題（可以有多個）
QUESTIONS = [
    ("預設的 root 密碼是什麼？", ["Overview / Getting Started (p.9)"]),
    ("怎麼修改 BMC 使用者的密碼？", ["Change BMC User Password"]),
    ("怎麼查 BMC 的溫度？", ["Show Temperature Sensor Information"]),
    ("漏水感測器的狀態怎麼看？", ["Leakage Sensor Status"]),
    ("偵測到漏水時應該怎麼處理？", ["Register to Leakage Events"]),
    ("怎麼把交換器重開機？", ["Apply Reset"]),
    ("怎麼恢復原廠設定並刪除所有 log？", ["Factory Reset (Configuration & Logs)"]),
    ("BIOS 韌體要怎麼更新？", ["Update Firmware", "Filter Next Update Firmware End Components"]),
    ("怎麼產生除錯用的 log 檔？", ["Generate Debug Information"]),
    ("怎麼把 log 傳到遠端的 syslog 伺服器？", ["Configure Rsyslog Client"]),
    ("怎麼看目前的韌體版本？", ["Show Firmware Version & Health"]),
    ("BMC 有哪些網路介面？", ["Show Network Interface List"]),
]


def rank_of(question_vec: np.ndarray, chunk_vecs: np.ndarray, answers: list[str]) -> int:
    """回傳第一個正確段落排在第幾名（1 = 第一名）"""
    order = np.argsort(-(chunk_vecs @ question_vec))
    titles = [CHUNKS[i]["title"] for i in order]
    return min(titles.index(a) + 1 for a in answers)


def summarize(ranks: list[int]) -> str:
    hit1 = sum(r == 1 for r in ranks) / len(ranks)
    hit3 = sum(r <= 3 for r in ranks) / len(ranks)
    mrr = sum(1 / r for r in ranks) / len(ranks)
    return f"命中第 1 名 {hit1:.0%}　前 3 名內 {hit3:.0%}　MRR {mrr:.2f}"


if __name__ == "__main__":
    print(f"載入模型 {MODEL_NAME}（第一次會下載約 2GB）...")
    model = SentenceTransformer(MODEL_NAME)
    encode = lambda texts: model.encode(texts, normalize_embeddings=True)

    plain = encode([c["embed_text"] for c in CHUNKS])                              # 改動前
    with_ctx = encode([c["context"] + "\n" + c["embed_text"] for c in CHUNKS])     # 改動後
    q_vecs = encode([q for q, _ in QUESTIONS])

    print(f"\n{'問題':<26}{'改動前排名':>8}{'改動後排名':>8}")
    before, after = [], []
    for (question, answers), q in zip(QUESTIONS, q_vecs):
        b, a = rank_of(q, plain, answers), rank_of(q, with_ctx, answers)
        before.append(b)
        after.append(a)
        trend = "↑" if a < b else ("↓" if a > b else " ")
        print(f"{question:<26}{b:>8}{a:>8}  {trend}")

    print(f"\n改動前：{summarize(before)}")
    print(f"改動後：{summarize(after)}")