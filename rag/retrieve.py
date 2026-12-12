"""
retrieve.py：輸入問題，從 Chroma 找出手冊中最相關的段落

整體流程：
    使用者問題（中文或英文）
        ↓ 1. 用 BGE-M3 把問題轉成 1024 維向量（跟 build_index.py 用同一個模型）
        ↓ 2. 在 Chroma 裡找跟問題向量最接近的前 k 段
        ↓ 3. 回傳每段的完整原文、標題、頁碼、相似度分數
    之後（2-3）main.py 會把這些段落交給 Qwen，請它根據段落回答並標出頁碼

這支程式有兩種用法：
    1. 被其他程式 import：from rag.retrieve import search
    2. 直接執行看搜尋結果：
         python rag/retrieve.py                      → 跑內建的測試問題
         python rag/retrieve.py "溫度超過多少算危險？"   → 搜尋你輸入的問題
"""

import os
import sys
from pathlib import Path

# 不要每次載入模型都連到 Hugging Face 確認有沒有新版本，直接用電腦裡已下載的模型
# 好處：省 1～2 秒，也不會出現 HF_TOKEN 警告，沒有網路也能用
# 注意：這行一定要放在 import sentence_transformers 之前，
#       因為 Hugging Face 的套件在被 import 的那一刻就會讀取這個設定
# 前提：模型已經下載過（執行過 build_index.py）。如果是新電腦還沒下載，
#       要先執行 build_index.py，它沒有這個設定，會正常下載模型
# setdefault：如果你在終端機已經自己設定過這個值，就以你的設定為準
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import chromadb
from sentence_transformers import SentenceTransformer

# ===== 設定（要跟 build_index.py 一致）=====

# Chroma 資料庫資料夾，由 build_index.py 產生
# 用「這個檔案的位置」算出路徑（rag/ 的上一層就是專案根目錄），
# 不管從哪個資料夾執行、或被 agent/tools.py 匯入，都找得到資料庫。
# 如果寫成 Path("data/chroma")，只有在專案根目錄執行時才找得到
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "chroma"

# collection 名稱，要跟 build_index.py 建立時用的一樣
COLLECTION_NAME = "bmc_manual"

# 一定要跟 build_index.py 用同一個模型。
# 不同模型產生的向量就像不同語言，彼此無法比較
MODEL_NAME = "BAAI/bge-m3"

# 預設回傳前幾段。3 段是常見的起點：
# 太少可能漏掉答案，太多會塞給 Qwen 太多不相關內容，也會變慢
DEFAULT_K = 3

# ===== 模型和資料庫只載入一次 =====
# 載入 BGE-M3 要好幾秒。如果每次 search() 都重新載入，每個問題都要多等好幾秒。
# 所以第一次用到時才載入，存在這兩個變數裡，之後重複使用
_model = None
_collection = None


def _load():
    """第一次呼叫時載入模型和資料庫，之後直接回傳已載入的"""
    global _model, _collection
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    if _collection is None:
        if not DB_PATH.exists():
            # 提早給出明確的錯誤訊息，比 Chroma 自己丟出的錯誤好懂
            raise FileNotFoundError(f"找不到 {DB_PATH}，請先執行 python rag/build_index.py")
        client = chromadb.PersistentClient(path=str(DB_PATH))
        _collection = client.get_collection(COLLECTION_NAME)
    return _model, _collection


def search(question, k=DEFAULT_K):
    """
    搜尋跟問題最相關的 k 段手冊內容

    回傳：list，每個元素是一個 dict，依相似度由高到低排序
        {
          "title":   "Show Temperature Sensor Information",
          "page":    58,
          "section": "Temperature Sensor",
          "text":    "完整原文...",
          "score":   0.62    ← 相似度，越接近 1 越像
        }
    """
    model, collection = _load()

    # 把問題轉成向量。normalize_embeddings=True 要跟 build_index.py 一致，
    # 兩邊的向量長度都調成 1，比較才公平
    # 注意 encode 收的是 list，所以把單一問題包成 [question]，回傳後再取 [0]
    query_vector = model.encode([question], normalize_embeddings=True)[0]

    result = collection.query(
        query_embeddings=[query_vector.tolist()],
        n_results=k,
        # 要 Chroma 一併回傳原文、標題頁碼、距離
        include=["documents", "metadatas", "distances"],
    )

    # Chroma 支援一次查多個問題，所以結果是「每個問題一個 list」的兩層結構。
    # 我們只查一個問題，所以都取 [0]
    hits = []
    for doc, meta, dist in zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        hits.append({
            "title": meta["title"],
            "page": meta["page"],
            "section": meta["section"],
            "text": doc,
            # Chroma 回傳的是 cosine「距離」（越小越像），
            # 換成「相似度」（越大越像）比較直覺：相似度 = 1 - 距離
            "score": round(1 - dist, 3),
        })
    return hits


def show(question, k=DEFAULT_K):
    """印出搜尋結果，方便人工檢查"""
    print(f"\n問題：{question}")
    for rank, hit in enumerate(search(question, k), start=1):
        # 只印原文前 100 字當預覽，換行改成空格，比較好讀
        preview = hit["text"][:100].replace("\n", " ")
        print(f"  {rank}. [{hit['score']:.3f}] p.{hit['page']} {hit['title']}")
        print(f"       {preview}...")


# 內建測試問題：前 5 題手冊裡有答案，後 2 題手冊裡沒有。
# 目的是觀察分數：有答案的問題分數大概多少、沒答案的又是多少，
# 2-3 要靠這個差距設定「分數低於多少就回答找不到」的門檻
TEST_QUESTIONS = [
    "BMC 的預設密碼是什麼？",
    "溫度超過多少算危險？",
    "韌體更新失敗要怎麼處理？",
    "偵測到漏水該怎麼辦？",
    "怎麼重新啟動 BMC？",
    "今天台北天氣如何？",
    "怎麼設定 Wi-Fi 密碼？",
]


if __name__ == "__main__":
    # sys.argv 是執行時輸入的參數，sys.argv[0] 是程式名稱本身
    # 有輸入問題就搜那個問題，沒有就跑內建的測試問題
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        for q in TEST_QUESTIONS:
            show(q)