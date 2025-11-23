"""快速测试API连接"""
from anthropic import Anthropic
from dotenv import load_dotenv
import os

load_dotenv()

api_key = os.getenv("ANTHROPIC_API_KEY")
if not api_key:
    print("错误: 未找到API密钥")
    exit(1)

print(f"API密钥已加载 (长度: {len(api_key)})")
print("正在测试API连接...")

try:
    client = Anthropic(api_key=api_key)
    response = client.messages.create(
        model="claude-3-haiku-20240307",
        max_tokens=20,
        messages=[{"role": "user", "content": "Say hello"}]
    )
    print("✅ API连接成功！")
    print(f"响应: {response.content[0].text}")
except Exception as e:
    print(f"❌ API连接失败: {e}")

