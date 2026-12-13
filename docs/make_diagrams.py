"""
make_diagrams.py：產生 docs/architecture.md 用的流程圖（docs/images/*.svg）

執行方式（在專案根目錄）：
    python docs/make_diagrams.py

每張圖由三種元素組成：
    box()    方塊（角色），kind 決定顏色：user、code、model、ext、warn
    overview() 是整體架構圖（五個組成部分，不標順序），runtime() 是平常運行的執行流程，rag() 是 ④ RAG 的放大圖，model() 是 ② 模型的放大圖，core() 是 ① Agent 核心的放大圖，tools() 是 ③ 工具的放大圖，scenario1～3 是三個情境的執行順序圖
    arrow()  箭頭，給一串座標點，會依序連起來
    badge()  編號圓圈，標在箭頭旁邊
底部的步驟清單由 steps_block() 產生。改流程時，改對應的 scenario 函式即可
"""
from pathlib import Path

# 圖片存在這支程式旁邊的 images/ 資料夾（docs/images/）
OUT = Path(__file__).resolve().parent / "images"
OUT.mkdir(parents=True, exist_ok=True)

FONT = "'PingFang TC','Noto Sans CJK TC','Microsoft JhengHei',sans-serif"
BG = "#1b1b1f"
STYLE = {
    "user":  ("#2a2a2e", "#8a8a92", "#f0f0f0", "#b0b0b8"),
    "code":  ("#17392f", "#3fa37a", "#c8f5e1", "#7fd3ad"),
    "model": ("#332d7a", "#8a80e8", "#e6e3ff", "#bdb6ff"),
    "ext":   ("#2a2a2e", "#8a8a92", "#f0f0f0", "#b0b0b8"),
    "warn":  ("#3a2c12", "#e0a030", "#ffe2a8", "#e8c27a"),
}
ARROW = "#a8a8b0"
AMBER = "#e0a030"


def box(x, y, w, h, kind, title, sub=""):
    fill, stroke, t1, t2 = STYLE[kind]
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    cy = y + h / 2 - (10 if sub else -6)
    s += f'<text x="{x + w/2}" y="{cy}" text-anchor="middle" fill="{t1}" font-size="21" font-weight="700">{title}</text>'
    if sub:
        s += f'<text x="{x + w/2}" y="{cy + 28}" text-anchor="middle" fill="{t2}" font-size="16">{sub}</text>'
    return s


def arrow(points, color=ARROW, dashed=False):
    d = "M " + " L ".join(f"{x} {y}" for x, y in points)
    marker = "url(#amber)" if color == AMBER else "url(#arr)"
    dash = ' stroke-dasharray="7 6"' if dashed else ""
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2"{dash} marker-end="{marker}"/>'


def badge(x, y, label, color=ARROW):
    w = 16 + 11 * len(label)
    return (f'<rect x="{x - w/2}" y="{y - 15}" width="{w}" height="30" rx="15" fill="{BG}" stroke="{color}" stroke-width="2"/>'
            f'<text x="{x}" y="{y + 6}" text-anchor="middle" fill="#ffffff" font-size="17" font-weight="700">{label}</text>')


def note(x, y, text, color="#9a9aa2", size=15, anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}">{text}</text>'


def steps_block(y0, title, steps, width, cols=2):
    """圖片底部的步驟清單：(編號, 從→到, 傳了什麼)"""
    s = f'<line x1="40" y1="{y0}" x2="{width - 40}" y2="{y0}" stroke="#3a3a40"/>'
    s += note(40, y0 + 34, title, "#e8e8ee", 18)
    per = (len(steps) + cols - 1) // cols
    colw = (width - 80) / cols
    for i, (num, frm, what, *c) in enumerate(steps):
        col, row = divmod(i, per)
        x = 40 + col * colw
        y = y0 + 72 + row * 34
        color = c[0] if c else ARROW
        s += badge(x + 22, y - 6, num, color)
        s += note(x + 52, y, frm, "#c8c8d0", 15)
        s += note(x + 52 + 210, y, what, "#9a9aa2", 15)
    return s, y0 + 72 + per * 34


def legend(y, width):
    items = [("code", "你寫的程式"), ("model", "模型"), ("ext", "外部服務／資料"), ("warn", "人工確認／檢查")]
    s = ""
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = width / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        s += f'<rect x="{x}" y="{y - 14}" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        s += note(x + 26, y, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    s += note(width / 2, y + 30, "數字＝執行順序　虛線＝只有特定條件才會發生", "#80808a", 14, "middle")
    return s


def svg(width, height, title, body):
    defs = (f'<defs>'
            f'<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{ARROW}"/></marker>'
            f'<marker id="amber" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{AMBER}"/></marker>'
            f'</defs>')
    head = note(40, 50, title, "#ffffff", 24)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="{FONT}">'
            f'{defs}<rect width="{width}" height="{height}" rx="16" fill="{BG}"/>{head}{body}</svg>')


# ---------- 整體架構：agent 的組成部分（component）與它們之間的關係 ----------
def group(x, y, w, h, title, color):
    """組成部分的外框：虛線框 + 左上角標題，框裡面放這個部分包含的細項"""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{color}" fill-opacity="0.06" '
            f'stroke="{color}" stroke-width="2.5" stroke-dasharray="10 6"/>'
            + note(x + 22, y + 34, title, color, 20))


def small_box(x, y, w, h, kind, title, sub="", size=17):
    """比 box() 小一號的方塊，用在組成部分裡面的細項（函式名稱比較長，21 號字放不下）"""
    fill, stroke, t1, t2 = STYLE[kind]
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    cy = y + h / 2 - (8 if sub else -6)
    s += f'<text x="{x + w/2}" y="{cy}" text-anchor="middle" fill="{t1}" font-size="{size}" font-weight="700">{title}</text>'
    if sub:
        s += f'<text x="{x + w/2}" y="{cy + 24}" text-anchor="middle" fill="{t2}" font-size="14">{sub}</text>'
    return s


def overview():
    """
    一張圖看出 agent 由哪幾個組成部分構成，每個部分裡面又有哪些細項
    跟三張情境圖不同：這張不標執行順序，箭頭代表「呼叫方向」，結果沿原路回傳
    """
    W = 1400
    GREEN, PURPLE, BLUE, RED, GRAY = "#3fa37a", "#8a80e8", "#5aa0e0", "#f07070", "#a8a8b0"
    b = ""

    # 使用者（在所有組成部分之外）
    b += box(40, 120, 160, 90, "user", "使用者", "終端機")

    # ① Agent 核心：總管 + 規則 + 安全機制（都在 main.py）
    b += group(240, 70, 520, 320, "① Agent 核心（main.py）", GREEN)
    b += small_box(270, 120, 460, 90, "code", "agent 迴圈", "組對話紀錄、執行工具、最多 5 輪", 19)
    b += small_box(270, 240, 210, 120, "code", "指令", "SYSTEM_PROMPT")
    b += (f'<rect x="520" y="240" width="210" height="120" rx="10" fill="{STYLE["warn"][0]}" '
          f'stroke="{STYLE["warn"][1]}" stroke-width="2"/>')
    b += note(625, 272, "安全機制", "#ffe2a8", 17, "middle")
    b += note(625, 304, "confirm()", "#e8c27a", 15, "middle")
    b += note(625, 326, "人工確認", "#e8c27a", 14, "middle")
    b += note(625, 348, "check_citations() 引用檢查", "#e8c27a", 13, "middle")

    # ② 模型：llm.py 統一介面 + 兩種模型
    b += group(840, 70, 520, 320, "② 模型（大腦）", PURPLE)
    b += small_box(870, 120, 460, 90, "code", "llm.py", "統一介面：轉換本機與遠端的 API 格式", 19)
    b += small_box(870, 250, 220, 110, "model", "Qwen 4B", "本機 Ollama", 19)
    b += small_box(1110, 250, 220, 110, "model", "Qwen 35B", "遠端 API（.env）", 19)
    b += arrow([(980, 210), (980, 248)])
    b += arrow([(1220, 210), (1220, 248)])

    # ③ 工具：給模型看的說明書 + 4 個工具函式
    b += group(240, 450, 520, 330, "③ 工具（tools.py）", BLUE)
    b += small_box(270, 500, 460, 70, "code", "TOOLS 工具說明書", "給模型看：名稱、用途、參數")
    b += small_box(270, 590, 220, 70, "code", "get_temperature", "→ BMC", 16)
    b += small_box(510, 590, 220, 70, "code", "check_leak_sensors", "→ BMC", 16)
    b += small_box(270, 680, 220, 70, "code", "reset_system", "→ BMC，要人工確認", 16)
    b += small_box(510, 680, 220, 70, "code", "search_manual", "→ RAG", 16)

    # ④ RAG：線上搜尋 + 離線資料準備
    b += group(840, 450, 520, 560, "④ RAG（查手冊）", RED)
    b += small_box(870, 500, 460, 80, "code", "retrieve.py：搜尋", "BGE-M3 把問題轉向量，找最接近的 3 段", 19)
    b += small_box(870, 610, 460, 80, "ext", "Chroma 向量資料庫", "61 段手冊的向量和原文", 19)
    b += arrow([(1100, 580), (1100, 608)])
    b += '<rect x="870" y="730" width="460" height="250" rx="12" fill="none" stroke="#5a5a62" stroke-width="2" stroke-dasharray="6 5"/>'
    b += note(890, 760, "資料準備（離線，只跑一次）", "#c8c8d0", 16)
    b += small_box(890, 780, 200, 80, "ext", "手冊 PDF", "有版權，不上傳")
    b += small_box(1110, 780, 200, 80, "code", "ingest.py", "切段、修表格")
    b += small_box(1110, 885, 200, 80, "ext", "chunks.json", "61 段")
    b += small_box(890, 885, 200, 80, "code", "build_index.py", "轉向量、存入")
    # 順序：PDF → ingest.py → chunks.json → build_index.py → Chroma（排成 ㄇ 字形）
    b += arrow([(1090, 820), (1108, 820)])
    b += arrow([(1210, 860), (1210, 883)])
    b += arrow([(1110, 925), (1092, 925)])
    # build_index 寫入 Chroma：從框的左邊繞上去，避免穿過其他方塊
    b += arrow([(890, 925), (855, 925), (855, 650), (868, 650)])

    # ⑤ 評估：評估集 + 自動評估程式
    b += group(240, 840, 520, 170, "⑤ 評估（eval/）", GRAY)
    b += small_box(270, 890, 220, 90, "code", "run_eval.py", "檢索評估、agent 評估")
    b += small_box(510, 890, 220, 90, "ext", "eval_set.json", "32 題")

    # 模擬伺服器（BMC）：在所有組成部分之外的外部服務
    b += box(40, 590, 160, 160, "ext", "模擬伺服器", "BMC，Redfish API")

    # ---- 組成部分之間的關係 ----
    # 使用者 ↔ Agent 核心
    b += arrow([(200, 150), (268, 150)]); b += note(220, 140, "問題", anchor="middle", size=14)
    b += arrow([(270, 180), (202, 180)]); b += note(220, 202, "回答", anchor="middle", size=14)
    # Agent 核心 ↔ 模型
    # 框和框之間只有 80px，標籤寫短一點；完整內容見情境圖
    b += arrow([(730, 150), (868, 150)]); b += note(800, 140, "對話", anchor="middle", size=14)
    b += arrow([(870, 180), (732, 180)]); b += note(800, 202, "回覆", anchor="middle", size=14)
    # Agent 核心 → 工具（在指令和安全機制中間往下）
    b += arrow([(490, 210), (490, 448)])
    b += arrow([(510, 450), (510, 212)])
    b += note(522, 425, "執行工具 ↓　結果 ↑", size=14)
    # 工具 → 模擬伺服器（BMC）
    b += arrow([(240, 670), (202, 670)])
    # search_manual → RAG 的 retrieve.py
    b += arrow([(730, 715), (800, 715), (800, 540), (868, 540)])
    # 評估 → Agent 核心 / RAG（虛線：只在評估時用到）
    b += arrow([(460, 890), (460, 812), (215, 812), (215, 420), (300, 420), (300, 392)], dashed=True)
    b += note(150, 805, "chat()", size=14)
    b += arrow([(510, 935), (492, 935)])
    # run_eval 的檢索評估直接呼叫 retrieve.search()：從 run_eval 下方繞出去，避免看起來像 eval_set 在呼叫
    b += arrow([(380, 980), (380, 1030), (815, 1030), (815, 560), (868, 560)], dashed=True)
    b += note(600, 1052, "search()（檢索評估）", anchor="middle", size=14)

    # 底部說明：步驟 0（啟動時）和圖例
    b += note(40, 1090, "啟動時（步驟 0）：main.py 匯入 llm.py 和 tools.py，tools.py 匯入 retrieve.py，warm_up() 先載入 BGE-M3 和 Chroma", "#c8c8d0", 16)
    b += note(40, 1120, "使用前要先開模擬伺服器（BMC）；本機模型要先開 Ollama，遠端模型則由 .env 設定", "#9a9aa2", 15)
    items = [("code", "你寫的程式"), ("model", "模型"), ("ext", "外部服務／資料"), ("warn", "人工確認／檢查")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="1151" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, 1165, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, 1195, "虛線框＝組成部分　箭頭＝呼叫方向（結果沿原路回傳）　虛線箭頭＝評估時才用到", "#80808a", 14, "middle")
    return svg(W, 1225, "整體架構：AI agent 的五個組成部分", b)


# ---------- 執行流程：平常問一個問題時會跑到的部分 ----------
def runtime():
    """
    平常運行的版本：只畫問答時會用到的組成部分（不畫評估和資料準備），標出通用的執行順序
    步驟 0 用橘色虛線，表示只在啟動時跑 1 次
    """
    W = 1400
    GREEN, PURPLE, BLUE, RED = "#3fa37a", "#8a80e8", "#5aa0e0", "#f07070"
    b = ""
    # 組成部分（跟整體架構圖同樣的顏色和編號）
    b += group(250, 230, 380, 250, "① Agent 核心", GREEN)
    b += group(700, 60, 660, 150, "② 模型", PURPLE)
    b += group(700, 270, 330, 180, "③ 工具", BLUE)
    b += group(700, 510, 660, 170, "④ RAG", RED)

    b += box(40, 300, 160, 90, "user", "使用者", "終端機")
    b += box(280, 280, 320, 90, "code", "main.py", "agent 迴圈")
    b += (f'<rect x="280" y="390" width="320" height="70" rx="10" fill="{STYLE["warn"][0]}" '
          f'stroke="{STYLE["warn"][1]}" stroke-width="2"/>')
    b += note(440, 418, "安全機制", "#ffe2a8", 16, "middle")
    b += note(440, 444, "執行前人工確認、回答前引用檢查", "#e8c27a", 14, "middle")
    b += box(730, 100, 260, 90, "code", "llm.py", "統一介面")
    b += box(1070, 100, 260, 90, "model", "Qwen 模型", "本機 4B 或遠端 35B")
    b += box(730, 320, 270, 100, "code", "tools.py", "4 個工具函式")
    b += box(1100, 310, 260, 110, "ext", "模擬伺服器（BMC）", "localhost:8000")
    b += box(730, 560, 280, 100, "code", "retrieve.py", "BGE-M3 問題轉向量")
    b += box(1070, 560, 260, 100, "ext", "Chroma", "61 段手冊向量")

    # 1 / 9：使用者 ↔ main.py
    b += arrow([(200, 330), (278, 330)]); b += badge(240, 312, "1")
    b += arrow([(280, 360), (202, 360)]); b += badge(240, 380, "9")
    # 2 / 5：main.py ↔ llm.py
    b += arrow([(520, 280), (520, 130), (728, 130)]); b += badge(640, 112, "2")
    b += arrow([(730, 170), (560, 170), (560, 278)]); b += badge(640, 188, "5")
    # 3 / 4：llm.py ↔ Qwen
    b += arrow([(990, 130), (1068, 130)]); b += badge(1030, 112, "3")
    b += arrow([(1070, 160), (992, 160)]); b += badge(1030, 178, "4")
    # 6 / 8：main.py ↔ tools.py
    b += arrow([(600, 330), (728, 330)]); b += badge(665, 312, "6")
    b += arrow([(730, 390), (602, 390)]); b += badge(665, 408, "8")
    # 7：tools.py → 模擬伺服器 或 RAG（看模型要哪個工具）
    b += arrow([(1000, 360), (1098, 360)]); b += badge(1050, 342, "7")
    b += note(1065, 395, "查設備", anchor="middle", size=14)
    b += arrow([(865, 420), (865, 558)]); b += badge(865, 485, "7")
    b += note(890, 491, "查手冊", size=14)
    b += arrow([(1010, 610), (1068, 610)])

    # 0：啟動時 main.py 透過 warm_up() 先載入 BGE-M3 和 Chroma（橘色虛線，只跑 1 次）
    # 從 main.py 左側拉出來，避免看起來像是安全機制在載入
    b += arrow([(280, 350), (264, 350), (264, 610), (728, 610)], AMBER, dashed=True)
    b += badge(264, 535, "0", AMBER)
    b += note(290, 600, "warm_up()：啟動時先載入，只跑 1 次", "#e8c27a", 14)

    b += note(40, 720, "2～8 是迴圈：模型還要用工具就再跑一次，直到模型直接回答（最多 5 輪）；閒聊這種不用工具的問題，只跑 1～5 和 9", "#c8c8d0", 16)
    steps = [
        ("0", "main.py（啟動時）", "匯入模組，載入 BGE-M3、Chroma", AMBER),
        ("1", "使用者 → main.py", "輸入問題"),
        ("2", "main.py → llm.py", "對話紀錄 + 工具說明書"),
        ("3", "llm.py → Qwen", "轉成 Ollama 或 OpenAI 格式"),
        ("4", "Qwen → llm.py", "回答，或要求用工具"),
        ("5", "llm.py → main.py", "轉回統一格式"),
        ("6", "main.py → tools.py", "要用工具才執行（重開機先確認）"),
        ("7", "tools.py → BMC／RAG", "查設備狀態，或搜尋手冊"),
        ("8", "tools.py → main.py", "結果放回對話，回到第 2 步"),
        ("9", "main.py → 使用者", "不再用工具：引用檢查後顯示"),
    ]
    s, end = steps_block(750, "每一步做什麼", steps, W)
    b += s
    items = [("code", "你寫的程式"), ("model", "模型"), ("ext", "外部服務／資料"), ("warn", "人工確認／檢查")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="{end + 6}" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, end + 20, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, end + 50, "數字＝執行順序　橘色虛線＝只在啟動時跑 1 次", "#80808a", 14, "middle")
    return svg(W, end + 80, "執行流程：一個問題從輸入到回答", b)


# ---------- ① Agent 核心放大：agent 迴圈與安全機制 ----------
def core():
    """
    把整體架構圖的「① Agent 核心」放大：一個問題進來後，chat() 的迴圈怎麼跑、
    什麼時候結束、安全機制在哪一步。② 模型和 ③ 工具寫在方塊的副標題裡，不另外畫
    """
    W = 1400
    GREEN = "#3fa37a"
    b = ""
    b += box(40, 110, 180, 90, "user", "使用者", "輸入一個問題")
    b += group(260, 70, 880, 540, "① Agent 核心：chat() 處理一個問題", GREEN)

    # 左欄：建立對話紀錄 → 問模型 → 判斷 → 整理並檢查回答
    b += box(320, 120, 380, 80, "code", "建立對話紀錄", "messages = [規則, 問題]")
    b += box(320, 240, 380, 80, "code", "問模型", "complete()：交給 ② 模型")
    b += box(320, 360, 380, 80, "user", "模型要用工具嗎？", "回覆裡有沒有 tool_calls")
    b += box(320, 480, 380, 80, "warn", "整理並檢查回答", "移除 **、check_citations()")
    # 右欄：指令、結果放回對話紀錄、人工確認、執行工具
    b += box(760, 120, 340, 80, "code", "指令 SYSTEM_PROMPT", "12 條規則")
    b += box(760, 240, 340, 80, "code", "結果放回對話紀錄", "messages 加一筆；查手冊記頁碼")
    b += box(760, 360, 340, 80, "warn", "人工確認 confirm()", "只限 reset_system；取消也算結果")
    b += box(760, 480, 340, 80, "code", "執行工具 run_tool()", "呼叫 ③ 工具，出錯包成 error")

    # 主線
    b += arrow([(220, 150), (318, 150)]); b += note(240, 140, "問題", anchor="middle", size=14)
    b += arrow([(760, 160), (702, 160)])
    b += arrow([(510, 200), (510, 238)])
    b += arrow([(510, 320), (510, 358)])
    # 不用工具 → 結束；要用工具 → 確認、執行、放回對話、再問一次
    b += arrow([(510, 440), (510, 478)]); b += note(522, 465, "不用：資料夠了", size=14)
    b += arrow([(700, 400), (758, 400)]); b += note(729, 390, "要用", anchor="middle", size=14)
    b += arrow([(930, 440), (930, 478)])
    b += arrow([(1100, 520), (1120, 520), (1120, 280), (1102, 280)])
    b += arrow([(760, 280), (702, 280)]); b += note(731, 270, "再問", anchor="middle", size=14)
    # 回答交回使用者
    b += arrow([(320, 520), (130, 520), (130, 202)]); b += note(140, 360, "回答", size=14)

    b += note(40, 660, "重點", "#e8e8ee", 18)
    b += note(40, 692, "・每一圈：模型讀完目前累積的對話紀錄，回覆「要用工具」或「直接回答」；程式只看有沒有 tool_calls，資料夠不夠由模型判斷", "#c8c8d0", 15)
    b += note(40, 720, "・對話紀錄像筆記本：同一個問題裡每圈都會多記一筆；但每個新問題都重新建立，所以不記得上一個問題", "#c8c8d0", 15)
    b += note(40, 748, "・最多 5 圈（max_steps）：模型判斷錯誤、一直要求工具時強制停止", "#c8c8d0", 15)
    b += note(40, 776, "・橘色是安全機制：prompt 只是建議，人工確認和引用檢查由程式強制執行", "#c8c8d0", 15)

    items = [("code", "你寫的程式"), ("warn", "人工確認／檢查"), ("user", "使用者／判斷")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="806" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, 820, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, 850, "箭頭＝執行方向；右邊的「再問」形成迴圈", "#80808a", 14, "middle")
    return svg(W, 880, "① Agent 核心放大：一個問題怎麼在迴圈裡處理", b)


# ---------- ② 模型放大：llm.py 統一介面，切換本機與遠端 ----------
def model():
    """
    把整體架構圖的「② 模型」放大：main.py 只呼叫 llm.py，
    llm.py 依照環境變數 LLM_BACKEND 走本機 Ollama 或遠端 OpenAI 相容 API
    """
    W = 1400
    PURPLE = "#8a80e8"
    b = ""
    # main.py 屬於 ① Agent 核心，畫在框外面
    b += box(530, 90, 340, 90, "code", "main.py", "① Agent 核心")
    b += group(120, 230, 1160, 480, "② 模型", PURPLE)
    b += box(450, 290, 500, 100, "code", "llm.py（統一介面）", "complete()、assistant_message()、tool_message()")
    b += arrow([(660, 180), (660, 288)]); b += note(648, 210, "對話 + TOOLS", anchor="end", size=14)
    b += arrow([(740, 290), (740, 182)]); b += note(752, 210, "Reply（回答 + 工具請求）", size=14)

    # 兩條路：本機（預設）和遠端
    b += box(180, 460, 440, 100, "code", "本機：ollama.chat()", "temperature 0、num_ctx 8192、關閉思考")
    b += box(780, 460, 440, 100, "code", "遠端：OpenAI 相容 API", "temperature 0；網址、模型、key 從 .env 讀")
    b += arrow([(600, 390), (600, 425), (400, 425), (400, 458)])
    b += note(588, 416, "LLM_BACKEND 沒設定（預設）", anchor="end", size=14)
    b += arrow([(800, 390), (800, 425), (1000, 425), (1000, 458)])
    b += note(810, 416, "LLM_BACKEND=remote", size=14)

    b += box(180, 590, 440, 90, "model", "Qwen 3.5 4B", "在 MacBook 上跑（localhost:11434）")
    b += box(780, 590, 440, 90, "model", "Qwen 35B-A3B", "在遠端伺服器上跑（HTTPS）")
    b += arrow([(400, 560), (400, 588)])
    b += arrow([(1000, 560), (1000, 588)])

    b += note(40, 760, "設計重點", "#e8e8ee", 18)
    b += note(40, 792, "・main.py 只呼叫 llm.py 的 3 個函式，不用管背後是哪個模型（轉接器模式）；換模型只要改環境變數，不用改 main.py", "#c8c8d0", 15)
    b += note(40, 820, "・兩邊的回覆都轉成同一個 Reply：content（回答文字）+ tool_calls（要呼叫的工具）", "#c8c8d0", 15)
    b += note(40, 848, "・格式差異都在 llm.py 處理：工具結果用 tool_name 還是 tool_call_id 對應、參數是 dict 還是 JSON 字串", "#c8c8d0", 15)
    b += note(40, 876, "・本機刻意用 ollama.chat：Ollama 的 OpenAI 相容網址不能設定 num_ctx，會回到 4096，手冊段落會被默默截掉", "#c8c8d0", 15)

    items = [("code", "你寫的程式"), ("model", "模型")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="906" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, 920, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, 950, "箭頭＝呼叫方向", "#80808a", 14, "middle")
    return svg(W, 980, "② 模型放大：llm.py 讓同一個 agent 切換本機與遠端模型", b)


# ---------- ③ 工具放大：說明書、對照表、需要確認的清單、4 個工具函式 ----------
def tools():
    """
    把整體架構圖的「③ 工具」放大：tools.py 裡給模型看的說明書（TOOLS）、
    程式執行用的對照表（TOOL_FUNCTIONS）、需要人工確認的清單，以及 4 個工具各自去哪裡
    """
    W = 1400
    BLUE = "#5aa0e0"
    b = ""
    # 框外：模型只看得到說明書；main.py 負責執行
    b += box(40, 140, 220, 100, "model", "Qwen 模型", "每圈都重新讀說明書")
    b += box(40, 400, 220, 100, "code", "main.py", "run_tool() 執行工具")
    b += group(320, 80, 1040, 520, "③ 工具（tools.py）", BLUE)

    b += small_box(360, 130, 960, 100, "code", "TOOLS：工具說明書（給模型看）",
                   "每個工具的名稱、什麼時候用、參數格式；例如 reset_type 只能是 4 種之一", 19)
    b += small_box(360, 290, 460, 90, "code", "TOOL_FUNCTIONS", "工具名稱 → 真正執行的函式", 19)
    b += (f'<rect x="860" y="290" width="460" height="90" rx="10" fill="{STYLE["warn"][0]}" '
          f'stroke="{STYLE["warn"][1]}" stroke-width="2"/>')
    b += note(1090, 324, "REQUIRES_CONFIRMATION", "#ffe2a8", 19, "middle")
    b += note(1090, 354, "要人工確認的工具；確認畫面用 describe_action()", "#e8c27a", 14, "middle")

    # 4 個工具函式：前 3 個去模擬伺服器（BMC），最後 1 個去 RAG
    b += small_box(360, 460, 225, 100, "code", "get_temperature", "回傳 4 個欄位", 17)
    b += small_box(605, 460, 225, 100, "code", "check_leak_sensors", "6 個感測器狀態", 17)
    b += (f'<rect x="850" y="460" width="225" height="100" rx="10" fill="{STYLE["warn"][0]}" '
          f'stroke="{STYLE["warn"][1]}" stroke-width="2"/>')
    b += note(962, 502, "reset_system", "#ffe2a8", 17, "middle")
    b += note(962, 530, "先確認，再檢查參數", "#e8c27a", 14, "middle")
    b += small_box(1095, 460, 225, 100, "code", "search_manual", "3 段原文，不含分數", 17)

    # 1：說明書隨對話送給模型（實際經過 main.py 和 llm.py）
    # 模型沒有記憶，每一圈呼叫 complete() 都要重新附上；步驟 0 只是讓「程式」記住 TOOLS
    b += arrow([(360, 180), (262, 180)]); b += note(290, 170, "說明書", anchor="middle", size=14)
    b += badge(290, 205, "1")
    # 2：模型說要用哪個工具、參數是什麼（模型只會「說」，不會執行）
    b += arrow([(110, 240), (110, 398)]); b += badge(110, 320, "2")
    b += note(92, 325, "要用的工具", anchor="end", size=14)
    # 3：main.py 依名稱查對照表；需要確認的工具先確認
    b += arrow([(260, 450), (295, 450), (295, 335), (358, 335)]); b += badge(295, 420, "3")
    b += note(287, 388, "依名稱找函式", anchor="end", size=14)
    # 4 個工具函式外面再框一個小框：對照表從這 4 個裡面挑一個執行，結果也都從這裡交回 main.py
    b += ('<rect x="345" y="420" width="990" height="155" rx="12" fill="none" '
          'stroke="#5a5a62" stroke-width="2" stroke-dasharray="6 5"/>')
    b += note(362, 446, "4 個工具函式", "#c8c8d0", 14)
    b += arrow([(590, 380), (590, 418)]); b += note(602, 404, "依名稱挑一個執行", size=14)
    # 確認清單只管 reset_system
    b += arrow([(1040, 380), (1040, 458)], AMBER, dashed=True)

    # 工具實際去的地方（框外）
    b += box(360, 650, 715, 90, "ext", "模擬伺服器（BMC）", "Redfish API：GET 查狀態、POST 重開機")
    b += box(1095, 650, 225, 90, "code", "④ RAG", "retrieve.py")
    # 4：工具去 BMC 或 RAG 查資料，查到的資料回傳給工具函式（每對箭頭：左邊去、右邊回）
    for cx in (472, 717, 962, 1207):
        b += arrow([(cx - 20, 560), (cx - 20, 648)])
        b += arrow([(cx + 20, 650), (cx + 20, 562)])
    b += badge(452, 625, "4")
    b += badge(1187, 625, "4")
    # 5：工具結果交回 main.py
    b += arrow([(345, 530), (150, 530), (150, 502)]); b += badge(230, 530, "5")
    b += note(230, 568, "工具結果", anchor="middle", size=14)
    # 6：main.py 把結果放回對話，再交給模型判斷要不要繼續用工具
    b += arrow([(190, 400), (190, 242)]); b += badge(190, 320, "6")
    b += note(208, 325, "結果", size=14)

    b += note(40, 790, "1～6 是 agent 迴圈的一圈：模型看到結果後再判斷，還要用工具就從 1 再來一次（說明書每圈都重新附上），資料夠了就直接回答", "#c8c8d0", 16)
    b += note(40, 830, "設計重點", "#e8e8ee", 18)
    b += note(40, 862, "・模型只看得到 TOOLS 說明書，看不到函式本身；說明書寫得清不清楚，直接決定模型會不會用對工具", "#c8c8d0", 15)
    b += note(40, 890, "・模型只會「說」要用哪個工具，main.py 的 run_tool() 用 TOOL_FUNCTIONS 找到函式後才真的執行", "#c8c8d0", 15)
    b += note(40, 918, "・會改變設備狀態的工具放進 REQUIRES_CONFIRMATION，執行前一定要人工確認；以後新增韌體更新等操作也要加進來", "#c8c8d0", 15)
    b += note(40, 946, "・工具只回傳模型需要的資料：溫度只留 4 個欄位，search_manual 不給相似度分數，避免浪費長度或誤導模型", "#c8c8d0", 15)

    items = [("code", "你寫的程式"), ("model", "模型"), ("ext", "外部服務"), ("warn", "人工確認")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="976" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, 990, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, 1020, "數字＝執行順序　橘色虛線＝只有 reset_system 需要確認", "#80808a", 14, "middle")
    return svg(W, 1050, "③ 工具放大：模型看說明書，程式執行函式", b)


# ---------- ④ RAG 放大：離線建資料庫、線上搜尋 ----------
def rag():
    """
    把整體架構圖的「④ RAG」放大：上面是離線階段（只跑一次），下面是線上階段（每次問問題），
    兩邊靠中間的 Chroma 接起來。箭頭是資料流動的方向
    """
    W = 1400
    RED = "#f07070"
    b = ""

    # 離線：手冊 PDF → ingest.py → chunks.json → build_index.py → Chroma
    b += group(40, 80, 1320, 210, "離線：把手冊變成資料庫（只在第一次、或手冊更新時跑）", RED)
    b += box(70, 140, 230, 100, "ext", "手冊 PDF", "101 頁，不上傳")
    b += box(360, 140, 280, 100, "code", "ingest.py", "清洗、修表格、切成 61 段")
    b += box(700, 140, 250, 100, "ext", "chunks.json", "text、embed_text、頁碼")
    b += box(1010, 140, 320, 100, "code", "build_index.py", "BGE-M3 轉成 1024 維向量")
    b += arrow([(300, 190), (358, 190)])
    b += arrow([(640, 190), (698, 190)])
    b += arrow([(950, 190), (1008, 190)])

    # 中間：Chroma 向量資料庫（離線寫入、線上查詢）
    b += box(560, 335, 300, 90, "ext", "Chroma 向量資料庫", "61 個向量 + 原文 + 頁碼")
    b += arrow([(1170, 240), (1170, 380), (862, 380)]); b += note(1180, 320, "寫入", size=14)

    # 線上：search_manual → retrieve.py ↔ Chroma → 3 段結果 → 模型
    b += group(40, 470, 1320, 220, "線上：每次問問題（模型呼叫 search_manual 工具時）", RED)
    b += box(70, 540, 260, 100, "code", "tools.py", "search_manual(問題)")
    b += box(390, 540, 280, 100, "code", "retrieve.py", "同一個 BGE-M3 轉向量")
    b += box(730, 540, 280, 100, "ext", "3 段結果", "頁碼、標題、完整原文")
    b += box(1070, 540, 260, 100, "model", "Qwen 模型", "讀 3 段後回答，標頁碼")
    b += arrow([(330, 590), (388, 590)])
    b += arrow([(600, 540), (600, 427)]); b += note(590, 452, "問題向量", anchor="end", size=14)
    b += arrow([(650, 425), (650, 538)]); b += note(660, 452, "最接近的 3 段", size=14)
    b += arrow([(670, 590), (728, 590)])
    b += arrow([(1010, 590), (1068, 590)])

    # 設計重點
    b += note(40, 740, "設計重點", "#e8e8ee", 18)
    b += note(40, 772, "・建資料庫（build_index.py）和搜尋（retrieve.py）必須用同一個 BGE-M3，不同模型的向量無法互相比較；BGE-M3 支援多語言，中文問題也能找到英文手冊", "#c8c8d0", 15)
    b += note(40, 800, "・搜尋用截短 JSON 的 embed_text（讓向量聚焦在說明文字），交給模型的是完整的 text", "#c8c8d0", 15)
    b += note(40, 828, "・每次取 3 段（k = 3），不回傳相似度分數：測試證明分數無法判斷手冊有沒有答案", "#c8c8d0", 15)
    b += note(40, 856, "・模型回答的頁碼，會跟這 3 段的頁碼比對（引用檢查，在 main.py）", "#c8c8d0", 15)

    items = [("code", "你寫的程式"), ("model", "模型"), ("ext", "資料／資料庫")]
    total = sum(26 + 15 * len(l) + 40 for _, l in items) - 40
    x = W / 2 - total / 2
    for kind, label in items:
        fill, stroke, *_ = STYLE[kind]
        b += f'<rect x="{x}" y="886" width="18" height="18" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        b += note(x + 26, 900, label, "#b0b0b8", 15)
        x += 26 + 15 * len(label) + 40
    b += note(W / 2, 930, "箭頭＝資料流動方向", "#80808a", 14, "middle")
    return svg(W, 960, "④ RAG 放大：把手冊變成 agent 查得到的知識", b)


# ---------- 情境 1：查即時狀態 ----------
def scenario1():
    W = 1200
    b = ""
    b += box(720, 90, 300, 84, "model", "Qwen 模型", "經 llm.py：本機 4B 或遠端 35B")
    b += box(40, 300, 180, 90, "user", "使用者", "終端機輸入")
    b += box(330, 300, 250, 90, "code", "main.py", "總管：對話與執行")
    b += box(720, 300, 300, 90, "code", "tools.py", "手腳：工具函式")
    b += box(720, 510, 300, 90, "ext", "模擬伺服器（BMC）", "localhost:8000")
    # 使用者 ↔ main
    b += arrow([(220, 330), (328, 330)]); b += badge(274, 312, "1")
    b += arrow([(330, 362), (222, 362)]); b += badge(274, 380, "10")
    # main ↔ tools
    b += arrow([(580, 330), (718, 330)]); b += badge(650, 312, "4")
    b += arrow([(720, 362), (582, 362)]); b += badge(650, 380, "7")
    # main ↔ Qwen
    b += arrow([(400, 300), (400, 118), (718, 118)]); b += badge(560, 100, "2・8")
    b += arrow([(720, 150), (500, 150), (500, 298)]); b += badge(610, 168, "3・9")
    # tools ↔ BMC
    b += arrow([(830, 390), (830, 508)]); b += badge(830, 450, "5")
    b += arrow([(910, 510), (910, 392)]); b += badge(910, 450, "6")
    b += note(1035, 448, "GET Redfish API", "#80808a", 14)
    b += note(1035, 470, "帳密驗證", "#80808a", 14)
    steps = [
        ("1", "使用者 → main.py", "「現在溫度幾度？」"),
        ("2", "main.py → Qwen", "問題 + 工具說明書 + 規則"),
        ("3", "Qwen → main.py", "請呼叫 get_temperature"),
        ("4", "main.py → tools.py", "執行 get_temperature()"),
        ("5", "tools.py → BMC", "GET .../Sensors/BMC_TEMP"),
        ("6", "BMC → tools.py", "完整 Redfish JSON"),
        ("7", "tools.py → main.py", "只挑 4 個欄位"),
        ("8", "main.py → Qwen", "對話 + 工具結果（說明書、規則再附一次）"),
        ("9", "Qwen → main.py", "最終回答（不再用工具）"),
        ("10", "main.py → 使用者", "顯示回答"),
    ]
    s, end = steps_block(650, "每一步傳了什麼（2～9 是迴圈：Qwen 還要用工具就重複，最多 5 輪）", steps, W)
    b += s + legend(end + 20, W)
    return svg(W, end + 70, "情境 1：查即時狀態——「現在溫度幾度？」", b)


# ---------- 情境 2：查手冊 ----------
def scenario2():
    W = 1300
    b = ""
    b += box(720, 90, 300, 84, "model", "Qwen 模型", "經 llm.py：本機 4B 或遠端 35B")
    b += box(40, 300, 180, 90, "user", "使用者", "終端機輸入")
    b += box(330, 300, 250, 90, "code", "main.py", "總管：對話與執行")
    b += box(720, 300, 300, 90, "code", "tools.py", "search_manual()")
    b += box(720, 510, 300, 90, "code", "retrieve.py", "BGE-M3：問題轉向量")
    b += box(1090, 510, 170, 90, "ext", "Chroma", "61 段手冊向量")
    b += box(330, 470, 250, 110, "warn", "", "")
    b += note(455, 505, "⑪ 記下查到的頁碼", "#ffe2a8", 16, "middle")
    b += note(455, 535, "⑭ 引用檢查", "#ffe2a8", 16, "middle")
    b += note(455, 562, "頁碼不在裡面 → 回答後附上警告", "#e8c27a", 14, "middle")
    b += arrow([(455, 390), (455, 468)], AMBER, dashed=True)
    # 使用者 ↔ main
    b += arrow([(220, 330), (328, 330)]); b += badge(274, 312, "1")
    b += arrow([(330, 362), (222, 362)]); b += badge(274, 380, "15")
    # main ↔ tools
    b += arrow([(580, 330), (718, 330)]); b += badge(650, 312, "4")
    b += arrow([(720, 362), (582, 362)]); b += badge(650, 380, "10")
    # main ↔ Qwen
    b += arrow([(400, 300), (400, 118), (718, 118)]); b += badge(560, 100, "2・12")
    b += arrow([(720, 150), (500, 150), (500, 298)]); b += badge(610, 168, "3・13")
    # tools ↔ retrieve
    b += arrow([(830, 390), (830, 508)]); b += badge(830, 450, "5")
    b += arrow([(910, 510), (910, 392)]); b += badge(910, 450, "9")
    b += badge(745, 512, "6")
    # retrieve ↔ Chroma
    b += arrow([(1020, 540), (1088, 540)]); b += badge(1055, 522, "7")
    b += arrow([(1090, 575), (1022, 575)]); b += badge(1055, 593, "8")
    steps = [
        ("1", "使用者 → main.py", "「溫度超過多少算危險？」"),
        ("2", "main.py → Qwen", "問題 + 工具說明書 + 規則"),
        ("3", "Qwen → main.py", "請呼叫 search_manual(問題)"),
        ("4", "main.py → tools.py", "執行 search_manual()"),
        ("5", "tools.py → retrieve.py", "search(問題, k=3)"),
        ("6", "retrieve.py 內部", "BGE-M3 把問題轉成向量"),
        ("7", "retrieve.py → Chroma", "找最接近的 3 個向量"),
        ("8", "Chroma → retrieve.py", "3 段完整原文 + 頁碼"),
        ("9", "retrieve.py → tools.py", "3 段結果"),
        ("10", "tools.py → main.py", "頁碼、標題、原文（無分數）"),
        ("11", "main.py 內部", "記下頁碼（p.58…）", AMBER),
        ("12", "main.py → Qwen", "對話 + 3 段手冊（說明書、規則再附一次）"),
        ("13", "Qwen → main.py", "「…108°C (p.58)」"),
        ("14", "main.py 內部", "引用檢查", AMBER),
        ("15", "main.py → 使用者", "顯示回答"),
    ]
    s, end = steps_block(650, "每一步傳了什麼（「現在溫度危險嗎？」：第 3 步會同時要求 get_temperature 和 search_manual）", steps, W)
    b += s + legend(end + 20, W)
    return svg(W, end + 70, "情境 2：查手冊——「溫度超過多少算危險？」", b)


# ---------- 情境 3：重開機確認 ----------
def scenario3():
    W = 1200
    b = ""
    b += box(720, 90, 300, 84, "model", "Qwen 模型", "經 llm.py：本機 4B 或遠端 35B")
    b += box(40, 300, 180, 90, "user", "使用者", "終端機輸入")
    b += box(330, 300, 250, 90, "code", "main.py", "總管：對話與執行")
    b += box(720, 300, 300, 90, "code", "tools.py", "reset_system()")
    b += box(720, 530, 300, 90, "ext", "模擬伺服器（BMC）", "localhost:8000")
    # 確認畫面
    b += box(40, 470, 540, 150, "warn", "", "")
    b += note(60, 503, "確認畫面（describe_action 產生的固定文字）", "#ffe2a8", 17)
    b += note(60, 533, "對象：主系統 System_0 的 COMe CPU 與 ASICs（不是 BMC 本身）", "#e8c27a", 15)
    b += note(60, 558, "API ：POST .../ComputerSystem.Reset　參數：PowerCycle", "#e8c27a", 15)
    b += note(60, 583, "影響：主系統斷電後再重新上電", "#e8c27a", 15)
    b += note(60, 608, "輸入 yes 才執行，其他任何輸入都取消", "#ffe2a8", 15)
    b += badge(560, 290, "4", AMBER)
    # 使用者 ↔ main
    b += arrow([(220, 330), (328, 330)]); b += badge(274, 312, "1・8")
    b += arrow([(330, 362), (222, 362)]); b += badge(274, 380, "7・15")
    # main ↔ tools
    b += arrow([(580, 330), (718, 330)]); b += badge(650, 312, "5・9")
    b += arrow([(720, 362), (582, 362)]); b += badge(650, 380, "6・12")
    # main ↔ Qwen
    b += arrow([(400, 300), (400, 118), (718, 118)]); b += badge(560, 100, "2・13")
    b += arrow([(720, 150), (500, 150), (500, 298)]); b += badge(610, 168, "3・14")
    # tools ↔ BMC（只有 yes）
    b += arrow([(830, 390), (830, 528)], AMBER, dashed=True); b += badge(830, 460, "10", AMBER)
    b += arrow([(910, 530), (910, 392)], AMBER, dashed=True); b += badge(910, 460, "11", AMBER)
    b += note(1035, 455, "只有輸入 yes", "#e8c27a", 14)
    b += note(1035, 477, "才會送出", "#e8c27a", 14)
    steps = [
        ("1", "使用者 → main.py", "「幫我把主系統重開」"),
        ("2", "main.py → Qwen", "問題 + 工具說明書 + 規則"),
        ("3", "Qwen → main.py", "請呼叫 reset_system(PowerCycle)"),
        ("4", "main.py 內部", "在需要確認的清單裡？→ 是", AMBER),
        ("5", "main.py → tools.py", "describe_action()"),
        ("6", "tools.py → main.py", "固定文字：對象、API、影響"),
        ("7", "main.py → 使用者", "顯示確認畫面", AMBER),
        ("8", "使用者 → main.py", "輸入 yes 或其他", AMBER),
        ("9", "main.py → tools.py", "yes：執行 reset_system()"),
        ("10", "tools.py → BMC", "POST .../ComputerSystem.Reset", AMBER),
        ("11", "BMC → tools.py", "Accepted", AMBER),
        ("12", "tools.py → main.py", "executed: true"),
        ("13", "main.py → Qwen", "對話 + 結果或「使用者取消」（再附說明書）"),
        ("14", "Qwen → main.py", "「已執行」或「已取消」"),
        ("15", "main.py → 使用者", "顯示回答"),
    ]
    s, end = steps_block(670, "每一步傳了什麼（輸入其他內容時，跳過 9～12，BMC 完全不會收到請求）", steps, W)
    b += s + legend(end + 20, W)
    return svg(W, end + 70, "情境 3：執行操作——「幫我把主系統重開」", b)


# 檔名分三類，一看就知道是哪一種圖：
#   arch-     架構：有哪些組成部分、各部分裡面有什麼（編號 1～4 對應整體架構圖的 ①～④）
#   flow-     流程：平常一個問題怎麼跑
#   scenario- 情境：三個具體例子的執行順序
DIAGRAMS = [
    ("arch-0-overview", overview), ("arch-1-core", core), ("arch-2-model", model),
    ("arch-3-tools", tools), ("arch-4-rag", rag),
    ("flow-runtime", runtime),
    ("scenario-1-realtime", scenario1), ("scenario-2-manual", scenario2), ("scenario-3-reset", scenario3),
]
for name, fn in DIAGRAMS:
    (OUT / f"{name}.svg").write_text(fn(), encoding="utf-8")
    print("wrote", name)