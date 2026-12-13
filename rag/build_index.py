"""
build_index.py：把手冊段落轉成向量，存進 Chroma 向量資料庫

整體流程：
    data/chunks.json（ingest.py 產生的 61 段）
        ↓ 1. 讀進來
        ↓ 2. 用 BGE-M3 把每段的「context + embed_text」轉成 1024 維向量
        ↓ 3. 存進 Chroma：向量 + 完整原文 text + 標題/頁碼
    data/chroma/（向量資料庫資料夾）
        ↓ 4. 檢查：數量對不對、每段能不能用自己的向量找回自己

什麼時候要跑：只有手冊換版本、或 ingest.py 的切法改了才要重跑。
平常提問不用跑這支，提問用的是 retrieve.py。

執行方式（在專案根目錄）：
    python rag/build_index.py
"""

import json
import time
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

# ===== 設定 =====

# 專案根目錄：用「這個檔案的位置」往上一層算出來（rag/ 的上一層）。
# 這樣不管從哪個資料夾執行都找得到 data/；寫成 Path("data/...") 的話，只有在專案根目錄執行才找得到
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 輸入：ingest.py 切好的段落
CHUNKS_PATH = PROJECT_ROOT / "data" / "chunks.json"

# 輸出：Chroma 資料庫存放的資料夾（已加進 .gitignore，裡面有手冊原文）
# 要跟 rag/retrieve.py 的 DB_PATH 是同一個位置
DB_PATH = PROJECT_ROOT / "data" / "chroma"

# 資料庫裡的「表格」名稱。一個 Chroma 資料庫可以放很多 collection，
# 以後如果加入其他手冊，可以各自一個 collection，或放在同一個用 metadata 區分
COLLECTION_NAME = "bmc_manual"

# embedding 模型：BGE-M3 支援中英文等 100 多種語言，
# 所以使用者用中文問，也能找到英文手冊的段落
# 第一次執行會從 Hugging Face 下載約 2.2 GB，之後會用電腦裡的快取
MODEL_NAME = "BAAI/bge-m3"

# 是否在每段前面加上 context（「手冊名 > 章節 > 標題（頁碼）」）再做 embedding
# 這是 Anthropic 提出的 Contextual Retrieval 做法，讓每段帶有「我在哪裡」的資訊
# 實驗 1（compare_context.py）會比較加跟不加的差別，目前先預設加上
USE_CONTEXT = True


def load_chunks(path):
    """讀取 chunks.json，回傳段落清單（每段是一個 dict）"""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def make_embed_inputs(chunks):
    """
    決定每段「拿什麼文字去轉向量」

    為什麼用 embed_text 而不是 text：
        text 是完整原文，有些段落包含很長的 JSON 範例（最長 4000 多字元），
        JSON 裡大多是括號和欄位名，會稀釋這段真正在講的主題，讓搜尋變不準。
        embed_text 是 ingest.py 截短 JSON 後的版本，專門給搜尋用。
        完整的 text 另外存進資料庫，回答時交給 Qwen，所以不會遺失資訊。
    """
    if USE_CONTEXT:
        return [c["context"] + "\n" + c["embed_text"] for c in chunks]
    return [c["embed_text"] for c in chunks]


def embed(texts):
    """用 BGE-M3 把一串文字轉成向量，回傳 numpy 陣列，形狀是（段數, 1024）"""
    print(f"載入模型 {MODEL_NAME}（第一次會下載，請稍等）...")
    model = SentenceTransformer(MODEL_NAME)
    # M1 Mac 上 sentence-transformers 會自動使用 GPU（mps），這行印出來確認
    print(f"模型使用的裝置：{model.device}")

    start = time.time()
    vectors = model.encode(
        texts,
        # 一次處理 8 段。越大越快但越吃記憶體，16GB 的 M1 用 8 比較保險
        batch_size=8,
        # 把每個向量的長度調成 1。之後比較相似度時用 cosine，
        # 長度一致的話，相似度只取決於「方向」，也就是語意，不受文字長短影響
        normalize_embeddings=True,
        # 顯示進度條，61 段大約幾十秒
        show_progress_bar=True,
    )
    print(f"轉換完成：{len(texts)} 段，每段 {vectors.shape[1]} 維，花了 {time.time() - start:.1f} 秒")
    return vectors


def save_to_chroma(chunks, vectors):
    """把向量、原文、標題頁碼存進 Chroma，回傳 collection 物件"""
    # PersistentClient：資料存成檔案（data/chroma/），程式結束後還在，
    # retrieve.py 下次可以直接讀，不用重新轉向量
    client = chromadb.PersistentClient(path=str(DB_PATH))

    # 如果之前建過同名的 collection，先刪掉再重建。
    # 不刪的話，重跑時新舊資料會混在一起，或因為 id 重複而出錯
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)
        print(f"已刪除舊的 collection：{COLLECTION_NAME}")

    collection = client.create_collection(
        name=COLLECTION_NAME,
        # 用 cosine 距離比較向量（距離 = 1 - 相似度，越小越像）
        # Chroma 預設是 l2（直線距離），BGE-M3 官方建議用 cosine
        configuration={"hnsw": {"space": "cosine"}},
    )

    collection.add(
        # 每段的唯一編號，chunk-000 到 chunk-060。補零是為了排序時順序正確
        ids=[f"chunk-{i:03d}" for i in range(len(chunks))],
        # 我們自己算好的向量。如果不給，Chroma 會用它內建的英文小模型自己算，
        # 那個模型看不懂中文，所以一定要自己給
        embeddings=vectors.tolist(),
        # documents 存「完整原文 text」，這是搜尋到之後要交給 Qwen 讀的內容
        # 注意：向量是用 embed_text 算的，但這裡存的是 text，兩者刻意不同
        documents=[c["text"] for c in chunks],
        # metadata 存附加資訊，回答時要引用「出自第幾頁、哪個章節」
        metadatas=[
            {"title": c["title"], "page": c["page"], "section": c["section"]}
            for c in chunks
        ],
    )
    return collection


def check(collection, chunks, vectors):
    """
    建完後的兩項檢查，確保資料庫沒有建錯

    檢查 1：數量。資料庫裡的段數要等於 chunks.json 的段數
    檢查 2：自我搜尋。拿每一段自己的向量去搜尋，第 1 名應該就是它自己。
           如果不是，代表 id、向量、原文的對應關係亂掉了（例如順序錯位）
    """
    print("\n建立後檢查：")

    count = collection.count()
    mark = "✅" if count == len(chunks) else "❌"
    print(f"  {mark} 段數：chunks.json {len(chunks)} 段，資料庫 {count} 段")

    # 一次查全部 61 個向量，每個只取第 1 名
    result = collection.query(query_embeddings=vectors.tolist(), n_results=1)
    wrong = [
        (i, chunks[i]["title"], result["metadatas"][i][0]["title"])
        for i in range(len(chunks))
        if result["ids"][i][0] != f"chunk-{i:03d}"
    ]
    if wrong:
        print(f"  ❌ 自我搜尋：{len(wrong)} 段找不回自己")
        for i, expected, got in wrong:
            print(f"     chunk-{i:03d} {expected} → 找到的是 {got}")
    else:
        print(f"  ✅ 自我搜尋：{len(chunks)} 段都能找回自己")

    # 確認存進去的是完整原文，不是截短的版本
    stored = collection.get(ids=["chunk-000"])["documents"][0]
    mark = "✅" if stored == chunks[0]["text"] else "❌"
    print(f"  {mark} 資料庫存的是完整原文 text（不是截短的 embed_text）")


def main():
    chunks = load_chunks(CHUNKS_PATH)
    print(f"讀取 {CHUNKS_PATH.relative_to(PROJECT_ROOT)}：{len(chunks)} 段")

    texts = make_embed_inputs(chunks)
    vectors = embed(texts)

    collection = save_to_chroma(chunks, vectors)
    print(f"已存入 {DB_PATH.relative_to(PROJECT_ROOT)}/，collection 名稱：{COLLECTION_NAME}")

    check(collection, chunks, vectors)


if __name__ == "__main__":
    main()