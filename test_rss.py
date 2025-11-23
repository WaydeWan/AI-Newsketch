"""测试RSS源是否可访问"""
import feedparser
import sys
import io

# 修复Windows控制台编码
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

RSS_FEEDS = {
    "politics": ["https://feeds.bbci.co.uk/news/politics/rss.xml"],
    "finance": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    ],
    "crypto": [
        "https://cointelegraph.com/rss",
        "https://decrypt.co/feed",
    ],
    "entertainment": ["https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"],
    "health": [
        "https://feeds.bbci.co.uk/news/health/rss.xml",
        "https://www.healthline.com/health-news/rss",
    ],
}

print("=" * 60)
print("测试RSS源连接...")
print("=" * 60)

for domain, feeds in RSS_FEEDS.items():
    print(f"\n【{domain.upper()}】")
    for feed_url in feeds:
        try:
            print(f"  测试: {feed_url}")
            feed = feedparser.parse(feed_url)
            if feed.entries:
                print(f"  ✅ 成功 - 找到 {len(feed.entries)} 条新闻")
                if feed.entries:
                    print(f"  最新标题: {feed.entries[0].get('title', 'N/A')[:60]}...")
            else:
                print(f"  ⚠️  可访问但无内容")
        except Exception as e:
            print(f"  ❌ 失败: {str(e)[:80]}")

print("\n" + "=" * 60)
print("测试完成")
print("=" * 60)

