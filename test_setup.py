"""
快速测试脚本 - 验证环境配置是否正确
"""
import os
import sys
import io

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def test_imports():
    """测试依赖包是否安装"""
    print("🔍 检查依赖包...")
    required_packages = [
        "fastapi",
        "uvicorn",
        "feedparser",
        "anthropic",
        "beautifulsoup4",
        "dotenv"
    ]
    
    missing = []
    for package in required_packages:
        try:
            if package == "dotenv":
                __import__("dotenv")
            else:
                __import__(package)
            print(f"  ✅ {package}")
        except ImportError:
            print(f"  ❌ {package} - 未安装")
            missing.append(package)
    
    if missing:
        print(f"\n⚠️  缺少依赖包: {', '.join(missing)}")
        print("请运行: pip install -r requirements.txt")
        return False
    return True

def test_api_key():
    """测试API密钥配置"""
    print("\n🔑 检查API密钥...")
    from dotenv import load_dotenv
    load_dotenv()
    
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("  ❌ ANTHROPIC_API_KEY 未设置")
        print("  请创建 .env 文件并添加: ANTHROPIC_API_KEY=your_key_here")
        return False
    elif api_key == "your_api_key_here":
        print("  ❌ API密钥未正确配置（仍为示例值）")
        return False
    else:
        print(f"  ✅ API密钥已配置 (长度: {len(api_key)} 字符)")
        return True

def test_rss_feeds():
    """测试RSS源是否可访问"""
    print("\n📡 测试RSS源连接...")
    import feedparser
    
    test_feeds = [
        ("BBC Politics", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
        ("Reuters Business", "https://feeds.reuters.com/reuters/businessNews"),
    ]
    
    all_ok = True
    for name, url in test_feeds:
        try:
            feed = feedparser.parse(url)
            if feed.entries:
                print(f"  ✅ {name} - 可访问 ({len(feed.entries)} 条)")
            else:
                print(f"  ⚠️  {name} - 可访问但无内容")
        except Exception as e:
            print(f"  ❌ {name} - 连接失败: {str(e)[:50]}")
            all_ok = False
    
    return all_ok

def test_claude_api():
    """测试Claude API连接"""
    print("\n🤖 测试Claude API...")
    try:
        from anthropic import Anthropic
        from dotenv import load_dotenv
        load_dotenv()
        
        client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        # 简单测试调用
        message = client.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=10,
            messages=[{"role": "user", "content": "Say 'test'"}]
        )
        print("  ✅ Claude API 连接成功")
        return True
    except Exception as e:
        print(f"  ❌ Claude API 连接失败: {str(e)[:100]}")
        return False

def main():
    print("=" * 50)
    print("News Brief AI - 环境测试")
    print("=" * 50)
    
    results = []
    results.append(("依赖包", test_imports()))
    results.append(("API密钥", test_api_key()))
    results.append(("RSS源", test_rss_feeds()))
    
    # 只有在前三项都通过时才测试API
    if all(r[1] for r in results):
        results.append(("Claude API", test_claude_api()))
    
    print("\n" + "=" * 50)
    print("测试结果汇总:")
    print("=" * 50)
    
    for name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"{name}: {status}")
    
    all_passed = all(r[1] for r in results)
    
    print("\n" + "=" * 50)
    if all_passed:
        print("🎉 所有测试通过！可以运行 python main.py 启动服务")
    else:
        print("⚠️  部分测试失败，请根据上述提示修复问题")
    print("=" * 50)
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())

