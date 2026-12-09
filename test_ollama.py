import ollama

response = ollama.chat(
    model="qwen3.5:4b",
    messages=[
        {"role": "system", "content": "你是 NVIDIA 交換器 BMC 的技術支援助理，用繁體中文簡潔回答。"},
        {"role": "user", "content": "用一句話介紹 BMC 是什麼"},
    ],
    think=False,
)
print(response["message"]["content"])