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


def load_eval_set() -> list[dict]:
    with open(EVAL_SET, encoding="utf-8") as f:
        return json.load(f)


# ===== 檢索評估 =====

def eval_retrieval(items: list[dict]) -> dict:
    """
    只評估「有正確頁碼」的題目：搜尋前 3 段，看正確頁碼排第幾

    Hit@1：第 1 名就是正確頁碼的比例
    Hit@3：前 3 名裡有正確頁碼的比例（agent 實際拿到的就是這 3 段）
    MRR  ：正確頁碼排第 1 得 1 分、第 2 得 1/2、第 3 得 1/3、沒找到得 0，取平均
    有些題目有多個可接受的頁碼（例如 p.14 和 p.12 都能查韌體版本），排最前面的那個算數
    """
    from rag.retrieve import search

    rows = []
    for q in items:
        if not q["pages"]:
            continue
        hits = search(q["question"], k=3)
        got = [h["page"] for h in hits]
        rank = next((i + 1 for i, p in enumerate(got) if p in q["pages"]), None)
        rows.append({"id": q["id"], "question": q["question"], "expected": q["pages"],
                     "got": got, "rank": rank})

    n = len(rows)
    summary = {
        "題數": n,
        "Hit@1": sum(r["rank"] == 1 for r in rows) / n,
        "Hit@3": sum(r["rank"] is not None for r in rows) / n,
        "MRR": sum(1 / r["rank"] for r in rows if r["rank"]) / n,
    }

    print(f"\n{'=' * 70}\n檢索評估（{n} 題）\n{'=' * 70}")
    for r in rows:
        mark = "✅" if r["rank"] == 1 else ("🟡" if r["rank"] else "❌")
        rank = f"第 {r['rank']} 名" if r["rank"] else "沒進前 3"
        print(f"  {mark} {r['id']} {r['question'][:22]:<22} 正確 p.{r['expected']}  {rank:<6} 實際 {r['got']}")
    print(f"\n  Hit@1 {summary['Hit@1']:.0%}　Hit@3 {summary['Hit@3']:.0%}　MRR {summary['MRR']:.2f}")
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
    args = parser.parse_args()
    if not (args.retrieval or args.agent):
        parser.error("請指定 --retrieval 或 --agent（可以兩個都加）")

    items = load_eval_set()
    if args.only:
        wanted = set(args.only.split(","))
        items = [q for q in items if q["id"] in wanted]

    results = {}
    if args.retrieval:
        results["retrieval"] = eval_retrieval(items)
    if args.agent:
        results["agent"] = eval_agent(items, args.runs)
        label = results["agent"]["summary"]["模型"]
    else:
        label = "retrieval"
    print(f"\n結果已存到 {save(results, label).relative_to(PROJECT_ROOT)}")
