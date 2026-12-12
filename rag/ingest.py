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
    """回應範例的 JSON 很長：只留開頭 300 字，但後面的 Related Commands / Notes 要保留
    注意：只用在「搜尋用」的 embed_text。回答用的 text 保留完整原文，
    因為重要資訊（例如溫度門檻、更新失敗的處理方式）可能藏在 JSON 的任何位置"""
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


def merge_wrapped_titles(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """太長的標題會被折成兩行，例如：
         Change BMC "root" User Password from BMC "admin" user
         Password
         curl -k -u ...
    碰到「很短的第二行、接著就是 curl／Redfish API」時，把第二行接回第一行"""
    lines = list(lines)
    for i in range(len(lines) - 1):
        first, second = lines[i][1].strip(), lines[i + 1][1].strip()
        after = next((t.strip() for _, t in lines[i + 2:i + 5] if t.strip()), "")
        if (first and first[0].isupper() and 0 < len(second.split()) <= 2
                and after.startswith(("curl", "Redfish API"))):
            lines[i] = (lines[i][0], f"{first} {second}")
            lines[i + 1] = (lines[i + 1][0], "")
    return lines


def build_chunks(pages: list[tuple[int, str]]) -> list[dict]:
    chunks = []

    # 每段存兩種文字：
    #   text       = 完整原文，交給 LLM 閱讀、回答（不刪任何內容）
    #   embed_text = 截短 JSON 的版本，只用來做 embedding（讓搜尋聚焦在說明文字）

    # 前言（第 3–11 頁）沒有指令結構：一頁一段
    for page, text in pages[2:11]:
        body = " ".join(text.split())
        chunks.append({"title": f"Overview / Getting Started (p.{page})", "page": page,
                       "text": body, "embed_text": body})

    # 指令章節（第 12–99 頁）：一個指令一段
    lines = [(page, line.rstrip()) for page, text in pages[11:99] for line in text.splitlines()]
    lines = merge_wrapped_titles(lines)
    starts = [i for i in range(len(lines)) if is_heading(lines, i)]
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        body = " ".join(" ".join(text for _, text in lines[start:end]).split())
        chunks.append({"title": lines[start][1].strip(), "page": lines[start][0],
                       "text": body, "embed_text": shorten_json(body)[:2500]})
    return [add_context(c) for c in chunks]


# ---------- 4. 檢查：這些關鍵資訊一定要出現在某一段裡 ----------
MUST_CONTAIN = {
    "預設密碼": "0penBmc",
    "BIOS 更新時間": "230-260",
    "重開機參數": "PowerCycle",
    "漏水處理建議": "Inspect for water leakage",
    "溫度嚴重門檻": '"UpperCritical": { "Reading": 108.0',
    "韌體更新失敗處理": "Retry the firmware update",
    "韌體更新後需重開機": "System reboot or AC power cycle",
}

# 常代表重要資訊的關鍵字：用來檢查「搜尋版本刪掉了什麼」
IMPORTANT = re.compile(r"Resolution|Threshold|Caution|Critical|Warning|\bmust\b|recommend|required", re.I)

# 這些章節一定要被切成獨立的一段
MUST_BE_CHUNK = ["Change BMC User Password", "Update Firmware", "Apply Reset",
                 "Leakage Sensor Status", "Register to Leakage Events", "Show Temperature Sensor Information",
                 'Change BMC "root" User Password from BMC "admin" user Password',
                 "Show Installed Debug Token Attachments Generation Status"]

# 每個指令表格都剛好有一個「History 版本號」欄位，用來數表格
TABLE_MARK = re.compile(r"History\s+88\.\d{4}\.\d{4}")


def check_tables(pages: list[tuple[int, str]], chunks: list[dict]) -> None:
    """手冊裡的每個指令表格，都要剛好出現在一段裡：數量對不上，代表有表格遺漏或被併在一起"""
    in_manual = sum(len(TABLE_MARK.findall(" ".join(t.split()))) for _, t in pages[11:99])
    in_chunks = sum(len(TABLE_MARK.findall(c["text"])) for c in chunks)
    mark = "✅" if in_manual == in_chunks else "❌"
    print(f"  {mark} 指令表格：手冊 {in_manual} 個，段落中 {in_chunks} 個")
    for c in chunks:
        n = len(TABLE_MARK.findall(c["text"]))
        if n > 1:
            print(f"  ❌ p.{c['page']} {c['title']} 包含 {n} 個表格（有標題沒被認出來）")


def report_embed_removed(chunks: list[dict]) -> None:
    """搜尋用的 embed_text 截短了 JSON：列出被截掉的重要關鍵字。
    回答用的 text 是完整原文，所以這些內容不會遺失，但搜尋時可能比較難找到"""
    print("\n搜尋版本（embed_text）截掉的重要關鍵字（回答版本 text 完整保留）：")
    for c in chunks:
        lost = sorted({m.group(0) for m in IMPORTANT.finditer(c["text"])}
                      - {m.group(0) for m in IMPORTANT.finditer(c["embed_text"])})
        if lost:
            print(f"  ℹ️ p.{c['page']} {c['title']}：{lost}")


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
    check_tables(pages, chunks)
    report_embed_removed(chunks)