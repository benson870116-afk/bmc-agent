"""
make_diagrams.py：產生 docs/architecture.md 用的流程圖（docs/images/*.svg）

執行方式（在專案根目錄）：
    python docs/make_diagrams.py

每張圖由三種元素組成：
    box()    方塊（角色），kind 決定顏色：user、code、model、ext、warn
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


# ---------- 情境 1：查即時狀態 ----------
def scenario1():
    W = 1200
    b = ""
    b += box(720, 90, 300, 84, "model", "Qwen 模型", "經 llm.py：本機 4B 或遠端 35B")
    b += box(40, 300, 180, 90, "user", "使用者", "終端機輸入")
    b += box(330, 300, 250, 90, "code", "main.py", "總管：對話與執行")
    b += box(720, 300, 300, 90, "code", "tools.py", "手腳：工具函式")
    b += box(720, 510, 300, 90, "ext", "假 BMC 伺服器", "localhost:8000")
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
        ("8", "main.py → Qwen", "對話 + 工具結果"),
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
        ("12", "main.py → Qwen", "對話 + 3 段手冊"),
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
    b += box(720, 530, 300, 90, "ext", "假 BMC 伺服器", "localhost:8000")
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
        ("13", "main.py → Qwen", "對話 + 結果（或「使用者取消」）"),
        ("14", "Qwen → main.py", "「已執行」或「已取消」"),
        ("15", "main.py → 使用者", "顯示回答"),
    ]
    s, end = steps_block(670, "每一步傳了什麼（輸入其他內容時，跳過 9～12，BMC 完全不會收到請求）", steps, W)
    b += s + legend(end + 20, W)
    return svg(W, end + 70, "情境 3：執行操作——「幫我把主系統重開」", b)


for name, fn in [("flow-1-realtime", scenario1), ("flow-2-manual", scenario2), ("flow-3-reset", scenario3)]:
    (OUT / f"{name}.svg").write_text(fn(), encoding="utf-8")
    print("wrote", name)