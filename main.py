"""
AI Newsketcher - Intelligent News Summarization System
Single-file backend implementation with all core features
"""
import os
import re
import json
import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from urllib.parse import urlparse, parse_qs

import feedparser
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from bs4 import BeautifulSoup
# Use html.parser, no lxml needed
from anthropic import Anthropic
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# 初始化
app = FastAPI(title="AI Newsketcher")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Claude client
api_key = os.getenv("ANTHROPIC_API_KEY")
if not api_key:
    raise ValueError("ANTHROPIC_API_KEY not found in environment variables. Please create a .env file with your API key.")
anthropic_client = Anthropic(api_key=api_key)

# Progress tracking (for progress bar)
progress_store = {}

# RSS feed configuration - Major US media sources by domain
RSS_FEEDS = {
    "politics": [
        "https://feeds.reuters.com/reuters/politicsNews",  # Reuters Politics
        "https://www.politico.com/rss/politicopicks.xml",  # Politico
        "https://www.theguardian.com/us-news/rss",  # The Guardian US
    ],
    "finance": [
        "https://feeds.reuters.com/reuters/businessNews",  # Reuters Business
        "https://www.wsj.com/xml/rss/3_7085.xml",  # Wall Street Journal
        "https://www.cnbc.com/id/100003114/device/rss/rss.html",  # CNBC Business
    ],
    "entertainment": [
        "https://variety.com/feed/",  # Variety
        "https://www.hollywoodreporter.com/feed/",  # The Hollywood Reporter
        "https://ew.com/feed/",  # Entertainment Weekly
    ],
    "health": [
        "https://www.statnews.com/feed/",  # STAT News
        "https://www.medicalnewstoday.com/rss",  # Medical News Today
        "https://www.healthline.com/health-news/rss",  # Healthline
    ],
}

# Domain emoji and description
DOMAIN_INFO = {
    "politics": {"emoji": "🏛️", "name": "Politics"},
    "finance": {"emoji": "💰", "name": "Finance"},
    "entertainment": {"emoji": "🎬", "name": "Entertainment"},
    "health": {"emoji": "🏥", "name": "Health"},
}

# Initialize database
def init_db():
    """Initialize SQLite database"""
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            type TEXT NOT NULL,
            record_type TEXT NOT NULL DEFAULT 'daily',
            domain TEXT NOT NULL,
            content TEXT NOT NULL,
            article_count INTEGER,
            created_at TEXT NOT NULL
        )
    """)
    # Add record_type column if it doesn't exist
    try:
        cursor.execute("ALTER TABLE summaries ADD COLUMN record_type TEXT DEFAULT 'daily'")
    except:
        pass  # Column already exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            url TEXT UNIQUE NOT NULL,
            summary TEXT,
            domain TEXT,
            published_time TEXT,
            content_hash TEXT,
            created_at TEXT NOT NULL
        )
    """)
    # Custom domains table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS custom_domains (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain_name TEXT UNIQUE NOT NULL,
            feeds TEXT NOT NULL,
            emoji TEXT DEFAULT '📰',
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

init_db()


def clean_html(text: str) -> str:
    """Clean HTML tags"""
    if not text:
        return ""
    soup = BeautifulSoup(text, "html.parser")
    return soup.get_text().strip()


def normalize_url(url: str) -> str:
    """Normalize URL (remove tracking parameters)"""
    try:
        parsed = urlparse(url)
        # Remove common tracking parameters
        query_params = parse_qs(parsed.query)
        filtered_params = {k: v for k, v in query_params.items() 
                          if not k.startswith(('utm_', 'ref', 'source'))}
        new_query = "&".join(f"{k}={v[0]}" for k, v in filtered_params.items())
        new_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        if new_query:
            new_url += f"?{new_query}"
        return new_url
    except:
        return url


def calculate_similarity(title1: str, title2: str) -> float:
    """Calculate title similarity (simple version)"""
    words1 = set(re.findall(r'\w+', title1.lower()))
    words2 = set(re.findall(r'\w+', title2.lower()))
    if not words1 or not words2:
        return 0.0
    intersection = words1 & words2
    union = words1 | words2
    return len(intersection) / len(union) if union else 0.0


def get_domain_feeds(domain: str) -> List[str]:
    """Get RSS feeds for a domain (supports custom domains)"""
    # First check if it's a built-in domain
    if domain in RSS_FEEDS:
        return RSS_FEEDS[domain]
    
    # Check custom domains
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    cursor.execute("SELECT feeds FROM custom_domains WHERE domain_name = ?", (domain,))
    row = cursor.fetchone()
    conn.close()
    
    if row:
        import json
        return json.loads(row[0])
    
    return []


def collect_news(domain: str, max_articles: int = None) -> List[Dict]:
    """Collect news for a specific domain"""
    articles = []
    feeds = get_domain_feeds(domain)
    
    if not feeds:
        return articles
    
    for feed_url in feeds:
        try:
            feed = feedparser.parse(feed_url)
            # If no limit, collect all entries
            entries = feed.entries[:max_articles] if max_articles else feed.entries
            for entry in entries:
                title = clean_html(entry.get("title", ""))
                link = normalize_url(entry.get("link", ""))
                summary = clean_html(entry.get("summary", ""))
                
                # Parse publication time
                published_time = None
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    published_time = datetime(*entry.published_parsed[:6]).isoformat()
                elif hasattr(entry, "updated_parsed") and entry.updated_parsed:
                    published_time = datetime(*entry.updated_parsed[:6]).isoformat()
                
                if title and link:
                    articles.append({
                        "title": title,
                        "url": link,
                        "summary": summary[:500] if summary else "",  # Limit summary length
                        "published_time": published_time,
                        "source": feed.feed.get("title", "Unknown"),
                    })
        except Exception as e:
            print(f"Error fetching {feed_url}: {e}")
            continue
    
    return articles


def deduplicate_articles(articles: List[Dict]) -> List[Dict]:
    """Deduplicate articles based on URL and title similarity"""
    seen_urls = set()
    seen_titles = []
    unique_articles = []
    
    for article in articles:
        url = article["url"]
        title = article["title"]
        
        # URL deduplication
        if url in seen_urls:
            continue
        seen_urls.add(url)
        
        # Title similarity deduplication
        is_duplicate = False
        for seen_title in seen_titles:
            if calculate_similarity(title, seen_title) > 0.8:
                is_duplicate = True
                break
        
        if not is_duplicate:
            seen_titles.append(title)
            unique_articles.append(article)
    
    return unique_articles


def filter_recent_articles(articles: List[Dict], hours: int = 48) -> List[Dict]:
    """Filter articles from the last N hours"""
    cutoff_time = datetime.now() - timedelta(hours=hours)
    recent_articles = []
    
    for article in articles:
        pub_time = article.get("published_time")
        if pub_time:
            try:
                article_time = datetime.fromisoformat(pub_time.replace("Z", "+00:00"))
                if article_time.replace(tzinfo=None) >= cutoff_time:
                    recent_articles.append(article)
            except:
                # If time parsing fails, keep the article
                recent_articles.append(article)
        else:
            # If no time information, keep the article
            recent_articles.append(article)
    
    return recent_articles


def filter_articles_by_time_range(articles: List[Dict], start_time: datetime, end_time: datetime) -> List[Dict]:
    """Filter articles by time range"""
    filtered_articles = []
    
    for article in articles:
        pub_time = article.get("published_time")
        if pub_time:
            try:
                article_time = datetime.fromisoformat(pub_time.replace("Z", "+00:00")).replace(tzinfo=None)
                if start_time <= article_time <= end_time:
                    filtered_articles.append(article)
            except:
                # If time parsing fails, skip
                continue
        else:
            # If no time information, skip (time range filtering requires accurate time)
            continue
    
    return filtered_articles


def get_time_range_for_briefing(briefing_type: str) -> tuple:
    """Get time range for morning/evening/realtime news"""
    now = datetime.now()
    today_6am = now.replace(hour=6, minute=0, second=0, microsecond=0)
    today_6pm = now.replace(hour=18, minute=0, second=0, microsecond=0)
    
    if briefing_type == "morning":
        # Morning briefing: yesterday 18:00 to today 6:00
        yesterday_6pm = (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
        start_time = yesterday_6pm
        end_time = today_6am
    elif briefing_type == "evening":
        # Evening briefing: today 6:00 to 18:00
        start_time = today_6am
        end_time = today_6pm
    elif briefing_type == "realtime":
        # Realtime news: last 6 hours
        start_time = now - timedelta(hours=6)
        end_time = now
    else:
        # Default: last 48 hours
        start_time = now - timedelta(hours=48)
        end_time = now
    
    return start_time, end_time


def format_articles_for_prompt(articles: List[Dict]) -> str:
    """Format article list for prompt"""
    formatted = []
    # No longer limit quantity, use all articles
    for i, article in enumerate(articles, 1):
        title = article["title"]
        summary = article.get("summary", "")[:300]  # Limit summary length
        source = article.get("source", "Unknown")
        time = article.get("published_time", "Unknown time")
        
        formatted.append(f"""
{i}. **Title**: {title}
   **Summary**: {summary if summary else "No summary available"}
   **Source**: {source}
   **Time**: {time}
""")
    return "\n".join(formatted)


def get_domain_prompt(domain: str) -> str:
    """Get domain-specific prompt"""
    prompts = {
        "politics": """
- Emphasize policy changes, legislative updates, and international relations
- Highlight impacts on citizens and governance
- Note any significant political developments or controversies
- Include relevant context about political parties, leaders, or institutions
""",
        "finance": """
- Emphasize market movements, economic indicators, and financial data
- Include specific numbers: stock prices, percentages, currency rates
- Highlight corporate earnings, mergers, or major business decisions
- Note regulatory changes affecting markets
""",
        "crypto": """
- Emphasize price movements, market trends, and regulatory news
- Include specific cryptocurrency prices, market cap changes, or trading volumes
- Highlight new projects, protocol updates, or technological developments
- Note regulatory changes, exchange news, or institutional adoption
""",
        "entertainment": """
- Emphasize major releases, celebrity news, and industry events
- Highlight box office numbers, streaming metrics, or ratings
- Include award shows, premieres, or significant cultural moments
- Note industry trends and shifts in entertainment consumption
""",
        "health": """
- Emphasize medical breakthroughs, research findings, and public health updates
- Include specific study results, statistics, or health data
- Highlight FDA approvals, clinical trials, or treatment advances
- Note public health warnings or recommendations
""",
    }
    return prompts.get(domain, "")


def summarize_news(articles: List[Dict], domain: str, briefing_type: str = "morning", detail_level: str = "standard") -> str:
    """Generate news summary using Claude API
    
    Args:
        articles: List of articles
        domain: Domain name
        briefing_type: Briefing type (morning/evening/realtime)
        detail_level: Detail level (concise/standard/detailed)
    """
    if not articles:
        return f"No recent news articles found for {domain}."
    
    # Get domain info (supports custom domains)
    domain_info = DOMAIN_INFO.get(domain, {"emoji": "📰", "name": domain.title()})
    domain_name = domain_info["name"]
    domain_emoji = domain_info.get("emoji", "📰")
    
    # Set word count requirement based on detail level
    word_limits = {
        "concise": "100-150 words",
        "standard": "200-300 words",
        "detailed": "400-500 words"
    }
    word_limit = word_limits.get(detail_level, "200-300 words")
    
    # Build prompt
    articles_text = format_articles_for_prompt(articles)
    domain_prompt = get_domain_prompt(domain)
    
    system_prompt = """You are a professional news editor creating a daily news summary. 
Write concise, well-structured summaries in clear, professional English."""
    
    user_prompt = f"""**Task**: Summarize the following news articles from the {domain_name} domain for today's {briefing_type} briefing.

**Articles** ({len(articles)} articles):
{articles_text}

**Requirements**:
1. Create a concise, well-structured summary ({word_limit})
2. Highlight the 3-5 most important stories
3. Include key facts, numbers, and implications
4. Write in clear, professional English
5. Focus on what matters most to readers
6. Avoid redundancy and fluff

**Format**: Output in Markdown format with:
- A brief overview paragraph
- Bullet points or numbered list for key stories
- Clear section headers if needed

**Domain-specific focus for {domain_name}**:
{domain_prompt}

Please provide the summary now."""
    
    try:
        message = anthropic_client.messages.create(
            model="claude-3-haiku-20240307",  # Use haiku to control costs
            max_tokens=2000,
            temperature=0.3,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}]
        )
        
        summary = message.content[0].text
        return summary
    except Exception as e:
        return f"Error generating summary: {str(e)}"


def get_cached_summary(date: str, briefing_type: str, domain: str, record_type: str) -> Optional[Dict]:
    """Get cached summary from database"""
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT content, article_count, created_at
        FROM summaries
        WHERE date = ? AND type = ? AND record_type = ? AND domain = ?
        ORDER BY created_at DESC
        LIMIT 1
    """, (date, briefing_type, record_type, domain))
    
    row = cursor.fetchone()
    conn.close()
    
    if row:
        return {
            "summary": row[0],
            "article_count": row[1],
            "created_at": row[2]
        }
    return None


def save_summary(date: str, briefing_type: str, domain: str, content: str, article_count: int, record_type: str = "daily"):
    """Save summary to database
    For daily type records, if a record for the same day, type, and domain exists, update instead of insert
    For realtime type records, always insert new records (preserve history)
    """
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    
    if record_type == "daily":
        # For daily type, check if record already exists
        cursor.execute("""
            SELECT id FROM summaries 
            WHERE date = ? AND type = ? AND record_type = ? AND domain = ?
        """, (date, briefing_type, record_type, domain))
        
        existing = cursor.fetchone()
        if existing:
            # Update existing record
            cursor.execute("""
                UPDATE summaries 
                SET content = ?, article_count = ?, created_at = ?
                WHERE id = ?
            """, (content, article_count, datetime.now().isoformat(), existing[0]))
        else:
            # Insert new record
            cursor.execute("""
                INSERT INTO summaries (date, type, record_type, domain, content, article_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (date, briefing_type, record_type, domain, content, article_count, datetime.now().isoformat()))
    else:
        # For realtime type, always insert new record (preserve all history)
        cursor.execute("""
            INSERT INTO summaries (date, type, record_type, domain, content, article_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (date, briefing_type, record_type, domain, content, article_count, datetime.now().isoformat()))
    
    conn.commit()
    conn.close()


# API routes
@app.get("/")
async def read_root():
    """Return frontend HTML page"""
    return FileResponse("index.html")


@app.get("/api/progress/{task_id}")
async def get_progress(task_id: str):
    """Get task progress"""
    progress = progress_store.get(task_id, {
        "status": "not_found",
        "progress": 0,
        "current_domain": "",
        "message": "Task not found"
    })
    return progress


class SuggestFeedsRequest(BaseModel):
    domain_name: str


class AddCustomDomainRequest(BaseModel):
    domain_name: str
    feeds: List[str]
    emoji: str = "📰"


class DeleteHistoryRequest(BaseModel):
    date: str
    type: str
    record_type: str


# Known reliable RSS feed database (categorized by domain)
KNOWN_RSS_FEEDS = {
    "technology": [
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://feeds.reuters.com/reuters/technologyNews",
        "https://www.wired.com/feed/rss",
    ],
    "tech": [
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://feeds.reuters.com/reuters/technologyNews",
    ],
    "crypto": [
        "https://coindesk.com/arc/outboundfeeds/rss/",
        "https://www.cointelegraph.com/rss",
        "https://decrypt.co/feed",
    ],
    "cryptocurrency": [
        "https://coindesk.com/arc/outboundfeeds/rss/",
        "https://www.cointelegraph.com/rss",
        "https://decrypt.co/feed",
    ],
}

@app.post("/api/suggest-feeds")
async def suggest_feeds(request: SuggestFeedsRequest):
    domain_name = request.domain_name.lower()
    """Let Claude recommend RSS feeds"""
    try:
        # First check known reliable sources
        if domain_name in KNOWN_RSS_FEEDS:
            known_feeds = KNOWN_RSS_FEEDS[domain_name]
            # Verify known sources
            valid_known = []
            for feed in known_feeds:
                if verify_rss_feed(feed):
                    valid_known.append(feed)
                    if len(valid_known) >= 3:
                        break
            
            if valid_known:
                return {
                    "success": True,
                    "domain": domain_name,
                    "suggested_feeds": valid_known,
                    "raw_suggestions": [],
                    "source": "known_database"
                }
        
        # If known sources are unavailable, let Claude recommend
        system_prompt = """You are an expert at finding RSS feeds for news websites. 
Given a domain name, suggest 3-5 high-quality RSS feed URLs from reputable US news sources.
You MUST suggest URLs that are known to work. Use well-known news websites.
Return only valid RSS feed URLs, one per line, without any explanation."""
        
        user_prompt = f"""Please suggest 3-5 RSS feed URLs for {domain_name} news from reputable US sources.
IMPORTANT: Only suggest URLs from well-known, established news websites that you know have working RSS feeds.
Common reliable patterns:
- Reuters: https://feeds.reuters.com/reuters/[category]News
- Major news sites: https://[site].com/feed or https://[site].com/rss
- Use only URLs from sites like Reuters, AP, BBC, CNN, etc.

Return only the URLs, one per line, without any explanation or formatting.
Example format:
https://feeds.reuters.com/reuters/sportsNews
https://example.com/rss
https://example2.com/feed"""
        
        message = anthropic_client.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=500,
            temperature=0.2,  # Lower temperature for more consistent results
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}]
        )
        
        # Parse returned URLs
        urls = []
        response_text = message.content[0].text.strip()
        
        # More flexible URL extraction
        import re
        url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
        found_urls = re.findall(url_pattern, response_text)
        
        for url in found_urls:
            # Clean URL (remove possible punctuation)
            url = url.rstrip('.,;:!?)')
            if url.startswith('http'):
                urls.append(url)
        
        # If no URLs found, try splitting by line
        if not urls:
            for line in response_text.split('\n'):
                line = line.strip()
                if line.startswith('http'):
                    # Remove possible markers or descriptions
                    url = line.split()[0] if ' ' in line else line
                    url = url.rstrip('.,;:!?)')
                    urls.append(url)
        
        # Verify URLs (with retry mechanism)
        valid_urls = []
        for url in urls[:8]:  # Check first 8
            try:
                if verify_rss_feed(url):
                    valid_urls.append(url)
                    if len(valid_urls) >= 3:  # Maximum 3
                        break
            except:
                continue
        
        # If verification fails, return raw suggestions for manual verification
        return {
            "success": True,
            "domain": domain_name,
            "suggested_feeds": valid_urls,
            "raw_suggestions": urls[:5] if not valid_urls else [],
            "source": "ai_recommendation"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def verify_rss_feed(url: str) -> bool:
    """Verify if RSS feed is available"""
    try:
        import urllib.request
        import socket
        import time
        
        # Set timeout (increased to 15 seconds)
        socket.setdefaulttimeout(15)
        
        # Add User-Agent, some websites require it
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        # Create request
        req = urllib.request.Request(url, headers=headers)
        
        # Try to parse RSS
        feed = feedparser.parse(url)
        
        # Check for errors
        if hasattr(feed, 'bozo') and feed.bozo:
            # Has parsing error, but may still be usable
            if feed.bozo_exception:
                print(f"RSS parsing warning {url}: {feed.bozo_exception}")
        
        # Check if there are entries
        if len(feed.entries) > 0:
            return True
        
        # Some RSS feeds may temporarily have no new articles, but the feed itself is valid
        if hasattr(feed, 'feed') and feed.feed:
            # Check if feed has basic structure
            if feed.feed.get('title') or feed.feed.get('link'):
                return True
        
        return False
    except socket.timeout:
        print(f"RSS verification timeout {url}")
        return False
    except Exception as e:
        print(f"RSS verification failed {url}: {e}")
        return False


@app.post("/api/custom-domain")
async def add_custom_domain(request: AddCustomDomainRequest):
    domain_name = request.domain_name
    feeds = request.feeds
    emoji = request.emoji
    """Add custom domain"""
    try:
        # Verify all RSS feeds
        valid_feeds = []
        for feed_url in feeds:
            if verify_rss_feed(feed_url):
                valid_feeds.append(feed_url)
        
        if not valid_feeds:
            raise HTTPException(status_code=400, detail="No valid RSS feeds provided")
        
        # Save to database
        conn = sqlite3.connect("news_brief.db")
        cursor = conn.cursor()
        import json
        cursor.execute("""
            INSERT OR REPLACE INTO custom_domains (domain_name, feeds, emoji, created_at)
            VALUES (?, ?, ?, ?)
        """, (domain_name.lower(), json.dumps(valid_feeds), emoji, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        # Update DOMAIN_INFO
        DOMAIN_INFO[domain_name.lower()] = {"emoji": emoji, "name": domain_name.title()}
        
        return {
            "success": True,
            "domain": domain_name.lower(),
            "feeds": valid_feeds
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/custom-domains")
async def get_custom_domains():
    """Get all custom domains"""
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    cursor.execute("SELECT domain_name, feeds, emoji FROM custom_domains")
    rows = cursor.fetchall()
    conn.close()
    
    import json
    domains = []
    for row in rows:
        domains.append({
            "name": row[0],
            "feeds": json.loads(row[1]),
            "emoji": row[2]
        })
    
    return {"domains": domains}


@app.delete("/api/custom-domain/{domain_name}")
async def delete_custom_domain(domain_name: str):
    """Delete custom domain"""
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM custom_domains WHERE domain_name = ?", (domain_name.lower(),))
    conn.commit()
    conn.close()
    
    # Remove from DOMAIN_INFO
    if domain_name.lower() in DOMAIN_INFO:
        del DOMAIN_INFO[domain_name.lower()]
    
    return {"success": True}


@app.get("/api/summarize")
async def generate_summary(
    domain: Optional[str] = None,
    briefing_type: str = "morning",
    max_articles: Optional[int] = None,
    use_cache: bool = True,
    detail_level: str = "standard"
):
    """Generate news summary"""
    import uuid
    task_id = str(uuid.uuid4())
    
    try:
        # If no domain specified, generate for all domains (including custom)
        if domain:
            domains = [domain]
        else:
            # Get all built-in domains
            domains = list(RSS_FEEDS.keys())
            # Add custom domains
            conn = sqlite3.connect("news_brief.db")
            cursor = conn.cursor()
            cursor.execute("SELECT domain_name FROM custom_domains")
            custom_domains = [row[0] for row in cursor.fetchall()]
            conn.close()
            domains.extend(custom_domains)
        total_domains = len(domains)
        
        # Initialize progress
        progress_store[task_id] = {
            "status": "processing",
            "progress": 0,
            "current_domain": "",
            "message": "Starting processing...",
            "total_domains": total_domains,
            "completed_domains": 0
        }
        
        # Determine record type
        record_type = "realtime" if briefing_type == "realtime" else "daily"
        
        # Get time range
        start_time, end_time = get_time_range_for_briefing(briefing_type)
        date = datetime.now().strftime("%Y-%m-%d")
        
        results = {}
        total_articles = 0
        cached_count = 0
        
        for idx, dom in enumerate(domains):
            # Update progress
            domain_info = DOMAIN_INFO.get(dom, {"emoji": "📰", "name": dom.title()})
            progress_store[task_id].update({
                "progress": int((idx / total_domains) * 100),
                "current_domain": dom,
                "message": f"Processing {domain_info['name']}...",
                "completed_domains": idx
            })
            
            # Check cache (only for daily type, realtime always regenerates)
            if use_cache and record_type == "daily":
                cached = get_cached_summary(date, briefing_type, dom, record_type)
                if cached:
                    # Get article list from cache (simplified, only return basic info)
                    results[dom] = {
                        "summary": cached["summary"],
                        "article_count": cached["article_count"],
                        "articles": [],  # Cache doesn't include article list
                        "cached": True
                    }
                    total_articles += cached["article_count"]
                    cached_count += 1
                    continue
            
            # Update progress: collecting news
            domain_info = DOMAIN_INFO.get(dom, {"emoji": "📰", "name": dom.title()})
            progress_store[task_id]["message"] = f"Collecting {domain_info['name']} news..."
            
            # Collect news (no quantity limit, filtered by time range)
            articles = collect_news(dom, max_articles)
            articles = deduplicate_articles(articles)
            
            # Filter by time range
            articles = filter_articles_by_time_range(articles, start_time, end_time)
            
            if not articles:
                results[dom] = {
                    "summary": f"No articles found for {dom} in the specified time range.",
                    "article_count": 0,
                    "articles": [],
                    "cached": False
                }
                continue
            
            # Update progress: generating AI summary
            domain_info = DOMAIN_INFO.get(dom, {"emoji": "📰", "name": dom.title()})
            progress_store[task_id]["message"] = f"Generating {domain_info['name']} summary..."
            
            # Generate summary
            summary = summarize_news(articles, dom, briefing_type, detail_level)
            
            # Save to database
            save_summary(date, briefing_type, dom, summary, len(articles), record_type)
            
            results[dom] = {
                "summary": summary,
                "article_count": len(articles),
                "articles": articles[:5],  # Only return first 5 for display
                "cached": False
            }
            total_articles += len(articles)
        
        # Complete
        progress_store[task_id].update({
            "status": "completed",
            "progress": 100,
            "message": "Processing complete",
            "completed_domains": total_domains
        })
        
        # Clean up progress record after 5 seconds
        import asyncio
        async def cleanup():
            await asyncio.sleep(5)
            if task_id in progress_store:
                del progress_store[task_id]
        asyncio.create_task(cleanup())
        
        return {
            "success": True,
            "task_id": task_id,
            "date": date,
            "briefing_type": briefing_type,
            "time_range": {
                "start": start_time.isoformat(),
                "end": end_time.isoformat()
            },
            "total_articles": total_articles,
            "cached_domains": cached_count,
            "domains": results
        }
    except Exception as e:
        progress_store[task_id].update({
            "status": "error",
            "message": str(e)
        })
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/history")
async def get_history(record_type: Optional[str] = None, limit: int = 20):
    """Get history records
    record_type: 'daily' or 'realtime', if not specified returns all
    """
    conn = sqlite3.connect("news_brief.db")
    cursor = conn.cursor()
    
    if record_type:
        cursor.execute("""
            SELECT date, type, record_type, domain, content, article_count, created_at
            FROM summaries
            WHERE record_type = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (record_type, limit))
    else:
        cursor.execute("""
            SELECT date, type, record_type, domain, content, article_count, created_at
            FROM summaries
            ORDER BY created_at DESC
            LIMIT ?
        """, (limit,))
    
    rows = cursor.fetchall()
    conn.close()
    
    history = []
    for row in rows:
        history.append({
            "date": row[0],
            "type": row[1],
            "record_type": row[2],
            "domain": row[3],
            "content": row[4],
            "article_count": row[5],
            "created_at": row[6]
        })
    
    return {"history": history}


@app.delete("/api/history/delete")
async def delete_history(request: DeleteHistoryRequest):
    """Delete history record"""
    try:
        conn = sqlite3.connect("news_brief.db")
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM summaries 
            WHERE date = ? AND type = ? AND record_type = ?
        """, (request.date, request.type, request.record_type))
        
        deleted_count = cursor.rowcount
        conn.commit()
        conn.close()
        
        return {
            "success": True,
            "deleted_count": deleted_count,
            "date": request.date,
            "type": request.type,
            "record_type": request.record_type
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/export/markdown")
async def export_markdown(
    date: Optional[str] = None,
    briefing_type: Optional[str] = None,
    domain: Optional[str] = None
):
    """Export summary in Markdown format"""
    try:
        conn = sqlite3.connect("news_brief.db")
        cursor = conn.cursor()
        
        query = "SELECT date, type, record_type, domain, content, article_count FROM summaries WHERE 1=1"
        params = []
        
        if date:
            query += " AND date = ?"
            params.append(date)
        if briefing_type:
            query += " AND type = ?"
            params.append(briefing_type)
        if domain:
            query += " AND domain = ?"
            params.append(domain)
        
        query += " ORDER BY date DESC, type, domain"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            raise HTTPException(status_code=404, detail="No summaries found")
        
        # Generate Markdown content
        markdown_content = f"# AI Newsketcher - News Summary Export\n\n"
        markdown_content += f"**Export Time**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        markdown_content += f"**Record Count**: {len(rows)} records\n\n"
        markdown_content += "---\n\n"
        
        current_date = None
        current_type = None
        
        for row in rows:
            row_date, row_type, record_type, row_domain, content, article_count = row
            domain_info = DOMAIN_INFO.get(row_domain, {"emoji": "📰", "name": row_domain})
            
            # Date grouping
            if row_date != current_date:
                if current_date:
                    markdown_content += "\n---\n\n"
                markdown_content += f"## 📅 {row_date}\n\n"
                current_date = row_date
                current_type = None
            
            # Type grouping
            if row_type != current_type:
                type_label = "Morning Briefing" if row_type == "morning" else "Evening Briefing" if row_type == "evening" else "Search News"
                record_label = " [Daily]" if record_type == "daily" else " [Search]"
                markdown_content += f"### {type_label}{record_label}\n\n"
                current_type = row_type
            
            # Domain content
            markdown_content += f"#### {domain_info['emoji']} {domain_info['name']} ({article_count} articles)\n\n"
            markdown_content += f"{content}\n\n"
        
        # Return file
        filename = f"news_brief_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        return StreamingResponse(
            iter([markdown_content.encode('utf-8')]),
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/export/pdf")
async def export_pdf(
    date: Optional[str] = None,
    briefing_type: Optional[str] = None,
    domain: Optional[str] = None
):
    """Export summary in PDF format"""
    try:
        from reportlab.lib.pagesizes import letter, A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from io import BytesIO
        import markdown as md
        
        conn = sqlite3.connect("news_brief.db")
        cursor = conn.cursor()
        
        query = "SELECT date, type, record_type, domain, content, article_count FROM summaries WHERE 1=1"
        params = []
        
        if date:
            query += " AND date = ?"
            params.append(date)
        if briefing_type:
            query += " AND type = ?"
            params.append(briefing_type)
        if domain:
            query += " AND domain = ?"
            params.append(domain)
        
        query += " ORDER BY date DESC, type, domain"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            raise HTTPException(status_code=404, detail="No summaries found")
        
        # Create PDF
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=0.5*inch, bottomMargin=0.5*inch)
        story = []
        styles = getSampleStyleSheet()
        
        # Title style
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor='#667eea',
            spaceAfter=30,
            alignment=TA_CENTER
        )
        
        # Add title
        story.append(Paragraph("AI Newsketcher - News Summary", title_style))
        story.append(Paragraph(f"Export Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles['Normal']))
        story.append(Paragraph(f"Record Count: {len(rows)} records", styles['Normal']))
        story.append(Spacer(1, 0.3*inch))
        story.append(PageBreak())
        
        current_date = None
        current_type = None
        
        for row in rows:
            row_date, row_type, record_type, row_domain, content, article_count = row
            domain_info = DOMAIN_INFO.get(row_domain, {"emoji": "📰", "name": row_domain})
            
            # Date grouping
            if row_date != current_date:
                if current_date:
                    story.append(PageBreak())
                story.append(Paragraph(f"📅 {row_date}", styles['Heading1']))
                story.append(Spacer(1, 0.2*inch))
                current_date = row_date
                current_type = None
            
            # Type grouping
            if row_type != current_type:
                type_label = "Morning Briefing" if row_type == "morning" else "Evening Briefing" if row_type == "evening" else "Search News"
                record_label = " [Daily]" if record_type == "daily" else " [Search]"
                story.append(Paragraph(f"{type_label}{record_label}", styles['Heading2']))
                story.append(Spacer(1, 0.15*inch))
                current_type = row_type
            
            # Domain content
            domain_title = f"{domain_info['emoji']} {domain_info['name']} ({article_count} articles)"
            story.append(Paragraph(domain_title, styles['Heading3']))
            story.append(Spacer(1, 0.1*inch))
            
            # Convert Markdown to plain text (simplified)
            text_content = content.replace('**', '').replace('*', '').replace('#', '')
            # Process paragraphs
            for para in text_content.split('\n\n'):
                if para.strip():
                    story.append(Paragraph(para.strip(), styles['Normal']))
                    story.append(Spacer(1, 0.1*inch))
            
            story.append(Spacer(1, 0.2*inch))
        
        doc.build(story)
        buffer.seek(0)
        
        filename = f"news_brief_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        return StreamingResponse(
            BytesIO(buffer.read()),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Scheduled task function
def generate_daily_briefing(briefing_type: str):
    """Generate daily morning or evening briefing (called by scheduled task)"""
    try:
        domains = list(RSS_FEEDS.keys())
        start_time, end_time = get_time_range_for_briefing(briefing_type)
        
        for dom in domains:
            articles = collect_news(dom, None)  # No quantity limit
            articles = deduplicate_articles(articles)
            articles = filter_articles_by_time_range(articles, start_time, end_time)
            
            if articles:
                summary = summarize_news(articles, dom, briefing_type)
                date = datetime.now().strftime("%Y-%m-%d")
                save_summary(date, briefing_type, dom, summary, len(articles), "daily")
                print(f"Generated {briefing_type} briefing for {dom}: {len(articles)} articles")
    except Exception as e:
        print(f"Error generating {briefing_type} briefing: {e}")


# Initialize scheduled tasks
def init_scheduler():
    """Initialize scheduled task scheduler"""
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    
    scheduler = BackgroundScheduler()
    
    # Generate morning briefing daily at 6:00
    scheduler.add_job(
        lambda: generate_daily_briefing("morning"),
        trigger=CronTrigger(hour=6, minute=0),
        id="morning_briefing",
        name="Morning Briefing",
        replace_existing=True
    )
    
    # Generate evening briefing daily at 18:00
    scheduler.add_job(
        lambda: generate_daily_briefing("evening"),
        trigger=CronTrigger(hour=18, minute=0),
        id="evening_briefing",
        name="Evening Briefing",
        replace_existing=True
    )
    
    scheduler.start()
    print("Scheduler started: Morning briefing at 6:00, Evening briefing at 18:00")
    return scheduler


# Load custom domains on startup
def load_custom_domains():
    """Load custom domains from database to DOMAIN_INFO"""
    try:
        conn = sqlite3.connect("news_brief.db")
        cursor = conn.cursor()
        cursor.execute("SELECT domain_name, emoji FROM custom_domains")
        rows = cursor.fetchall()
        conn.close()
        
        for row in rows:
            domain_name, emoji = row
            DOMAIN_INFO[domain_name] = {"emoji": emoji, "name": domain_name.title()}
    except:
        pass  # If table doesn't exist, ignore


if __name__ == "__main__":
    import uvicorn
    # Load custom domains
    load_custom_domains()
    # Start scheduled tasks
    scheduler = init_scheduler()
    try:
        uvicorn.run(app, host="0.0.0.0", port=8000)
    except KeyboardInterrupt:
        scheduler.shutdown()

