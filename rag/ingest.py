"""第 2-1 步：讀取 BMC 手冊 PDF → 清洗 → 切段 → 存成 data/chunks.json"""
import json
import re
import unicodedata
from pathlib import Path

import pymupdf

# 專案根目錄：用「這個檔案的位置」往上一層算出來（rag/ 的上一層）。
# 這樣不管從哪個資料夾執行都找得到 data/；寫成 Path("data/...") 的話，只有在專案根目錄執行才找得到
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PDF_PATH = PROJECT_ROOT / "data" / "manual.pdf"
OUT_PATH = PROJECT_ROOT / "data" / "chunks.json"
FOOTER = re.compile(r"NVIDIA Switch BMC User Manual v88\.0002\.0931\s*\d*")


# ---------- 1. 讀取與清洗 ----------
def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)  # ﬁ 連字 → fi、全形/半形等變體統一
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # 移除零寬字元等隱形字元
    return FOOTER.sub("", text)  # 移除每頁的頁尾


# ----- 用每個字的座標重建文字，修正表格造成的兩個問題 -----
# 問題 1：長字詞在表格格子裡自動換行，讀出來中間多了空格
#         例：.../Actions/ComputerS（換行）ystem.Reset → 讀成「ComputerS ystem.Reset」
# 問題 2：表格左欄的標籤垂直置中，跟右欄某一行同高度，被排進右欄內容中間
#         例：curl ... -X POST（換行）Redfish API https://... → 「Redfish API」夾進指令
# 原本用 page.get_text(sort=True) 只能拿到整行文字，看不出這兩種情況；
# 改用 get_text("words") 拿到每個字的位置（x0, y0, x1, y1），就能判斷

LABEL_COLUMN_MAX_X = 128   # 表格左欄（Redfish API、Description…）的右邊界：標籤最右到 x=124.2，右欄最左從 x=133.8 開始（p.88 等較窄的表格）
COLUMN_GAP = 8             # 同一行裡兩個字相距超過這個距離，就當成不同欄（一般字距約 3；較窄的表格，標籤和內容只差約 9.6）
SAME_LINE_Y = 3            # 兩個字的 y 相差在這以內，算同一行
ROW_LINE_GAP = 19          # 同一格裡相鄰兩行的距離約 15（範例區約 17.9）；換到下一列約 23，超過 19 就當成下一列
FOOTER_MARGIN = 45         # 頁面最下方 45 點內是頁尾（手冊名稱和頁碼）
PARAGRAPH_GAP = 30         # 行距超過這個值（例如標題和下一段之間約 38），輸出時補一個空行
# 網址或 API 路徑：含「字/字」，例如 .../Actions/ComputerS、https://<bmc_ip>/redfish/...
# 只有這種字被換行斷開時才接回。曾經放寬成「含 / 或 _」，結果誤接了
# N5110_LD + system、task_id_number + value) 這類一般句子，所以收緊
PATH_LIKE = re.compile(r"[\w.>]/[\w<]")


def tidy(word: str) -> str:
    """單一個字的清洗：NFKC 正規化 + 移除隱形字元（跟 clean 一樣，但不處理頁尾）"""
    word = unicodedata.normalize("NFKC", word)
    return "".join(c for c in word if unicodedata.category(c) != "Cf")


def page_lines(page) -> list[dict]:
    """
    把一頁的字依座標分成「行」，每行再依空隙分成「欄位片段」

    回傳每行：{"y": 行的高度, "segments": [{"x0": 片段起點, "words": [字, ...]}, ...]}
    """
    words = [(w[0], w[1], w[2], tidy(w[4])) for w in page.get_text("words")]
    words = [w for w in words if w[3]]          # 清洗後變空字串的（純隱形字元）就丟掉
    words.sort(key=lambda w: (w[1], w[0]))      # 先依高度、再依左右排序

    lines = []
    for x0, y0, x1, text in words:
        if lines and abs(y0 - lines[-1]["y"]) <= SAME_LINE_Y:
            lines[-1]["words"].append((x0, x1, text))
        else:
            lines.append({"y": y0, "words": [(x0, x1, text)]})

    for line in lines:
        line["words"].sort()                    # 同一行依左右排序
        segments = []
        for x0, x1, text in line["words"]:
            if segments and x0 - segments[-1]["x1"] <= COLUMN_GAP:
                segments[-1]["words"].append(text)
                segments[-1]["x1"] = x1
            else:
                segments.append({"x0": x0, "x1": x1, "words": [text]})
        line["segments"] = segments
        del line["words"]
    return lines


def is_label_line(line: dict) -> bool:
    """這一行的第一個片段在表格左欄（例如 Redfish API、Description）"""
    return bool(line["segments"]) and line["segments"][0]["x1"] < LABEL_COLUMN_MAX_X


def is_content_line(line: dict) -> bool:
    """這一行從表格右欄開始（右欄內容，沒有左欄標籤）"""
    return bool(line["segments"]) and line["segments"][0]["x0"] >= LABEL_COLUMN_MAX_X


def move_labels_to_row_start(lines: list[dict]) -> list[dict]:
    """
    修正問題 2：把混在右欄內容中間的左欄標籤，移到這一列的開頭、單獨成一行

    兩種情況都要處理：
        A. 標籤跟右欄某一行同高度：同一行裡左邊是標籤、右邊是內容
           例：「Redfish API https://...」
        B. 標籤自己一行，但高度夾在右欄兩行之間
           例：curl 那行（y=636.7）、Redfish API（y=644.2）、網址那行（y=651.7）
    這一列的開頭：從標籤所在位置往上找，上一行是右欄內容、而且距離很近（同一格裡換行），
                 就屬於同一列，一直找到不符合為止
    """
    out = [{"y": l["y"], "segments": list(l["segments"])} for l in lines]
    i = 0
    while i < len(out):
        line = out[i]
        prev_close = (i > 0 and is_content_line(out[i - 1])
                      and line["y"] - out[i - 1]["y"] <= ROW_LINE_GAP)
        if is_label_line(line) and prev_close:
            if len(line["segments"]) >= 2:
                label = line["segments"].pop(0)        # 情況 A：把標籤從這一行拿出來
            else:
                label = out.pop(i)["segments"][0]       # 情況 B：整行就是標籤
                i -= 1
            # 往上找這一列的開頭
            start = i
            while (start > 0 and is_content_line(out[start - 1])
                   and out[start]["y"] - out[start - 1]["y"] <= ROW_LINE_GAP):
                start -= 1
            out.insert(start, {"y": out[start]["y"] - 0.1, "segments": [label]})
            i += 1
        i += 1
    return out


def can_join(prev: dict, line: dict, same_page: bool = True) -> bool:
    """
    判斷 line 的第一個字，是不是 prev 最後一個字被換行斷開的後半段

    條件（全部成立才算）：
        1. 起點相同：line 第一個片段的起點跟 prev 最後一個片段的起點一樣（同一格）
        2. 距離很近：同一頁時，兩行距離 ≤ ROW_LINE_GAP（同一格裡換行；換到下一列會更遠）
           跨頁時不檢查距離（上一頁最後一行和下一頁第一行本來就隔很遠）
        3. 上一個字是網址或 API 路徑（含「字/字」），以英數字結尾，而且不是憑證內容
           （憑證的 -----END CERTIFICATE----- 中間本來就有空格，不能接）
        4. 下一個字以英數字開頭
    一般英文句子換行時，行尾是普通單字，不符合條件 3，所以不會被誤接
    """
    if not prev["segments"] or not line["segments"]:
        return False
    last, first = prev["segments"][-1], line["segments"][0]
    if not last["words"] or not first["words"]:
        return False
    return (abs(first["x0"] - last["x0"]) < 2
            and (not same_page or line["y"] - prev["y"] <= ROW_LINE_GAP)
            and bool(PATH_LIKE.search(last["words"][-1]))
            and "-----" not in last["words"][-1]
            and last["words"][-1][-1].isalnum()
            and first["words"][0][0].isalnum())


def join_into_prev(prev: dict, line: dict) -> None:
    """把 line 第一個字接到 prev 最後一個字後面，不加空格"""
    prev["segments"][-1]["words"][-1] += line["segments"][0]["words"].pop(0)


def render(lines: list[dict]) -> str:
    """把一頁的行組成文字；行距明顯變大的地方補空行"""
    texts = []
    prev_y = None
    for line in lines:
        text = " ".join(" ".join(s["words"]) for s in line["segments"] if s["words"])
        if not text:
            continue
        # 跟上一行距離明顯比一般行距大（例如標題和內文之間），補一個空行。
        # 原本 get_text(sort=True) 會在這種地方留空行，後面切段的規則
        # （例如 merge_wrapped_titles）依賴這些空行判斷段落，所以要保留
        if prev_y is not None and line["y"] - prev_y > PARAGRAPH_GAP:
            texts.append("")
        texts.append(text)
        prev_y = line["y"]
    return "\n".join(texts)


def read_pages(path: Path) -> list[tuple[int, str]]:
    """
    讀取每一頁的文字

    步驟：
        1. 每頁依座標分行（page_lines），拿掉頁尾
        2. 把夾在右欄中間的左欄標籤移到列首（move_labels_to_row_start）
        3. 接回被換行斷開的程式碼字詞：同一頁內，以及跨頁（上一頁最後一行 + 這一頁第一行）
        4. 組成文字並清洗
    """
    doc = pymupdf.open(path)
    all_lines = []
    for page in doc:
        # 頁尾在頁面最下方（約 y=763，頁高 792），用位置拿掉，避免它夾在跨頁斷字中間
        lines = [l for l in page_lines(page) if l["y"] < page.rect.height - FOOTER_MARGIN]
        all_lines.append(move_labels_to_row_start(lines))

    for i, lines in enumerate(all_lines):
        for prev, line in zip(lines, lines[1:]):
            if can_join(prev, line):
                join_into_prev(prev, line)
        # 跨頁：上一頁最後一行 + 這一頁第一行
        if i > 0 and all_lines[i - 1] and lines and can_join(all_lines[i - 1][-1], lines[0], same_page=False):
            join_into_prev(all_lines[i - 1][-1], lines[0])

    return [(i + 1, clean(render(lines))) for i, lines in enumerate(all_lines)]


# ---------- 2. 切段 ----------
# 手冊表格的欄位名稱（Description、History…）和 JSON 開頭，不是標題
# 放在函式外面，is_heading 和 merge_wrapped_titles 都會用到
FIELDS = ("See ", "curl", "Redfish", "Description", "Syntax", "Default", "History", "Response",
          "Related", "Notes", "Commands", "{", '"')

# 沒有接 Redfish API、但內容自成一節的標題，直接列出來
EXTRA_HEADINGS = {"Register to Leakage Events"}


def is_heading(lines: list[tuple[int, str]], i: int) -> bool:
    """標題的特徵：短、大寫開頭，而且後面幾行內一定接著 'Redfish API' 或 curl 指令"""
    s = lines[i][1].strip()
    if s in EXTRA_HEADINGS:
        return True
    if not s or len(s) > 70 or not s[0].isupper() or s.endswith((".", ",", ":")):
        return False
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


# JSON 裡要保留給搜尋用的欄位：
#   Message / Resolution：發生什麼事、要怎麼處理（例如 p.17 的「Retry the firmware update」）
#   溫度門檻：例如 p.58 的 UpperCritical 108.0
KEY_FIELDS = re.compile(r'"(Message|Resolution)":\s*"([^"]{4,})"')
THRESHOLDS = re.compile(r'"((?:Upper|Lower)(?:Caution|Critical|Fatal))":\s*\{\s*"Reading":\s*([-\d.]+)')
JSON_KEEP = 300        # JSON 開頭保留的字數
KEY_FIELDS_MAX = 800   # 抽出來的重要欄位最多保留的字數，避免一段變太長


def key_fields(json_text: str) -> str:
    """從 JSON 抽出重要欄位的內容（去掉重複和沒意義的 None.），組成一段文字"""
    seen, parts = set(), []
    for name, value in KEY_FIELDS.findall(json_text):
        if value.strip(". ").lower() == "none" or value in seen:
            continue
        seen.add(value)
        parts.append(f"{name}: {value}")
    parts += [f"{name} {reading}" for name, reading in THRESHOLDS.findall(json_text)]
    return " ".join(parts)[:KEY_FIELDS_MAX]


def shorten_json(body: str) -> str:
    """
    回應範例的 JSON 很長：截短後給搜尋用（embed_text）

    保留：JSON 之前的說明、JSON 開頭 300 字、JSON 裡的重要欄位、JSON 之後的 Related Commands / Notes
    刪掉：JSON 其他部分（大多是括號、欄位名、ID，會稀釋這段真正的主題）

    注意：只用在「搜尋用」的 embed_text。回答用的 text 保留完整原文

    修正紀錄（第 4 階段）：
        1. JSON 不到 300 字時原本也會截，截點超過 JSON 結尾，Related Commands 之後的內容
           被重複接了一次（p.16）。現在 JSON 夠短就不截
        2. 原本只留 JSON 開頭，重要訊息在後半段就被刪掉，p.17「韌體更新失敗怎麼處理」
           因此搜尋不到。現在把 Message、Resolution、溫度門檻抽出來保留
    """
    h = body.find("History")
    j = body.find("{", h) if h != -1 else -1  # 從 History 之後找，避免誤抓 curl 裡的 -d '{...}'
    related = [m.start() for m in re.finditer(r"\bRelated\b", body)]
    if j == -1 or not related or related[-1] <= j:
        return body
    json_part = body[j:related[-1]]
    if len(json_part) <= JSON_KEEP:
        return body                               # JSON 夠短，不用截
    kept = key_fields(json_part[JSON_KEEP:])      # 開頭 300 字已經保留，從後面抽
    middle = f" ...(JSON 省略，重要欄位：{kept})... " if kept else " ...(JSON 省略)... "
    return body[:j + JSON_KEEP] + middle + body[related[-1]:]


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
        # second 不能是表格左欄的標籤（例如單獨一行的「Redfish API」）：
        # read_pages 會把標籤移到該列開頭、單獨成一行，它不是標題的一部分
        # 兩行要在同一頁：折成兩行的標題一定在同一頁。
        # 如果下一頁第一行剛好是短標題（例如 p.32 的 Show Sessions），不能接到上一頁最後一行
        if (first and first[0].isupper() and 0 < len(second.split()) <= 2
                and lines[i][0] == lines[i + 1][0]
                and not second.startswith(FIELDS)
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
    # 以下兩項是表格修正後新增的：API 路徑必須完整，不能被換行斷開
    "重開機 API 路徑完整": "Actions/ComputerSystem.Reset",
    "漏水 API 路徑完整": "ThermalSubsystem/LeakDetection/LeakDetectors",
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


# 指令格式檢查：修正表格問題前，有 9 處網址被斷開、33 處 Redfish API 標籤夾在指令中間
BROKEN_URL = re.compile(r"https://\S*[A-Za-z0-9] [a-z][A-Za-z.]*[/.]\w")   # 網址中間多了空格
LABEL_IN_CMD = re.compile(r"-X (GET|POST|PATCH|DELETE)\s+Redfish API")      # 標籤夾在 -X 和網址之間


def check_commands(chunks: list[dict]) -> None:
    """確認所有段落的 curl 指令都能直接複製使用：網址沒被斷開、標籤沒夾在指令中間"""
    for name, pattern in (("網址被斷開", BROKEN_URL), ("Redfish API 夾在指令中間", LABEL_IN_CMD)):
        found = [(c["page"], c["title"]) for c in chunks for _ in pattern.finditer(c["text"])]
        if found:
            print(f"  ❌ {name}：{len(found)} 處，例如 p.{found[0][0]} {found[0][1]}")
        else:
            print(f"  ✅ {name}：0 處")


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

    print(f"共 {len(pages)} 頁，切成 {len(chunks)} 段，已存到 {OUT_PATH.relative_to(PROJECT_ROOT)}")
    print("\n各段標題：")
    for c in chunks:
        print(f"  p.{c['page']:>3}  {c['title']}")
    check(chunks)
    check_tables(pages, chunks)
    check_commands(chunks)
    report_embed_removed(chunks)