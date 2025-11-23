"""测试API密钥"""
import sys
import io
# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from anthropic import Anthropic
from dotenv import load_dotenv
import os

load_dotenv()

api_key = os.getenv("ANTHROPIC_API_KEY")

if not api_key:
    print("错误: 未找到API密钥")
    exit(1)

print(f"API密钥长度: {len(api_key)}")
print(f"API密钥前30字符: {api_key[:30]}...")
print(f"API密钥后10字符: ...{api_key[-10:]}")

try:
    client = Anthropic(api_key=api_key)
    print("\n正在测试API连接...")
    response = client.messages.create(
        model="claude-3-haiku-20240307",
        max_tokens=20,
        messages=[{"role": "user", "content": "Say hello"}]
    )
    print("✅ API连接成功！")
    print(f"响应: {response.content[0].text}")
except Exception as e:
    print(f"\n❌ API连接失败: {e}")
    print("\n请检查：")
    print("1. API密钥是否正确（从 https://console.anthropic.com/ 获取）")
    print("2. API密钥是否有效（未过期、未被撤销）")
    print("3. 账户是否有足够的额度")

