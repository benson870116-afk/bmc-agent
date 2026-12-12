"""第 2-1 步：讀取 BMC 手冊 PDF → 清洗 → 切段 → 存成 data/chunks.json"""
import json
import re
import unicodedata
from pathlib import Path

import pymupdf

PDF_PATH = Path("data/manual.pdf")
OUT_PATH = Path("data/chunks.json")
FOOTER = re.compile(r"NVIDIA Switch BMC User Manual v88\.0002\.0931\s*\d*")


# ---------- 1. 讀取與清洗 ----------
def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)  # ﬁ 連字 → fi、全形/半形等變體統一
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # 移除零寬字元等隱形字元
    return FOOTER.sub("", text)  # 移除每頁的頁尾


def read_pages(path: Path) -> list[tuple[int, str]]:
    doc = pymupdf.open(path)
    return [(i + 1, clean(page.get_text(sort=True))) for i, page in enumerate(doc)]


# ---------- 2. 切段 ----------
# 沒有接 Redfish API、但內容自成一節的標題，直接列出來
EXTRA_HEADINGS = {"Register to Leakage Events"}


def is_heading(lines: list[tuple[int, str]], i: int) -> bool:
    """標題的特徵：短、大寫開頭，而且後面幾行內一定接著 'Redfish API' 或 curl 指令"""
    s = lines[i][1].strip()
    if s in EXTRA_HEADINGS:
        return True
    if not s or len(s) > 70 or not s[0].isupper() or s.endswith((".", ",", ":")):
        return False
    # 手冊表格的欄位名稱（Description、History…）不是標題
    FIELDS = ("See ", "curl", "Redfish", "Description", "Syntax", "Default", "History", "Response",
              "Related", "Notes", "Commands", "{", '"')
    if len(s.split()) < 2 or s.startswith(FIELDS):
        return False
    following = " ".join(text for _, text in lines[i + 1:i + 5]).lstrip()
    if following.startswith(("Redfish API", "curl")):
        return True
    # 標題和 Redfish API 之間夾了 Warning 框（例如 Update Firmware）：往下多看幾行
    # 注意：不能用 "Note"，否則每個指令的 "Notes" 欄位都會造成誤判
    if re.match(r"Warning\b", following):
        return "Redfish API" in " ".join(text for _, text in lines[i + 1:i + 16])
    return False


def shorten_json(body: str) -> str:
    """回應範例的 JSON 很長：只留開頭 300 字，但後面的 Related Commands / Notes 要保留"""
    h = body.find("History")
    j = body.find("{", h) if h != -1 else -1  # 從 History 之後找，避免誤抓 curl 裡的 -d '{...}'
    related = [m.start() for m in re.finditer(r"\bRelated\b", body)]
    if j != -1 and related and related[-1] > j:
        return body[:j + 300] + " ...(JSON 省略)... " + body[related[-1]:]
    return body


# ---------- 3. 上下文（簡化版 Contextual Retrieval）----------
DOC_NAME = "NVIDIA GB200 交換器 BMC 使用手冊（NVIDIA Switch BMC User Manual）"

# 手冊的大章節與起始頁（PDF 頁碼），每段依頁數歸屬到最近的章節
SECTIONS = [
    (3, "Overview"), (9, "Getting Started"), (12, "Firmware Management"), (23, "Chassis"),
    (27, "Certificate Service"), (31, "Session Service"), (34, "User Management"),
    (39, "Attestation"), (51, "Power Management"), (52, "Network Interfaces"), (55, "EEPROM"),
    (58, "Temperature Sensor"), (59, "Service Identification"), (64, "Debug Information"),
    (69, "Debug Token"), (84, "Leakage Sensor"), (87, "Factory Reset"), (90, "Rsyslog"),
]


def section_of(page: int) -> str:
    return [name for start, name in SECTIONS if start <= page][-1]


def add_context(chunk: dict) -> dict:
    """在每段前面加上「文件 > 章節 > 標題（頁數）」，讓段落脫離原文後仍知道自己在講什麼"""
    chunk["section"] = section_of(chunk["page"])
    page = "" if "(p." in chunk["title"] else f"（p.{chunk['page']}）"  # 前言段的標題已含頁數
    chunk["context"] = f"{DOC_NAME} > {chunk['section']} > {chunk['title']}{page}"
    return chunk


def build_chunks(pages: list[tuple[int, str]]) -> list[dict]:
    chunks = []

    # 前言（第 3–11 頁）沒有指令結構：一頁一段
    for page, text in pages[2:11]:
        chunks.append({"title": f"Overview / Getting Started (p.{page})", "page": page,
                       "text": " ".join(text.split())})

    # 指令章節（第 12–99 頁）：一個指令一段
    lines = [(page, line.rstrip()) for page, text in pages[11:99] for line in text.splitlines()]
    starts = [i for i in range(len(lines)) if is_heading(lines, i)]
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        body = " ".join(" ".join(text for _, text in lines[start:end]).split())
        chunks.append({"title": lines[start][1].strip(), "page": lines[start][0],
                       "text": shorten_json(body)[:2500]})
    return [add_context(c) for c in chunks]


# ---------- 4. 檢查：這些關鍵資訊一定要出現在某一段裡 ----------
MUST_CONTAIN = {
    "預設密碼": "0penBmc",
    "BIOS 更新時間": "230-260",
    "重開機參數": "PowerCycle",
    "漏水處理建議": "Inspect for water leakage",
}

# 這些章節一定要被切成獨立的一段
MUST_BE_CHUNK = ["Change BMC User Password", "Update Firmware", "Apply Reset",
                 "Leakage Sensor Status", "Register to Leakage Events", "Show Temperature Sensor Information"]


def check(chunks: list[dict]) -> None:
    print("\n關鍵資訊檢查：")
    for name, needle in MUST_CONTAIN.items():
        hits = [c for c in chunks if needle in c["title"] + c["text"]]
        mark = "✅" if hits else "❌"
        where = f"p.{hits[0]['page']} {hits[0]['title']}" if hits else "找不到！"
        print(f"  {mark} {name}：{where}")
    titles = {c["title"] for c in chunks}
    for title in MUST_BE_CHUNK:
        print(f"  {'✅' if title in titles else '❌'} 獨立章節：{title}")


if __name__ == "__main__":
    pages = read_pages(PDF_PATH)
    chunks = build_chunks(pages)
    OUT_PATH.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"共 {len(pages)} 頁，切成 {len(chunks)} 段，已存到 {OUT_PATH}")
    print("\n各段標題：")
    for c in chunks:
        print(f"  p.{c['page']:>3}  {c['title']}")
    check(chunks)
