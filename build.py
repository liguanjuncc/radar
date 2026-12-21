#!/usr/bin/env python3
"""Build radar system from Kickstarter, Indiegogo, Makuake & Wadiz data.

Usage:
  python3 build.py <url1> <url2> ...          # scrape specific URLs
  python3 build.py --igg                      # auto-scrape Indiegogo trending tech
  python3 build.py --ks                       # auto-scrape Kickstarter trending tech
  python3 build.py --mk                       # auto-scrape Makuake trending tech
  python3 build.py --wz                       # auto-scrape Wadiz trending tech
  python3 build.py --all                      # all platforms
"""

import sys, os, re, json, time, urllib.request
from datetime import datetime
from playwright.sync_api import sync_playwright

RADAR_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Category mappings ──
IGG_CAT_MAP = {
    "生产力": "other", "tech": "other", "productivity": "other",
    "audio": "audio", "音频": "audio", "耳机": "audio",
    "smart home": "smarthome", "智能家居": "smarthome",
    "wearable": "wearable", "穿戴": "wearable",
    "camera": "photo", "摄影": "photo", "相机": "photo",
    "travel": "other", "旅行": "other", "户外": "other",
    "energy": "other", "能源": "other", "绿色": "other",
}
ACCENT = {"photo":"89,113,135","print":"183,116,45","craft":"111,128,110",
          "audio":"89,113,135","wearable":"183,116,45","smarthome":"111,128,110","other":"104,115,125"}
CAT_CN = {"photo":"摄影","diy":"DIY","craft":"DIY","print":"DIY","audio":"音频",
          "wearable":"穿戴","smarthome":"智能家居","mobility":"出行",
          "health":"健康","gaming":"游戏","sport":"运动","other":"科技"}


def _wait_for_network(timeout=60):
    """Wait for network connectivity before scraping. Returns True if connected."""
    import socket
    hosts = [("www.google.com", 443), ("www.kickstarter.com", 443), ("www.makuake.com", 443)]
    deadline = time.time() + timeout
    while time.time() < deadline:
        for host, port in hosts:
            try:
                socket.create_connection((host, port), timeout=5).close()
                print(f"  Network OK (connected to {host})")
                return True
            except:
                pass
        print(f"  Network not ready, waiting 10s...")
        time.sleep(10)
    print("  Network timeout, proceeding anyway...")
    return False


def _ensure_server():
    """Start HTTP server on port 8765 if not already running."""
    import socket, subprocess
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect(("127.0.0.1", 8765))
        sock.close()
        return  # Server already running
    except:
        pass
    # Start server in background
    subprocess.Popen(
        [sys.executable, "-m", "http.server", "8765", "--bind", "0.0.0.0", "--directory", RADAR_DIR],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    print("  HTTP server started on port 8765")


def build(urls=None, auto_igg=False, auto_ks=False, auto_mk=False, auto_wz=False):
    for d in ["data","briefs","images"]:
        os.makedirs(os.path.join(RADAR_DIR, d), exist_ok=True)
    _ensure_html()

    # Wait for network before scraping
    if auto_igg or auto_ks or auto_mk or auto_wz:
        print("=== Checking network connectivity ===")
        _wait_for_network()

    # Auto-discover URLs
    all_urls = list(urls or [])
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled", "--ignore-certificate-errors"])

        if auto_igg or auto_ks or auto_mk or auto_wz:
            ctx = br.new_context(user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36", viewport={"width":1440,"height":900}, locale="zh-CN", ignore_https_errors=True)
            if auto_igg:
                try:
                    print("=== Discovering Indiegogo tech projects ===")
                    igg_urls = _discover_igg(ctx)
                    all_urls.extend(igg_urls)
                    print(f"  Found {len(igg_urls)} Indiegogo projects")
                except Exception as e:
                    print(f"  Indiegogo discovery failed: {e}")
            if auto_ks:
                try:
                    print("=== Discovering Kickstarter tech projects ===")
                    ks_urls = _discover_ks(ctx)
                    all_urls.extend(ks_urls)
                    print(f"  Found {len(ks_urls)} Kickstarter projects")
                except Exception as e:
                    print(f"  Kickstarter discovery failed: {e}")
            if auto_mk:
                try:
                    print("=== Discovering Makuake tech projects ===")
                    mk_urls = _discover_mk(ctx)
                    all_urls.extend(mk_urls)
                    print(f"  Found {len(mk_urls)} Makuake projects")
                except Exception as e:
                    print(f"  Makuake discovery failed: {e}")
            if auto_wz:
                try:
                    print("=== Discovering Wadiz tech projects ===")
                    wz_urls = _discover_wz(ctx)
                    all_urls.extend(wz_urls)
                    print(f"  Found {len(wz_urls)} Wadiz projects")
                except Exception as e:
                    print(f"  Wadiz discovery failed: {e}")
            ctx.close()

        # Scrape each URL
        products = []
        for i, url in enumerate(all_urls):
            if "wadiz" in url: platform = "Wadiz"
            elif "makuake" in url: platform = "Makuake"
            elif "indiegogo" in url: platform = "Indiegogo"
            else: platform = "Kickstarter"
            print(f"\n[{i+1}/{len(all_urls)}] [{platform}] {url.split('/')[-1][:60]}")
            ctx = br.new_context(user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36", viewport={"width":1440,"height":900}, locale="zh-CN", ignore_https_errors=True)
            try:
                if "wadiz" in url:
                    prod = _scrape_wz(ctx, url)
                elif "makuake" in url:
                    prod = _scrape_mk(ctx, url)
                elif "indiegogo" in url:
                    prod = _scrape_igg(ctx, url)
                else:
                    prod = _scrape_ks(ctx, url)
                if prod:
                    # Filter: skip non-live Kickstarter projects
                    if platform == "Kickstarter" and prod.get("status") != "live":
                        print(f"  SKIP: not live (status={prod.get('status')})")
                        continue
                    # Filter: only consumer hardware
                    hw_name = prod.get("name", "")
                    hw_tag = prod.get("tag", "")
                    hw_cat = prod.get("cat", "")
                    if not _is_hardware(hw_name, hw_tag, hw_cat):
                        print(f"  SKIP: not hardware")
                        continue
                    products.append(prod)
                    print(f"  OK: {prod['name'][:50]}")
                else:
                    print(f"  SKIP (no data)")
            except Exception as e:
                print(f"  FAIL: {e}")
            ctx.close()

        br.close()

    # Save today's products + keep history
    today = datetime.now().strftime("%Y-%m-%d")
    pp = os.path.join(RADAR_DIR, "data", "products.json")
    history_dir = os.path.join(RADAR_DIR, "data", "history")
    os.makedirs(history_dir, exist_ok=True)

    # Load existing products
    existing = []
    if os.path.exists(pp):
        with open(pp) as f:
            existing = json.load(f)

    # Save daily snapshot
    snapshot_path = os.path.join(history_dir, f"{today}.json")
    with open(snapshot_path, "w") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)

    # Merge: keep existing, add new (dedupe by slug)
    seen = {p["slug"] for p in existing}
    for prod in products:
        if prod["slug"] not in seen:
            existing.append(prod)
            seen.add(prod["slug"])

    with open(pp, "w") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    # Update run timestamp (frontend shows this as 更新时间)
    with open(os.path.join(RADAR_DIR, "data", "meta.json"), "w") as f:
        json.dump({"last_run_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}, f)

    print(f"\n{'='*60}")
    print(f"Today: {len(products)} products | Total: {len(existing)} products")
    print(f"Snapshot: {snapshot_path}")
    print(f"Open: http://localhost:8765/")

    # Ensure HTTP server is running
    _ensure_server()


# ── Auto-discover Indiegogo ──
def _discover_igg(ctx):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto("https://www.indiegogo.com/explore/technology?sort=newest", wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
    # Scroll to load more
    for y in range(0, 4000, 400):
        page.evaluate(f"window.scrollTo(0, {y})")
        time.sleep(0.3)
    time.sleep(1)
    urls = page.evaluate("""() => {
        const links = document.querySelectorAll("a[href*='/projects/']");
        const seen = new Set(); const results = [];
        for (const a of links) {
            const href = a.href.split('?')[0];
            if (seen.has(href) || !href.match(/\\/projects\\/[^/]+\\/[^/]+$/)) continue;
            if (href.includes('gamefound.com')) continue;
            seen.add(href);
            results.push(href);
        }
        return results.slice(0, 8);
    }""")
    page.close()
    return urls


# ── Auto-discover Kickstarter ──
def _discover_ks(ctx):
    """Discover live hardware projects from 8 hardware-specific Technology subcategories."""
    # Category IDs: Gadgets(16), Hardware(338), Wearables(341),
    # Camera Equipment(339), Robots(337), DIY Electronics(340), Sound(342), 3D Printing(343)
    CATEGORY_IDS = [16, 338, 341, 339, 337, 340, 342, 343]
    all_urls = []
    seen = set()
    for cat_id in CATEGORY_IDS:
        cat_url = f"https://www.kickstarter.com/discover/advanced?category_id={cat_id}&sort=newest&state=live&page=1"
        try:
            page = ctx.new_page()
            page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            page.goto(cat_url, wait_until="domcontentloaded", timeout=45000)
            time.sleep(4)

            # Cloudflare challenge detection
            html = page.content()
            if "challenge-platform" in html and len(html) < 80000:
                print(f"    Cloudflare challenge, retrying...")
                time.sleep(8)
                page.goto(cat_url, wait_until="domcontentloaded", timeout=45000)
                time.sleep(4)

            # Scroll to load more
            for y in range(0, 4000, 400):
                page.evaluate(f"window.scrollTo(0, {y})")
                time.sleep(0.3)
            time.sleep(1)

            urls = page.evaluate("""() => {
                const links = document.querySelectorAll("a[href*='/projects/']");
                const seen = new Set(); const results = [];
                for (const a of links) {
                    let href = a.href.split('?')[0];
                    if (seen.has(href) || !href.match(/\\/projects\\/[\\w-]+\\/[\\w-]+$/)) continue;
                    seen.add(href);
                    results.push(href);
                }
                return results.slice(0, 8);
            }""")
            page.close()
            for u in urls:
                if u not in seen:
                    seen.add(u)
                    all_urls.append(u)
        except Exception as e:
            print(f"  Kickstarter category {cat_id} failed: {e}")
            try:
                page.close()
            except:
                pass
    return all_urls[:20]

# ── Auto-discover Makuake ──
def _discover_mk(ctx):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto("https://www.makuake.com/", wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
    # Scroll to load more projects
    for y in range(0, 8000, 500):
        page.evaluate(f"window.scrollTo(0, {y})")
        time.sleep(0.3)
    time.sleep(2)
    urls = page.evaluate("""() => {
        const links = document.querySelectorAll("a[href*='/project/']");
        const seen = new Set(); const results = [];
        for (const a of links) {
            let href = a.href.split('?')[0];
            if (seen.has(href) || !href.match(/\\/project\\/[\\w-]+\\/?$/)) continue;
            seen.add(href);
            results.push(href);
        }
        return results.slice(0, 15);
    }""")
    page.close()
    return urls


# ── Scrape Makuake ──
def _scrape_mk(ctx, url):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
    for y in range(0, 5000, 500):
        page.evaluate(f"window.scrollTo(0, {y})"); time.sleep(0.2)
    time.sleep(2)

    raw = page.evaluate("""() => {
        const metas = {};
        document.querySelectorAll('meta[property^="og:"], meta[name="description"]').forEach(m => {
            const key = m.getAttribute('property') || m.getAttribute('name');
            if (key && m.content) metas[key] = m.content;
        });
        const h1 = document.querySelector('h1');
        const title = h1 ? h1.textContent.trim() : (metas['og:title'] || '');
        const desc = metas['og:description'] || metas['description'] || '';
        const img = metas['og:image'] || '';
        const allText = document.body.innerText;
        const moneyM = allText.match(/([\\d,]+)\\s*円/);
        const pctM = allText.match(/(\\d+)%/);
        const backerM = allText.match(/(\\d[\\d,]*)\\s*人/);
        const dayM = allText.match(/あと(\\d+)日/);
        const pathParts = window.location.pathname.split('/');
        const slug = pathParts[pathParts.length - 1] || pathParts[pathParts.length - 2];
        return {
            title, desc: desc.slice(0, 500), img, slug,
            raised_yen: moneyM ? moneyM[1].replace(/,/g,'') : '0',
            pct: pctM ? pctM[1] : '0',
            backers: backerM ? backerM[1].replace(/,/g,'') : '0',
            days_left: dayM ? dayM[1] : '',
        };
    }""")
    try:
        page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{raw['slug']}_page.png"), full_page=False)
    except:
        pass
    page.close()

    # Download hero image
    if raw.get("img"):
        try:
            _dl(raw["img"], os.path.join(RADAR_DIR, "images"), f"{raw['slug']}.jpg", "https://www.makuake.com/")
        except:
            pass

    # Translate Japanese to Chinese
    title_cn = _ja_to_cn(raw["title"])
    desc_cn = _ja_to_cn(raw["desc"])

    pl = int(raw.get("raised_yen", 0))
    bk = int(raw.get("backers", 0))
    pct = int(raw.get("pct", 0))

    prod = {
        "name": title_cn.split("｜")[0].strip() if "｜" in title_cn else title_cn[:60],
        "cat": "other",
        "status": "live",
        "raised": f"¥{pl:,}",
        "heat": min(100, int(pl / 100000)) if pl else 0,
        "tag": desc_cn[:60] if desc_cn else raw["slug"],
        "slug": raw["slug"],
        "img": raw['slug'],
        "platform": "Makuake",
        "region": "日本",
        "maker": f"Makuake · 日本",
        "src": url,
        "src_label": "Makuake",
        "accent": "89,113,135",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{title_cn} {desc_cn}".lower() for k in ["ai", "gpt", "llm", "人工智能"]),
        "card_verdict": _gen_verdict_smart(title_cn, desc_cn, "", "Makuake", pct, bk, "other"),
        "brief": {
            "topbar": f"{title_cn[:30]} · 科技 · Makuake",
            "eyebrow": desc_cn[:40] if desc_cn else "Makuake 众筹",
            "h1": title_cn[:80],
            "subtitle": desc_cn[:200] if desc_cn else "",
            "verdict": f"Makuake 众筹达成率 {pct}%，已筹 ¥{pl:,}，{bk} 名支持者。",
            "specs": [["平台", "Makuake"], ["地区", "日本"], ["货币", "日元"]],
            "kpis": [
                ["已筹金额", f"¥{pl:,}", "在 Makuake 上筹得"],
                ["达成率", f"{pct}%", "众筹目标"],
                ["支持者", str(bk), "名支持者"],
                ["状态", "众筹中", f"剩余 {raw.get('days_left', '?')} 天" if raw.get('days_left') else ""],
            ],
            "positioning": [
                "它不是什么：不是一款成熟的消费级产品，而是 Makuake 上的众筹项目。",
                f"真正解决的活：{desc_cn[:120] if desc_cn else '通过差异化设计满足特定需求'}。",
                "主要竞品：同类众筹平台上的类似产品，以及已上市的成熟品牌。",
            ],
            "why": [
                ["差异化定位", desc_cn[:80] if desc_cn else "产品具有独特的差异化卖点"],
                ["市场验证", f"众筹达成率 {pct}%" if pct > 0 else "众筹阶段"],
                ["日本品质", "Makuake 平台上的日本创新项目"],
            ],
            "opportunities": [
                f"众筹达成率 {pct}%，市场需求得到初步验证" if pct > 100 else "众筹进行中",
                f"{bk} 名支持者" if bk > 0 else "支持者数据待更新",
                "日本制造品质背书",
            ],
            "risks": [
                "众筹产品交付风险高，量产质量与时间表不确定",
                "跨境购买的物流和售后保障问题",
                "日元汇率波动可能影响最终价格",
            ],
            "conclusion": f"{title_cn[:30]} 在 Makuake 上以 {pct}% 达成率获得了 {bk} 名支持者的关注。对我方团队而言，该产品的差异化思路值得参考。",
            "sources": url,
        }
    }

    with open(os.path.join(RADAR_DIR, "briefs", f"{raw['slug']}.json"), "w") as f:
        json.dump(prod, f, ensure_ascii=False, indent=2)
    return prod


# ── Hardware filter: consumer hardware PM perspective ──
# Exclude: courses, digital products, e-books, food, beauty, fashion, etc.
_EXCLUDE_KEYWORDS = [
    # Education / Digital
    "课程", "笔记", "秘籍", "教材", "电子书", "ebook", "masterclass",
    "course", "lesson", "tutorial", "guide", "攻略", "指南", "入门",
    "讲座", "培训", "学习", "会话", "日语", "英语", "数学",
    # Food / Beauty / Health supplements
    "食品", "零食", "饮料", "咖啡", "茶", "酒", "护肤", "化妆",
    "保健品", "维生素", "蛋白粉", "益生菌", "胶原蛋白",
    # Fashion / Accessories (non-smart)
    "服装", "衬衫", "裙子", "裤子", "鞋", "包", "帽子", "围巾",
    # Digital / Software
    "软件", "APP", "应用", "平台", "服务", "订阅", "会员",
    "模板", "素材", "图标", "字体",
    # Home decor (non-smart)
    "装饰", "花瓶", "画框", "窗帘", "地毯",
    # Books / Media
    "书", "漫画", "小说", "杂志", "唱片", "专辑",
    # Services
    "服务", "维修", "保养", "清洁服务",
]

# Must-have: physical product with electronic/mechanical components
_HARDWARE_MUST = [
    # Electronics
    "电池", "充电", "蓝牙", "wifi", "usb", "芯片", "传感器",
    "屏幕", "显示", "摄像头", "麦克风", "扬声器",
    # Mechanical
    "马达", "电机", "齿轮", "轴承", "机械",
    # Printing / Manufacturing
    "打印", "切割", "雕刻", "压制", "焊接",
    # Optics
    "镜头", "光学", "激光", "投影",
]

def _is_hardware(name, desc, cat=""):
    """Check if a project is consumer hardware (PM perspective)."""
    text = f"{name} {desc} {cat}".lower()

    # Hard exclude: courses, digital, food, fashion
    for kw in _EXCLUDE_KEYWORDS:
        if kw in text:
            return False

    # Must have at least one hardware indicator
    for kw in _HARDWARE_MUST:
        if kw in text:
            return True

    # Also allow by category
    if cat and any(k in cat.lower() for k in ["tech", "gadget", "hardware", "design", "camera", "audio", "diy"]):
        return True

    return False


# ── Region translation ──
_REGION_CN = {
    "Seoul, South Korea": "韩国首尔", "Seoul": "首尔",
    "Minneapolis, MN": "美国明尼阿波利斯", "Minneapolis": "明尼阿波利斯",
    "Rowland Heights, CA": "美国罗兰岗", "Rowland Heights": "罗兰岗",
    "Hong Kong, Hong Kong": "中国香港", "Hong Kong": "香港",
    "Shenzhen, China": "中国深圳", "Shenzhen": "深圳",
    "Beijing, China": "中国北京", "Beijing": "北京",
    "Shanghai, China": "中国上海", "Shanghai": "上海",
    "Tokyo, Japan": "日本东京", "Tokyo": "东京",
    "Osaka, Japan": "日本大阪", "Osaka": "大阪",
    "San Francisco, CA": "美国旧金山", "San Francisco": "旧金山",
    "Los Angeles, CA": "美国洛杉矶", "Los Angeles": "洛杉矶",
    "New York, NY": "美国纽约", "New York": "纽约",
    "London, UK": "英国伦敦", "London": "伦敦",
    "Berlin, Germany": "德国柏林", "Berlin": "柏林",
    "Paris, France": "法国巴黎", "Paris": "巴黎",
    "Taipei, Taiwan": "中国台北", "Taipei": "台北",
    "Singapore": "新加坡",
    "the United States": "美国", "United States": "美国",
    "South Korea": "韩国", "Japan": "日本",
    "China": "中国", "UK": "英国", "Germany": "德国",
    "France": "法国", "Taiwan": "中国台湾",
    "Unknown": "未知",
}

def _translate_region(region):
    if not region:
        return "未知"
    for en, cn in _REGION_CN.items():
        if en in region:
            return cn
    return region


# ── Tag translation (product blurb) ──
_TAG_EN_CN = {
    "Wireless": "无线", "Portable": "便携", "Smart": "智能",
    "Bluetooth": "蓝牙", "4K": "4K", "HD": "高清",
    "Battery": "电池", "Speaker": "音箱", "Projector": "投影仪",
    "Camera": "相机", "Keyboard": "键盘", "Mouse": "鼠标",
    "Headphones": "耳机", "Earbuds": "耳塞", "Charger": "充电器",
    "Display": "显示屏", "Monitor": "显示器", "Printer": "打印机",
    "Scanner": "扫描仪", "Robot": "机器人", "Drone": "无人机",
    "Watch": "手表", "Ring": "戒指", "Glasses": "眼镜",
    "Soundbar": "回音壁", "Earphone": "耳机",
    "Power Bank": "充电宝", "Adapter": "适配器", "Cable": "数据线",
    "Stand": "支架", "Case": "保护壳", "Cover": "保护套",
    "LED": "LED", "Laser": "激光", "UV": "紫外线",
    "CNC": "CNC数控", "3D Printer": "3D打印机", "Laser Cutter": "激光切割机",
    "Heat Press": "热压机", "Fiber": "光纤", "CO2": "CO2",
    "AI": "AI", "Gaming": "游戏", "Sports": "运动",
    "Fitness": "健身", "Health": "健康", "Sleep": "睡眠",
    "Audio": "音频", "Video": "视频", "Music": "音乐",
    "Home": "家居", "Kitchen": "厨房", "Garden": "花园",
    "Outdoor": "户外", "Travel": "旅行", "Camping": "露营",
    "Bike": "自行车", "Scooter": "滑板车", "Car": "汽车",
    "The World's First": "全球首款", "World's First": "全球首款",
    "Next-Gen": "下一代", "Ultra": "极致", "Pro": "专业版",
    "Mini": "迷你", "Max": "旗舰", "Plus": "增强版",
    "Most Funded": "最高筹资", "Best Seller": "畅销",
    "Patented": "专利技术", "Indoor": "室内",
    # Common English words in product descriptions
    "seat": "座椅", "baby": "婴儿", "children": "儿童",
    "adjustable": "可调节", "height": "高度",
    "based on": "基于", "featuring": "搭载", "with": "搭载",
    "and": "与", "the": "", "for": "面向", "of": "的",
    "is a": "是一款", "fan": "粉丝", "cinema": "电影",
    "Original Sin": "原罪", "Prelude": "序章", "Biohazard": "生化危机",
    "Dual Iris": "双虹膜", "System": "系统", "Contrast": "对比度",
    "Native": "原生", "Spindle": "主轴", "Productivity": "生产力",
    "Automatic": "自动", "Modular": "模块化", "Platform": "平台",
    "Python": "Python", "phone": "手机", "control": "控制",
    "camera": "摄像头", "sensor": "传感器", "Indoor": "室内",
    "Backyard": "后院", "Theater": "影院", "Mobile": "移动",
    "Engineered": "打造", "Desktop": "桌面级", "Power": "动力",
    "Compact": "紧凑", "Ultra-light": "超轻", "Multi-sport": "多功能运动",
    "Coach": "教练", "Series": "系列",
}

def _translate_tag(tag):
    if not tag:
        return tag
    result = tag
    for en, cn in sorted(_TAG_EN_CN.items(), key=lambda x: -len(x[0])):
        result = re.sub(re.escape(en), cn, result, flags=re.IGNORECASE)
    return result


# ── Japanese to Chinese translation ──
_JA_CN_DICT = {
    "プロジェクター": "投影仪", "スマートフォン": "智能手机", "イヤホン": "耳机",
    "スピーカー": "音箱", "カメラ": "相机", "ロボット": "机器人",
    "スマート眼鏡": "智能眼镜", "キーボード": "键盘",
    "マウス": "鼠标", "モニター": "显示器", "タブレット": "平板",
    "ワイヤレス": "无线", "Bluetooth": "蓝牙", "充電": "充电",
    "バッテリー": "电池", "デザイン": "设计", "軽量": "轻量",
    "高性能": "高性能", "革命的": "革命性", "世界初": "世界首创",
    "最軽量": "最轻", "最薄": "最薄", "日本": "日本",
    "開発": "开发", "創業": "创业", "技術": "技术",
    "完成形": "完成形态", "感動": "感动", "自由": "自由",
    "手軽": "简便", "コンパクト": "紧凑", "美しさ": "美感",
    "家庭": "家庭", "映像": "影像", "視聴": "视听",
    "プロジェクト": "项目", "目標金額": "目标金额", "支援者": "支持者",
    "残り日数": "剩余天数", "達成率": "达成率", "全額調達": "全额筹资",
    "推奨実行者": "推荐执行者", "マーク": "标记",
    "洗浄": "清洗", "高圧": "高压", "洗浄機": "清洗机",
    "次世代": "次世代", "電動": "电动", "キャリー": "搬运",
    "ワゴン": "推车", "自動停止": "自动停止", "対応": "支持",
    "軽さ": "轻便", "薄さ": "薄型", "感動を": "感动的",
    "叶える": "实现", "指先": "指尖", "オールインワン": "全能一体",
    "健康管理": "健康管理", "操作": "操作", "デバイス": "设备",
    "無料": "免费", "生涯": "终身", "作業": "作业",
    "集約": "集成", "話す": "对话", "仕事": "工作",
    "進む": "推进", "会話": "对话", "仕事する": "赋能工作",
    "アプリ": "应用", "連携": "联动", "実行型": "执行型",
    "ボイス": "语音", "レコーダー": "录音笔", "翻訳": "翻译",
    "議事録": "会议记录", "原稿": "原稿", "表示": "显示",
    "眼鏡": "眼镜", "生まれ": "诞生于", "召喚": "召唤",
    "装置": "装置", "キャラクター": "角色", "暮せる": "共生活",
    "荷物": "行李", "運び": "搬运", "楽に": "轻松",
    "指一本": "一根手指", "水": "水", "ナノバブル": "纳米气泡",
    "水素": "氢气", "酸素": "氧气", "ドリッパー": "滤水器",
    "誕生": "诞生", "飲み水": "饮用水",
}

def _ja_to_cn(text):
    if not text:
        return text
    result = text
    # Apply dictionary translations (longest first to avoid partial matches)
    for ja, cn in sorted(_JA_CN_DICT.items(), key=lambda x: -len(x[0])):
        result = result.replace(ja, cn)
    # Remove remaining hiragana/katakana but keep kanji and Chinese
    import re
    result = re.sub(r'[ぁ-ん]+', '', result)
    result = re.sub(r'[ァ-ヶ]+', '', result)
    result = re.sub(r'[！？。，、：；（）「」【】]+', '', result)
    result = re.sub(r'\s+', ' ', result).strip()
    # If result is too short or empty, use original
    return result if len(result) > 5 else text[:60]


# ── Auto-discover Wadiz ──
def _discover_wz(ctx):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto("https://www.wadiz.kr/", wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
    urls = page.evaluate("""() => {
        const links = document.querySelectorAll("a[href*='/funding/']");
        const seen = new Set(); const results = [];
        for (const a of links) {
            let href = a.href.split('?')[0];
            const m = href.match(/\\/funding\\/(\\d+)/);
            if (!m || seen.has(m[1])) continue;
            seen.add(m[1]);
            results.push(href);
        }
        return results.slice(0, 12);
    }""")
    page.close()
    return urls


# ── Scrape Wadiz ──
def _scrape_wz(ctx, url):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    # First visit homepage to get cookies
    page.goto("https://www.wadiz.kr/", wait_until="domcontentloaded", timeout=45000)
    time.sleep(3)
    # Click through to project page (avoids 403)
    funding_id = re.search(r'/funding/(\d+)', url)
    if funding_id:
        fid = funding_id.group(1)
        page.evaluate(f"""() => {{
            const link = document.querySelector('a[href*="/funding/{fid}"]');
            if (link) link.click();
        }}""")
        time.sleep(5)
    else:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        time.sleep(5)

    # Check if we landed on the page
    title = page.evaluate("document.title")
    if "Access Denied" in title:
        page.close()
        return None

    raw = page.evaluate("""() => {
        const metas = {};
        document.querySelectorAll('meta[property^="og:"], meta[name="description"]').forEach(m => {
            const key = m.getAttribute('property') || m.getAttribute('name');
            if (key && m.content) metas[key] = m.content;
        });
        const h1 = document.querySelector('h1');
        const title = h1 ? h1.textContent.trim() : (metas['og:title'] || '');
        const desc = metas['og:description'] || metas['description'] || '';
        const img = metas['og:image'] || '';
        const allText = document.body.innerText;
        const moneyM = allText.match(/([\\d,]+)\\s*원/);
        const pctM = allText.match(/(\\d+)%/);
        const backerM = allText.match(/(\\d[\\d,]*)\\s*명/);
        const dayM = allText.match(/(\\d+)\\s*일/);
        const pathParts = window.location.pathname.split('/');
        const slug = 'wz-' + pathParts[pathParts.length - 1];
        // Try to find maker name
        const makerEl = document.querySelector('[class*=maker] a, [class*=creator] a');
        const maker = makerEl ? makerEl.textContent.trim() : '';
        return {
            title, desc: desc.slice(0, 500), img, slug,
            raised_won: moneyM ? moneyM[1].replace(/,/g,'') : '0',
            pct: pctM ? parseInt(pctM[1]) : 0,
            backers: backerM ? backerM[1].replace(/,/g,'') : '0',
            days_left: dayM ? dayM[1] : '',
            maker,
        };
    }""")

    if not raw or not raw.get("title") or raw["title"] == "Access Denied":
        page.close()
        return None

    try:
        page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{raw['slug']}_page.png"), full_page=False)
    except:
        pass
    page.close()

    # Download hero image
    if raw.get("img"):
        try:
            _dl(raw["img"], os.path.join(RADAR_DIR, "images"), f"{raw['slug']}.jpg", "https://www.wadiz.kr/")
        except:
            pass

    # Translate Korean to Chinese
    title_cn = _ko_to_cn(raw["title"])
    desc_cn = _ko_to_cn(raw["desc"])

    pl = int(raw.get("raised_won", 0))
    bk = int(raw.get("backers", 0))
    pct = raw.get("pct", 0)

    prod = {
        "name": title_cn.split("|")[0].strip()[:60] if "|" in title_cn else title_cn[:60],
        "cat": _smart_cat(title_cn, desc_cn),
        "status": "live",
        "raised": f"₩{pl:,}",
        "heat": min(100, int(pl / 1000000)) if pl else 0,
        "tag": desc_cn[:60] if desc_cn else raw["slug"],
        "slug": raw["slug"],
        "img": raw['slug'],
        "platform": "Wadiz",
        "region": "韩国",
        "maker": f"Wadiz · {raw.get('maker', '韩国')}",
        "src": url,
        "src_label": "Wadiz",
        "accent": "89,113,135",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{title_cn} {desc_cn}".lower() for k in ["ai", "gpt", "llm", "人工智能"]),
        "card_verdict": _gen_verdict_smart(title_cn, desc_cn, "", "Wadiz", pct, bk, _smart_cat(title_cn, desc_cn)),
        "brief": {
            "topbar": f"{title_cn[:30]} · 科技 · Wadiz",
            "eyebrow": desc_cn[:40] if desc_cn else "Wadiz 众筹",
            "h1": title_cn[:80],
            "subtitle": desc_cn[:200] if desc_cn else "",
            "verdict": f"Wadiz 众筹达成率 {pct}%，已筹 ₩{pl:,}，{bk} 名支持者。",
            "specs": [["平台", "Wadiz"], ["地区", "韩国"], ["货币", "韩元"]],
            "kpis": [
                ["已筹金额", f"₩{pl:,}", "在 Wadiz 上筹得"],
                ["达成率", f"{pct}%", "众筹目标"],
                ["支持者", str(bk), "名支持者"],
                ["状态", "众筹中", f"剩余 {raw.get('days_left', '?')} 天" if raw.get('days_left') else ""],
            ],
            "positioning": [
                "它不是什么：不是一款成熟的消费级产品，而是 Wadiz 上的众筹项目。",
                f"真正解决的活：{desc_cn[:120] if desc_cn else '通过差异化设计满足特定需求'}。",
                "主要竞品：同类众筹平台上的类似产品，以及已上市的成熟品牌。",
            ],
            "why": [
                ["差异化定位", desc_cn[:80] if desc_cn else "产品具有独特的差异化卖点"],
                ["市场验证", f"众筹达成率 {pct}%" if pct > 0 else "众筹阶段"],
                ["韩国品质", "Wadiz 平台上的韩国创新项目"],
            ],
            "opportunities": [
                f"众筹达成率 {pct}%，市场需求得到初步验证" if pct > 100 else "众筹进行中",
                f"{bk} 名支持者" if bk > 0 else "支持者数据待更新",
                "韩国制造品质背书",
            ],
            "risks": [
                "众筹产品交付风险高，量产质量与时间表不确定",
                "跨境购买的物流和售后保障问题",
                "韩元汇率波动可能影响最终价格",
            ],
            "conclusion": f"{title_cn[:30]} 在 Wadiz 上以 {pct}% 达成率获得了 {bk} 名支持者的关注。对我方团队而言，该产品的差异化思路值得参考。",
            "sources": url,
        }
    }

    with open(os.path.join(RADAR_DIR, "briefs", f"{raw['slug']}.json"), "w") as f:
        json.dump(prod, f, ensure_ascii=False, indent=2)
    return prod


# ── Korean to Chinese translation ──
_KO_CN_DICT = {
    "프로젝트": "项目", "성공": "成功", "마감": "截止", "남은": "剩余",
    "일": "天", "명": "人", "원": "元", "달성": "达成",
    "스마트": "智能", "무선": "无线", "충전": "充电", "배터리": "电池",
    "디자인": "设计", "혁신": "创新", "세계 최초": "世界首创",
    "가벼운": "轻量", "강력한": "强力", "편리한": "便捷",
    "캠핑": "露营", "야외": "户外", "가정": "家庭",
    "키보드": "键盘", "마우스": "鼠标", "스피커": "音箱",
    "카메라": "相机", "이어폰": "耳机", "헤드폰": "耳机",
    "프로젝터": "投影仪", "모니터": "显示器", "태블릿": "平板",
    "로봇": "机器人", "드론": "无人机", "센서": "传感器",
    "건강": "健康", "운동": "运动", "피트니스": "健身",
    "요가": "瑜伽", "마사지": "按摩", "수면": "睡眠",
    "홈": "家居", "주방": "厨房", "청소": "清洁",
    "자동차": "汽车", "전동": "电动", "보조": "辅助",
    "레저": "休闲", "여행": "旅行", "아웃도어": "户外",
    "교육": "教育", "강의": "课程", "학습": "学习",
    "완성": "完成", "누적": "累计", "최고": "最高",
    "인기": "人气", "한정": "限量", "독점": "独家",
    "선물": "礼物", "패키지": "套装", "에디션": "版",
}

def _ko_to_cn(text):
    if not text:
        return text
    result = text
    for ko, cn in sorted(_KO_CN_DICT.items(), key=lambda x: -len(x[0])):
        result = result.replace(ko, cn)
    # Remove remaining Korean characters
    import re
    result = re.sub(r'[가-힣]+', '', result)
    result = re.sub(r'\s+', ' ', result).strip()
    return result if len(result) > 5 else text[:60]


# ── Scrape Kickstarter ──
def _scrape_ks(ctx, url):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(8)

    # Try window.current_project first (legacy), fall back to DOM/OG extraction
    raw = page.evaluate("""() => {
        // Method 1: window.current_project (may not exist on newer KS pages)
        const p = window.current_project;
        if (p && p.data) {
            const d = p.data;
            return {
                name: d.name||'', blurb: d.blurb||'', slug: d.slug||'',
                state: d.state||'', goal: d.goal||0, pledged: d.pledged||0,
                backers_count: d.backers_count||0, currency: d.currency||'USD',
                currency_symbol: d.currency_symbol||'$',
                photo: d.photo||null, video: d.video||null,
                creator: d.creator||null, category: d.category||null,
                location: d.location||null, staff_pick: d.staff_pick||false,
            };
        }

        // Method 2: OG meta tags + DOM scraping (fallback)
        const metas = {};
        document.querySelectorAll('meta[property^="og:"], meta[name="description"]').forEach(m => {
            const key = m.getAttribute('property') || m.getAttribute('name');
            if (key && m.content) metas[key] = m.content;
        });

        const title = (metas['og:title'] || document.title || '').replace(' by Kickstarter', '').trim();
        const desc = (metas['og:description'] || metas['description'] || '');
        const img = metas['og:image'] || '';
        const allText = document.body ? document.body.innerText : '';

        // Extract money amounts
        const pledgedM = allText.match(/pledged of[\\s$€£¥]*([\\d,]+)/i) || allText.match(/\\$([\\d,]+)\\s*pledged/i);
        const goalM = allText.match(/pledged of[\\s$€£¥]*[\\d,]+[\\s$€£¥]*([\\d,]+)/i) || allText.match(/goal[\\s$€£¥]*([\\d,]+)/i);
        const backerM = allText.match(/(\\d[\\d,]*)\\s*(?:backers|支持者)/i);
        const pctM = allText.match(/(\\d+)%/);

        // Extract location
        const locEl = document.querySelector('[class*="location"], [data-test="location"]');
        const locText = locEl ? locEl.textContent.trim() : '';

        // Extract creator
        const creatorEl = document.querySelector('[class*="creator"] a, [class*="Created by"] a, [class*="maker"] a');
        const creatorName = creatorEl ? creatorEl.textContent.trim() : '';

        // Extract category
        const catEl = document.querySelector('[class*="category"] a, a[href*="/discover/categories/"]');
        const catText = catEl ? catEl.textContent.trim() : '';

        // Extract slug from URL
        const pathParts = window.location.pathname.split('/');
        const slug = pathParts[pathParts.length - 1].split('?')[0];

        // State: check for live/ended indicators
        const isEnded = allText.includes('Funding period ended') || allText.includes('Successfully funded');
        const isCanceled = allText.includes('Funding Canceled') || allText.includes('canceled');
        const stateText = isCanceled ? 'canceled' : (isEnded ? 'successful' : 'live');

        return {
            name: title, blurb: desc.split('. ')[0], slug: slug,
            state: stateText,
            goal: goalM ? parseInt(goalM[1].replace(/,/g,'')) : 0,
            pledged: pledgedM ? parseInt(pledgedM[1].replace(/,/g,'')) : 0,
            backers_count: backerM ? parseInt(backerM[1].replace(/,/g,'')) : 0,
            currency: 'USD', currency_symbol: '$',
            photo: img ? {full: img, '1024x576': img, '1536x864': img} : null,
            video: null,
            creator: creatorName ? {name: creatorName} : null,
            category: catText ? {name: catText} : null,
            location: locText ? {displayable_name: locText} : null,
            staff_pick: allText.includes('Project We Love'),
        };
    }""")
    if not raw or (not raw.get("name") and raw.get("blurb","") == ""):
        page.close()
        return None

    slug = raw.get("slug", "")
    for y in range(0, 8000, 300):
        page.evaluate(f"window.scrollTo(0, {y})"); time.sleep(0.1)
    time.sleep(2)
    try:
        page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{slug}_page.png"), full_page=False)
    except:
        pass
    page.close()

    # Download hero
    if raw.get("photo") and isinstance(raw["photo"], dict):
        hu = raw["photo"].get("1536x864") or raw["photo"].get("1024x576") or raw["photo"].get("full")
        if hu:
            try:
                _dl(hu, os.path.join(RADAR_DIR, "images"), f"{slug}.jpg", "https://www.kickstarter.com/")
            except:
                pass

    return _build_product(raw, "Kickstarter", url, slug)


# ── Scrape Indiegogo ──
def _scrape_igg(ctx, url):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(6)
    for y in range(0, 5000, 500):
        page.evaluate(f"window.scrollTo(0, {y})"); time.sleep(0.2)
    time.sleep(2)

    raw = page.evaluate("""() => {
        const metas = {};
        document.querySelectorAll('meta[property^="og:"], meta[name="description"]').forEach(m => {
            const key = m.getAttribute('property') || m.getAttribute('name');
            if (key && m.content) metas[key] = m.content;
        });
        const h1 = document.querySelector('h1');
        const title = h1 ? h1.textContent.trim() : (metas['og:title'] || '');
        const desc = metas['og:description'] || metas['description'] || '';
        const img = metas['og:image'] || '';
        const allText = document.body.innerText;
        const pctM = allText.match(/(\\d+)%/);
        const moneyM = allText.match(/\\$([\\d,]+)/);
        const backerM = allText.match(/(\\d[\\d,]*)\\s*(?:backers|支持者)/i);
        const catEl = document.querySelector('[class*=category]');
        const catText = catEl ? catEl.textContent.trim() : '';
        const creatorEl = document.querySelector('[class*=creator] a, [class*=team] a');
        const creator = creatorEl ? creatorEl.textContent.trim() : '';
        const pathParts = window.location.pathname.split('/');
        const slug = pathParts[pathParts.length - 1].split('?')[0];
        return {
            title, desc, img, slug,
            pct: pctM ? parseInt(pctM[1]) : 0,
            raised: moneyM ? moneyM[1].replace(/,/g,'') : '0',
            backers: backerM ? backerM[1].replace(/,/g,'') : '0',
            category: catText, creator,
        };
    }""")
    try:
        page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{raw['slug']}_page.png"), full_page=False)
    except:
        pass
    page.close()

    # Download hero image
    if raw.get("img"):
        try:
            _dl(raw["img"], os.path.join(RADAR_DIR, "images"), f"{raw['slug']}.jpg", "https://www.indiegogo.com/")
        except:
            pass

    # Build product in KS-compatible format
    igg_cat = _smart_cat(raw.get("title",""), raw.get("desc",""))
    if igg_cat == "other":
        igg_cat = _igg_cat(raw.get("category", ""))
    pl = int(raw.get("raised", 0))
    bk = int(raw.get("backers", 0))
    pct = raw.get("pct", 0)

    tag_cn = _translate_tag(raw["desc"][:60]) if raw["desc"] else raw["slug"]

    prod = {
        "name": raw["title"].split(" by ")[0].strip() if raw["title"] else raw["slug"],
        "cat": igg_cat,
        "status": "live",
        "raised": f"${pl:,.0f}",
        "heat": min(100, int(pl/1000)) if pl else 0,
        "tag": tag_cn,
        "slug": raw["slug"],
        "img": raw['slug'],
        "platform": "Indiegogo",
        "region": "海外",
        "maker": f"Indiegogo · {raw.get('creator','未知')}",
        "src": url,
        "src_label": "Indiegogo",
        "accent": ACCENT.get(igg_cat, "104,115,125"),
        "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{raw['title']} {raw['desc']}".lower() for k in ["ai","gpt","llm"]),
        "card_verdict": _gen_verdict_smart(raw["title"], raw["desc"], "", "Indiegogo", pct, bk, igg_cat),
        "brief": {
            "topbar": f"{raw['title'][:40]} · {CAT_CN.get(igg_cat,'科技')} · Indiegogo",
            "eyebrow": raw["desc"][:40] if raw["desc"] else "Indiegogo 众筹",
            "h1": raw["title"][:80] if raw["title"] else raw["slug"],
            "subtitle": raw["desc"][:200] if raw["desc"] else "",
            "verdict": f"Indiegogo 众筹达成率 {pct}%，已筹 ${pl:,.0f}，{bk} 名支持者。",
            "specs": [["平台","Indiegogo"], ["品类", raw.get("category","科技")], ["创作者", raw.get("creator","未知")]],
            "kpis": [
                ["已筹金额", f"${pl:,.0f}", "在 Indiegogo 上筹得"],
                ["达成率", f"{pct}%", "众筹目标"],
                ["支持者", str(bk), "名支持者"],
                ["状态", "众筹中", ""],
            ],
            "positioning": [
                f"它不是什么：不是一款成熟的消费级产品，而是 Indiegogo 上的众筹项目。",
                f"真正解决的活：{raw['desc'][:120] if raw['desc'] else '通过差异化设计满足特定需求'}。",
                f"主要竞品：同类众筹平台上的类似产品，以及已上市的成熟品牌。",
            ],
            "why": [
                ["差异化定位", raw["desc"][:80] if raw["desc"] else "产品具有独特的差异化卖点"],
                ["市场验证", f"众筹达成率 {pct}%" if pct > 0 else "众筹阶段"],
                ["平台背书", "Indiegogo 平台上的创新项目"],
            ],
            "opportunities": [
                f"众筹达成率 {pct}%，市场需求得到初步验证" if pct > 100 else "众筹进行中",
                f"{bk} 名支持者" if bk > 0 else "支持者数据待更新",
                "若能按时交付，可建立早期用户口碑",
            ],
            "risks": [
                "众筹产品交付风险高，量产质量与时间表不确定",
                "Indiegogo 平台的众筹保障机制弱于 Kickstarter",
                "硬件产品的供应链和品控挑战巨大",
            ],
            "conclusion": f"{raw['title'][:30]} 在 Indiegogo 上以 {pct}% 达成率获得了 {bk} 名支持者的关注。对我方团队而言，该产品的差异化思路值得参考。",
            "sources": url,
        }
    }

    with open(os.path.join(RADAR_DIR, "briefs", f"{raw['slug']}.json"), "w") as f:
        json.dump(prod, f, ensure_ascii=False, indent=2)
    return prod


# ── Shared helpers ──
def _build_product(raw, platform, url, slug):
    cat = _smart_cat(raw.get("name",""), raw.get("blurb",""))
    if cat == "other":
        cat = _cat(raw.get("category"))
    accent = ACCENT.get(cat, "104,115,125")
    pl = raw.get("pledged",0); gl = raw.get("goal",0)
    pct = int(pl/gl*100) if gl else 0
    st = raw.get("state","")
    stl = {"live":"众筹中","successful":"已达成"}.get(st, st)
    cn = CAT_CN.get(cat,"科技")
    cr = raw.get("creator",{}); crn = cr.get("name","") if isinstance(cr,dict) else ""
    lo = raw.get("location",{}); reg = lo.get("displayable_name","未知") if isinstance(lo,dict) else "未知"
    bl = raw.get("blurb",""); nm = raw.get("name","")
    bk = raw.get("backers_count",0)

    # Translate to Chinese
    reg_cn = _translate_region(reg)
    tag_cn = _translate_tag(bl[:60]) if bl else nm[:60]

    prod = {
        "name": nm, "cat": cat,
        "status": "live" if st=="live" else ("funded" if st=="successful" else "other"),
        "raised": f"{raw.get('currency_symbol','$')}{pl:,.0f}",
        "heat": min(100, int(pl/1000)) if pl else 0,
        "tag": tag_cn,
        "slug": slug, "img": slug,
        "platform": platform, "region": reg_cn,
        "maker": f"{platform} · {reg_cn}",
        "src": url, "src_label": platform,
        "accent": accent, "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{nm} {bl}".lower() for k in ["ai","gpt","llm"]),
        "card_verdict": _gen_verdict_smart(nm, bl, tag_cn, platform, pct, bk, cat),
        "brief": {
            "topbar": f"{nm} · {cn} · {platform}",
            "eyebrow": bl.split("|")[0].strip()[:40] if "|" in bl else bl[:40],
            "h1": bl[:80] if bl else nm,
            "subtitle": f"{bl}。{crn} 出品，来自 {reg}。",
            "verdict": f"众筹达成率 {pct}%，{'市场兴趣得到验证' if pct>100 else '仍在验证中'}。成败关键在于量产交付与核心功能的实际体验。",
            "specs": [["平台",platform]]+([["品类",raw["category"]["name"]]] if raw.get("category") else [])+[["地区",reg]]+([["Staff Pick","是"]] if raw.get("staff_pick") else []),
            "kpis": [
                ["已筹金额", f"{raw.get('currency_symbol','$')}{pl:,.0f}", f"在 {platform} 上筹得"],
                ["达成率", f"{pct:,}%", f"目标 {raw.get('currency_symbol','$')}{gl:,.0f}"],
                ["支持者", str(bk), "名支持者"],
                ["状态", stl, "Staff Pick" if raw.get("staff_pick") else ""],
            ],
            "positioning": [
                f"它不是什么：不是一款成熟的消费级{cn}产品，而是一个众筹阶段的创新项目。",
                f"真正解决的活：{bl[:120] if bl else '通过差异化设计满足特定需求'}。",
                f"主要竞品：同类众筹平台上的类似产品，以及已上市的成熟品牌。",
            ],
            "why": [
                ["差异化定位", bl[:80] if bl else "产品具有独特的差异化卖点"],
                ["市场验证", f"众筹达成率 {pct}%，市场兴趣得到验证" if pct>100 else "众筹阶段，市场验证中"],
                ["团队背景", f"{crn} 出品，来自 {reg}" if crn else f"{platform} 创新团队"],
            ],
            "opportunities": [
                f"众筹达成率 {pct}%，市场需求得到初步验证" if pct>100 else "众筹进行中，需关注后续表现",
                f"{bk} 名支持者显示了一定的市场热度" if bk>50 else "支持者数量较少，需观察增长",
                "若能按时交付并保证品质，可建立早期用户口碑",
            ],
            "risks": [
                "众筹产品交付风险高，量产质量与时间表不确定",
                "硬件产品的供应链和品控对初创团队挑战巨大",
                f"支持者规模 {'偏小，市场验证不足' if bk<200 else '尚可，但仍需观察'}",
            ],
            "conclusion": f"{nm} 在 {platform} 上以 {pct}% 达成率获得了 {bk} 名支持者的关注。对我方团队而言，该产品的差异化思路值得在后续产品规划中参考。",
            "sources": url,
        }
    }

    with open(os.path.join(RADAR_DIR, "briefs", f"{slug}.json"), "w") as f:
        json.dump(prod, f, ensure_ascii=False, indent=2)
    return prod


def _ensure_html():
    idx = os.path.join(RADAR_DIR, "index.html")
    brief = os.path.join(RADAR_DIR, "briefs", "brief.html")
    if not os.path.exists(idx):
        print("  Downloading index.html...")
        urllib.request.urlretrieve("https://dev.hannto.com/s/radar/index.html", idx)
    if not os.path.exists(brief):
        print("  Downloading brief.html...")
        urllib.request.urlretrieve("https://dev.hannto.com/s/radar/briefs/brief.html", brief)


def _cat(c):
    if not c: return "other"
    n = (c.get("name","") or "").lower()
    for k,v in CAT_MAP.items():
        if k in n: return v
    return "other"


def _gen_verdict_smart(name, desc, tag, platform, pct, backers, cat):
    """Generate a specific, informative one-line verdict from PM perspective."""
    text = f"{name} {tag} {desc}"

    # Find what the product IS
    product_type = ""
    kw_map = {
        "camera": "相机", "printer": "打印机", "projector": "投影仪",
        "speaker": "音箱", "headphone": "耳机", "earbuds": "耳塞",
        "keyboard": "键盘", "mouse": "鼠标", "monitor": "显示器",
        "drone": "无人机", "robot": "机器人", "watch": "手表",
        "ring": "戒指", "glasses": "眼镜", "scooter": "滑板车",
        "gimbal": "稳定器", "tripod": "三脚架", "lens": "镜头",
        "cnc": "CNC", "laser": "激光设备", "3d printer": "3D打印机",
        "heat press": "热压机", "egpu": "外置显卡", "mini pc": "迷你电脑",
        "wagon": "推车", "car seat": "儿童座椅", "boombox": "音箱",
        "yoga": "瑜伽垫", "microphone": "麦克风", "amplifier": "功放",
        "purifier": "净化器", "vacuum": "吸尘器", "mop": "拖地机",
        "blender": "搅拌机", "brewer": "咖啡机", "grinder": "研磨机",
        "earphone": "耳机", "headset": "头戴耳机", "soundbar": "回音壁",
        "power bank": "充电宝", "charger": "充电器", "adapter": "适配器",
        "hub": "扩展坞", "dock": "底座", "cable": "数据线",
        "stand": "支架", "case": "保护壳", "cover": "保护套",
        "tracker": "追踪器", "sensor": "传感器", "lock": "门锁",
        "bell": "门铃", "camera": "摄像头", "thermostat": "温控器",
        "light": "灯具", "lamp": "台灯", "led": "LED灯",
        "mattress": "床垫", "pillow": "枕头", "blanket": "毯子",
        "shoe": "鞋子", "insole": "鞋垫",
    }
    for kw, cn in kw_map.items():
        if kw in text.lower():
            product_type = cn
            break

    # Find key differentiator
    differentiator = ""
    diff_kw = {
        "wireless": "无线", "portable": "便携", "smart": "智能",
        "ai": "AI", "4k": "4K", "oled": "OLED", "mini": "迷你",
        "ultra": "极致", "pro": "专业版", "foldable": "可折叠",
        "modular": "模块化", "detachable": "可拆卸", "waterproof": "防水",
        "solar": "太阳能", "fast charge": "快充", "noise cancel": "降噪",
        "stereo": "立体声", "bluetooth": "蓝牙", "wifi": "WiFi",
        "usb-c": "USB-C", "thunderbolt": "雷电", "magnetic": "磁吸",
        "rechargeable": "可充电", "reusable": "可重复使用",
        "eco": "环保", "sustainable": "可持续", "compact": "紧凑",
        "lightweight": "轻量", "ultra-thin": "超薄", "ultra-light": "超轻",
        "high speed": "高速", "high power": "大功率", "long range": "远距",
        "real-time": "实时", "automatic": "自动", "remote": "遥控",
        "voice": "语音", "touch": "触控", "gesture": "手势",
        "transparent": "透明", "foldable": "折叠",
    }
    for kw, cn in diff_kw.items():
        if kw in text.lower():
            differentiator = cn
            break

    # Find use case / scenario
    scenario = ""
    sc_kw = {
        "camping": "露营", "outdoor": "户外", "travel": "旅行",
        "home": "家居", "office": "办公", "kitchen": "厨房",
        "gaming": "游戏", "fitness": "健身", "sports": "运动",
        "kids": "儿童", "baby": "婴儿", "pet": "宠物",
        "car": "车载", "desk": "桌面", "pocket": "口袋",
        "wearable": "穿戴", "palm": "掌上",
    }
    for kw, cn in sc_kw.items():
        if kw in text.lower():
            scenario = cn
            break

    # Build verdict
    parts = []

    # Core description: what is it + key feature
    if product_type:
        if differentiator:
            parts.append(f"一款{differentiator}的{product_type}")
        else:
            parts.append(f"一款{product_type}产品")
    elif differentiator:
        parts.append(f"{differentiator}的创新产品")
    else:
        # Fallback: extract from title
        short_name = name.split("|")[0].split("—")[0].split("–")[0].strip()[:20]
        parts.append(f"「{short_name}」")

    # Add scenario if found
    if scenario:
        parts[0] += f"，面向{scenario}场景"

    # Add market signal
    if pct > 5000:
        parts.append(f"达成率{pct}%，市场反响极强")
    elif pct > 1000:
        parts.append(f"达成率{pct}%，超额完成")
    elif pct > 100:
        parts.append(f"达成率{pct}%，已过目标")
    elif pct > 0:
        parts.append(f"达成率{pct}%，进行中")
    else:
        parts.append("刚上线，待验证")

    # Add platform/region
    region = {"Kickstarter": "美国", "Indiegogo": "美国", "Makuake": "日本", "Wadiz": "韩国"}.get(platform, "")
    if region:
        parts.append(f"{region}平台")

    return "，".join(parts) + "。"


def _smart_cat(name, desc=""):
    """Smart category detection based on product name and description."""
    text = f"{name} {desc}".lower()

    # Craft/DIY (laser, CNC, 3D print, UV, inkjet, etc.) — template taxonomy has craft only
    if any(k in text for k in ["printer", "3d print", "laser cut", "laser engrave", "heat press", "cnc", "uv", "mopa", "fiber laser", "co2 laser", "切割", "打印", "印刷", "热压", "激光", "maker", "engraver"]):
        return "craft"

    # Photo / Camera / Projector
    if any(k in text for k in ["camera", "projector", "lens", "photo", "video", "gimbal", "tripod", "drone", "无人机", "相机", "投影", "镜头", "运动相机", "action cam"]):
        return "photo"

    # Audio / Speaker / Headphones
    if any(k in text for k in ["speaker", "headphone", "earbuds", "earphone", "audio", "sound", "boombox", "soundbar", "amplifier", "microphone", "音箱", "耳机", "音频", "音响", "喇叭"]):
        return "audio"

    # Wearable (but not computer accessories)
    if any(k in text for k in ["wearable", "watch", "band", "ring", "glasses", "smart glass", "穿戴", "手表", "戒指", "眼镜", "手环"]):
        # Exclude computer accessories
        if not any(k in text for k in ["egpu", "gpu", "mini pc", "desktop", "laptop", "computer"]):
            return "wearable"

    # Smart Home
    if any(k in text for k in ["smart home", "thermostat", "lock", "bell", "alarm", "purifier", "humidifier", "diffuser", "vacuum", "mop", "cleaner", "智能家居", "净化器", "扫地", "门锁"]):
        return "smarthome"

    # Mobility
    if any(k in text for k in ["scooter", "bike", "ebike", "car", "vehicle", "seat", "wheel", "出行", "滑板车", "自行车", "电动车", "座椅"]):
        return "mobility"

    # Health
    if any(k in text for k in ["health", "sleep", "massager", "healthcare", "健康", "按摩", "医疗"]):
        return "health"

    # Sport / Fitness
    if any(k in text for k in ["sport", "fitness", "gym", "ball", "bike", "run", "yoga", "exercise", "workout", "运动", "健身", "球", "瑜伽", "跑步", "训练", "锻炼"]):
        return "sport"

    # Gaming
    if any(k in text for k in ["gaming", "game", "console", "handheld", "controller", "游戏", "手柄", "掌机"]):
        return "gaming"

    # Craft / DIY
    if any(k in text for k in ["craft", "diy", "maker", "tool", "手工", "工具", "创客"]):
        return "craft"

    return "other"


def _igg_cat(text):
    t = text.lower()
    for k, v in IGG_CAT_MAP.items():
        if k in t: return v
    return "other"


def _dl(url, out, fname, referer=""):
    fp = os.path.join(out, fname)
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0","Referer":referer})
        with urllib.request.urlopen(req, timeout=15) as r:
            with open(fp, "wb") as f: f.write(r.read())
        return fp
    except: return None


# ── Category maps ──
CAT_MAP = {
    "photography": "photo", "camera equipment": "photo",
    "print": "print", "printing": "print",
    "crafts": "craft", "diy": "craft",
    "audio": "audio", "wearables": "wearable",
    "smart home": "smarthome", "gadgets": "other",
    "technology": "other", "design": "other",
}


def _git_sync():
    """每日洞察结果自动提交并推送到 GitHub，不留在本机。"""
    import subprocess
    repo = os.path.dirname(os.path.abspath(__file__))
    try:
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
        # 无变更则跳过
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo).returncode == 0:
            print("Git: no changes to commit")
            return
        msg = f"radar auto-update {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\nCo-Authored-By: Claude Code <noreply@anthropic.com>"
        subprocess.run(["git", "commit", "-m", msg], cwd=repo, check=True, capture_output=True)
        r = subprocess.run(["git", "push", "origin", "main"], cwd=repo, capture_output=True, text=True, timeout=60)
        print("Git: pushed to origin/main" if r.returncode == 0 else f"Git: push failed: {r.stderr.strip()}")
    except Exception as e:
        print(f"Git sync failed: {e}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args == ["--all"]:
        build(auto_igg=True, auto_ks=True, auto_mk=True, auto_wz=True)
    elif args == ["--igg"]:
        build(auto_igg=True)
    elif args == ["--ks"]:
        build(auto_ks=True)
    elif args == ["--mk"]:
        build(auto_mk=True)
    elif args == ["--wz"]:
        build(auto_wz=True)
    else:
        build(urls=args)
    _git_sync()
