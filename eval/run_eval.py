"""
run_eval.py：用評估集（eval/eval_set.json）自動評估 RAG 檢索和 agent

兩種評估：
    檢索評估（--retrieval）：只測 rag/retrieve.py 能不能找到正確段落，不用 Qwen，幾秒就跑完
        指標：Hit@1、Hit@3、MRR（跟 docs/experiments.md 的基準測試同一套）
    agent 評估（--agent）：讓 agent 實際回答每一題，檢查三件事
        1. 工具選得對不對：該用的工具都有用，不該用的沒用
        2. 回答裡有沒有答案關鍵字（例如溫度危險門檻要出現 108）
        3. 有沒有觸發引用檢查的警告（沒查手冊卻引用頁碼、沒查手冊卻說找不到）

執行方式（在專案根目錄）：
    python eval/run_eval.py --retrieval
    python eval/run_eval.py --retrieval --depth 20  ← 多算 Hit@5、10、20，看沒找到的題目排第幾名
    python eval/run_eval.py --retrieval --verbose   ← 印出每一題的結果（預設只印需要注意的題目）
    python eval/run_eval.py --agent               ← 要先開 Ollama 和 mock BMC
    python eval/run_eval.py --agent --runs 3      ← 每題跑 3 次，看結果穩不穩定

agent 評估前，mock BMC 要用固定的漏水狀態啟動，結果才能比較：
    MOCK_LEAK=leakage3 uvicorn mock_bmc.server:app

結果會存成 eval/results/時間_模型.json，之後比較不同版本、不同模型時使用
"""

import argparse
import contextlib
import io
import json
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# agent/main.py 用 from tools import ... 匯入，所以要把 agent/ 加進搜尋路徑；
# 專案根目錄則是為了 from rag.retrieve import search
sys.path.insert(0, str(PROJECT_ROOT / "agent"))
sys.path.insert(0, str(PROJECT_ROOT))

EVAL_SET = PROJECT_ROOT / "eval" / "eval_set.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"
WARNING_MARK = "⚠️ 系統檢查"     # main.py 引用檢查的警告開頭


# ===== 終端機排版用：讓中英文混合的表格對齊 =====
# 終端機裡，中文字和全形符號佔 2 格寬，英文和數字佔 1 格。
# Python 的 f"{text:<22}" 是用「字數」補空白，不管寬度，所以中文一多，後面的欄位就會歪掉。
# 下面兩個函式改用「實際顯示寬度」來計算

def width(text: str) -> int:
    """算出文字在終端機佔幾格：全形（W、F）算 2 格，其他算 1 格"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text: str, w: int) -> str:
    """在文字後面補空白，補到剛好佔 w 格寬（太長就不補）"""
    return text + " " * max(w - width(text), 0)


def cut(text: str, w: int) -> str:
    """文字太長時截斷，讓它最多佔 w 格寬，截掉的部分用 … 表示"""
    if width(text) <= w:
        return text
    out = ""
    for ch in text:
        if width(out + ch) > w - 1:      # 留 1 格給 …
            break
        out += ch
    return out + "…"


def load_eval_set() -> list[dict]:
    with open(EVAL_SET, encoding="utf-8") as f:
        return json.load(f)


# ===== 檢索評估 =====

# agent 實際拿到的段數（tools.py 的 search_manual 回傳 3 段）。
# Hit@3、MRR 都以這個數字為準，所以加了 --depth 之後，這兩個數字還是跟之前一樣，可以直接比較
AGENT_K = 3

# --depth 大於 3 時，要額外算哪些 k 的 Hit@k（畫 Hit@k 曲線用）
CURVE_KS = [1, 3, 5, 10, 20]


def eval_retrieval(items: list[dict], depth: int = AGENT_K, verbose: bool = False) -> dict:
    """
    只評估「有正確頁碼」的題目：搜尋前 depth 段，看正確頁碼排第幾

    Hit@1：第 1 名就是正確頁碼的比例
    Hit@3：前 3 名裡有正確頁碼的比例（agent 實際拿到的就是這 3 段）
    MRR  ：正確頁碼排第 1 得 1 分、第 2 得 1/2、第 3 得 1/3、沒進前 3 得 0，取平均
           （只算前 3 名，因為 agent 看不到第 4 名以後的段落）
    有些題目有多個可接受的頁碼（例如 p.14 和 p.12 都能查韌體版本），排最前面的那個算數

    depth（--depth）：預設 3，跟原本一樣。設成 20 時會多抓到前 20 段，用來：
        1. 算 Hit@5、Hit@10、Hit@20，看「多給 agent 幾段」能多找到幾題
        2. 看前 3 名沒找到的題目，正確頁碼其實排第幾名
           → 在前 depth 名內：加 reranker 有機會把它排上來
           → 連前 depth 名都沒有：reranker 救不了，要改切段或 embedding

    verbose（--verbose）：額外印出每一題的結果，用來交叉比對、找規律
        沒加時只印「需要注意的題目」；不管有沒有加，全部題目的細節都會存進結果檔
    """
    from rag.retrieve import search

    # 至少要抓 3 段，Hit@3 和 MRR 才算得出來
    depth = max(depth, AGENT_K)

    rows = []
    for q in items:
        if not q["pages"]:
            continue
        hits = search(q["question"], k=depth)
        # rank：正確頁碼在前 depth 名裡排第幾（從 1 開始算），沒找到就是 None
        rank = next((i + 1 for i, h in enumerate(hits) if h["page"] in q["pages"]), None)
        rows.append({
            "id": q["id"], "question": q["question"], "expected": q["pages"],
            # 正確段落的標題：有找到才知道（錯誤分析時用來對照 agent 拿到的段落）
            "expected_title": hits[rank - 1]["title"] if rank else None,
            "rank": rank,
            # agent 實際拿到的前 3 段：頁碼 + 標題。只有頁碼看不出 agent 拿到的是什麼內容
            "got": [{"page": h["page"], "title": h["title"]} for h in hits[:AGENT_K]],
        })

    n = len(rows)
    # in_top(r, k)：這題的正確頁碼有沒有出現在前 k 名
    in_top = lambda r, k: r["rank"] is not None and r["rank"] <= k
    summary = {
        "題數": n,
        "Hit@1": sum(in_top(r, 1) for r in rows) / n,
        "Hit@3": sum(in_top(r, AGENT_K) for r in rows) / n,
        # 只有排在前 3 名的才得分，跟加 --depth 之前的算法一樣
        "MRR": sum(1 / r["rank"] for r in rows if in_top(r, AGENT_K)) / n,
    }
    # 有加 --depth 才算 Hit@k 曲線；k 不能超過實際抓的段數，不然結果沒有意義
    curve_ks = [k for k in CURVE_KS if k <= depth] if depth > AGENT_K else []
    if curve_ks:
        summary["Hit@k 曲線"] = {f"Hit@{k}": sum(in_top(r, k) for r in rows) / n for k in curve_ks}

    # rank_text(r)：把名次寫成文字，沒找到時說清楚是在前幾名裡沒找到
    rank_text = lambda r: f"排第 {r['rank']} 名" if r["rank"] else f"前 {depth} 名都沒有"

    def show_question(r, with_verdict):
        """印出一題的細節：正確答案、agent 拿到的 3 段，需要時加上判斷"""
        title = f" {r['expected_title']}" if r["expected_title"] else ""
        # 可接受的頁碼可能不只一個，例如 [14, 12] 印成「p.14 或 p.12」
        pages = " 或 ".join(f"p.{p}" for p in r["expected"])
        print(f"\n  {r['id']} {r['question']}")
        print(f"      正確答案：{pages}{title}　→ {rank_text(r)}")
        print("      agent 拿到：")
        for i, g in enumerate(r["got"], start=1):
            # 拿到的那段就是正確答案時，標出來，比較容易對照
            mark = "　← 正確答案" if g["page"] in r["expected"] else ""
            print(f"        {i}. p.{g['page']:<3} {g['title']}{mark}")
        if with_verdict:
            if depth <= AGENT_K:
                # 只搜前 3 段時，不知道正確答案是排第 4 名還是根本找不到，所以沒辦法判斷
                print("      判斷：加 --depth 20 才知道正確答案實際排第幾名、reranker 救不救得了")
            elif r["rank"] is None:
                print(f"      判斷：連前 {depth} 名都沒有，reranker 救不了，要改切段或 embedding")
            else:
                print(f"      判斷：在前 {depth} 名內，reranker 有機會排上來")

    print(f"\n{'=' * 70}\n檢索評估（{n} 題）　agent 實際拿到前 {AGENT_K} 段\n{'=' * 70}")
    print(f"  Hit@1 {summary['Hit@1']:.0%}　Hit@3 {summary['Hit@3']:.0%}　MRR {summary['MRR']:.2f}")

    if curve_ks:
        print("\nHit@k 曲線（如果多給 agent 幾段，能找到幾題）")
        for k in curve_ks:
            hit = sum(in_top(r, k) for r in rows)
            note = "  ← agent 目前用的" if k == AGENT_K else ""
            label = f"前 {k} 段"
            print(f"  {label:<6} {hit / n:>4.0%}（{hit}/{n}）{note}")

    # 需要注意的題目分兩組：
    #   missed：正確段落沒進前 3 名，agent 根本拿不到 → 一定會影響回答
    #   weak  ：有進前 3 名但不是第 1 名 → 目前答得出來，但稍微變動就可能掉出前 3 名
    missed = [r for r in rows if not in_top(r, AGENT_K)]
    weak = [r for r in rows if in_top(r, AGENT_K) and not in_top(r, 1)]

    print(f"\nagent 拿不到正確段落的題目（{len(missed)} 題）")
    for r in missed:
        show_question(r, with_verdict=True)
    if not missed:
        print("  沒有")

    print(f"\n拿得到，但不是排第 1 名的題目（{len(weak)} 題，稍微變動就可能掉出前 {AGENT_K} 名）")
    for r in weak:
        show_question(r, with_verdict=False)
    if not weak:
        print("  沒有")

    if verbose:
        print("\n全部題目（--verbose）")
        for r in rows:
            show_question(r, with_verdict=False)
    return {"summary": summary, "rows": rows}


# ===== agent 評估 =====

def check_answer(reply: str, keyword_groups: list[list[str]]) -> bool:
    """每一組關鍵字都至少要出現一個（不分大小寫）。例如 [["PowerCycle"], ["ForceOff"]] 兩個都要有"""
    low = reply.lower()
    return all(any(k.lower() in low for k in group) for group in keyword_groups)


def check_tools(called: list[str], q: dict) -> bool:
    """該用的工具都有用、不該用的沒用；no_tools 的題目（閒聊）不能用任何工具"""
    if q.get("no_tools"):
        return not called
    if any(t in called for t in q.get("forbidden_tools", [])):
        return False
    return all(t in called for t in q["expected_tools"])


def run_one(main_module, q: dict) -> dict:
    """讓 agent 回答一題，記錄呼叫的工具、回答、花費時間"""
    trace = []
    start = time.time()
    # main.py 會把工具呼叫印在終端機，評估時先收起來，讓結果表比較好讀
    with contextlib.redirect_stdout(io.StringIO()):
        reply = main_module.chat(q["question"], trace=trace)
    called = [name for name, _ in trace]
    return {
        "reply": reply,
        "tools": called,
        "queries": [args.get("query") for name, args in trace if name == "search_manual"],
        "tool_ok": check_tools(called, q),
        "answer_ok": check_answer(reply, q["answer_keywords"]),
        "warning": WARNING_MARK in reply,
        "seconds": round(time.time() - start, 1),
    }


def eval_agent(items: list[dict], runs: int) -> dict:
    import main

    # 人工確認：評估時沒有人可以輸入，一律回答「取消」。
    # 這樣 a01（幫我把主系統重開）可以測到「agent 有沒有要求重開」，但絕對不會真的送出重開機
    main.confirm = lambda name, args: False
    main.warm_up()

    rows = []
    print(f"\n{'=' * 70}\nagent 評估（{len(items)} 題 × {runs} 次，模型 {main.MODEL}）\n{'=' * 70}")
    for q in items:
        attempts = [run_one(main, q) for _ in range(runs)]
        row = {
            "id": q["id"], "category": q["category"], "question": q["question"],
            "expected_tools": q["expected_tools"],
            "tool_pass": sum(a["tool_ok"] for a in attempts),
            "answer_pass": sum(a["answer_ok"] for a in attempts),
            "warnings": sum(a["warning"] for a in attempts),
            # 每次呼叫的工具組合都一樣，才算穩定
            "consistent": len({tuple(a["tools"]) for a in attempts}) == 1,
            "attempts": attempts,
        }
        rows.append(row)
        t = "✅" if row["tool_pass"] == runs else ("🟡" if row["tool_pass"] else "❌")
        a = "✅" if row["answer_pass"] == runs else ("🟡" if row["answer_pass"] else "❌")
        w = f" ⚠️×{row['warnings']}" if row["warnings"] else ""
        print(f"  {q['id']} 工具{t} 答案{a}{w}  {q['question'][:24]:<24} 實際工具 {attempts[0]['tools']}")

    total = len(rows) * runs
    summary = {
        "題數": len(rows), "每題次數": runs, "模型": main.MODEL,
        "工具選擇正確率": sum(r["tool_pass"] for r in rows) / total,
        "答案關鍵字命中率": sum(r["answer_pass"] for r in rows) / total,
        "觸發警告次數": sum(r["warnings"] for r in rows),
        "行為一致的題目": f"{sum(r['consistent'] for r in rows)}/{len(rows)}",
        "平均每題秒數": round(sum(a["seconds"] for r in rows for a in r["attempts"]) / total, 1),
    }
    # 依類別統計，看是哪一類比較弱
    by_cat = {}
    for r in rows:
        c = by_cat.setdefault(r["category"], {"tool": 0, "answer": 0, "n": 0})
        c["tool"] += r["tool_pass"]
        c["answer"] += r["answer_pass"]
        c["n"] += runs
    summary["各類別"] = {k: f"工具 {v['tool'] / v['n']:.0%}、答案 {v['answer'] / v['n']:.0%}" for k, v in by_cat.items()}

    print(f"\n  工具選擇正確率 {summary['工具選擇正確率']:.0%}　答案關鍵字命中率 {summary['答案關鍵字命中率']:.0%}"
          f"　警告 {summary['觸發警告次數']} 次　行為一致 {summary['行為一致的題目']}　平均 {summary['平均每題秒數']} 秒/題")
    for k, v in summary["各類別"].items():
        print(f"    {k}：{v}")
    return {"summary": summary, "rows": rows}


def save(results: dict, label: str) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.-]", "_", label)          # 模型名稱裡的 : 不能當檔名
    path = RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M}_{safe}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="評估 RAG 檢索與 agent")
    parser.add_argument("--retrieval", action="store_true", help="檢索評估（不用 Qwen）")
    parser.add_argument("--agent", action="store_true", help="agent 評估（要開 Ollama 和 mock BMC）")
    parser.add_argument("--runs", type=int, default=1, help="agent 評估每題跑幾次")
    parser.add_argument("--only", help="只跑某些題，用逗號分隔 id，例如 m01,c03")
    # 預設 3：跟 agent 實際拿到的段數一樣。設成 20 會多算 Hit@5、10、20，並列出沒找到的題目排第幾名
    parser.add_argument("--depth", type=int, default=AGENT_K,
                        help="檢索評估搜尋前幾段，例如 20（預設 3）")
    # 預設只印需要注意的題目；加了這個會印出每一題，方便交叉比對
    parser.add_argument("--verbose", action="store_true", help="檢索評估印出每一題的結果")
    args = parser.parse_args()
    if not (args.retrieval or args.agent):
        parser.error("請指定 --retrieval 或 --agent（可以兩個都加）")

    items = load_eval_set()
    if args.only:
        wanted = set(args.only.split(","))
        items = [q for q in items if q["id"] in wanted]

    results = {}
    if args.retrieval:
        results["retrieval"] = eval_retrieval(items, args.depth, args.verbose)
    if args.agent:
        results["agent"] = eval_agent(items, args.runs)
        label = results["agent"]["summary"]["模型"]
    else:
        label = "retrieval"
    print(f"\n結果已存到 {save(results, label).relative_to(PROJECT_ROOT)}")