#!/usr/bin/env python3
"""Build radar system from Kickstarter & Indiegogo data.

Usage:
  python3 build.py <url1> <url2> ...          # scrape specific URLs
  python3 build.py --igg                      # auto-scrape Indiegogo trending tech
  python3 build.py --ks                       # auto-scrape Kickstarter trending tech
  python3 build.py --all                      # both platforms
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
CAT_CN = {"photo":"摄影","print":"打印","craft":"手工","audio":"音频",
          "wearable":"穿戴","smarthome":"智能家居","other":"科技"}


def build(urls=None, auto_igg=False, auto_ks=False):
    for d in ["data","briefs","images"]:
        os.makedirs(os.path.join(RADAR_DIR, d), exist_ok=True)
    _ensure_html()

    # Auto-discover URLs
    all_urls = list(urls or [])
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])

        if auto_igg or auto_ks:
            ctx = br.new_context(user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36", viewport={"width":1440,"height":900}, locale="zh-CN")
            if auto_igg:
                print("=== Discovering Indiegogo tech projects ===")
                igg_urls = _discover_igg(ctx)
                all_urls.extend(igg_urls)
                print(f"  Found {len(igg_urls)} Indiegogo projects")
            if auto_ks:
                print("=== Discovering Kickstarter tech projects ===")
                ks_urls = _discover_ks(ctx)
                all_urls.extend(ks_urls)
                print(f"  Found {len(ks_urls)} Kickstarter projects")
            ctx.close()

        # Scrape each URL
        products = []
        for i, url in enumerate(all_urls):
            platform = "Indiegogo" if "indiegogo" in url else "Kickstarter"
            print(f"\n[{i+1}/{len(all_urls)}] [{platform}] {url.split('/')[-1][:60]}")
            ctx = br.new_context(user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36", viewport={"width":1440,"height":900}, locale="zh-CN")
            try:
                if "indiegogo" in url:
                    prod = _scrape_igg(ctx, url)
                else:
                    prod = _scrape_ks(ctx, url)
                if prod:
                    products.append(prod)
                    print(f"  OK: {prod['name'][:50]}")
                else:
                    print(f"  SKIP")
            except Exception as e:
                print(f"  FAIL: {e}")
            ctx.close()

        br.close()

    # Merge with existing products
    existing = []
    pp = os.path.join(RADAR_DIR, "data", "products.json")
    if os.path.exists(pp):
        with open(pp) as f:
            existing = json.load(f)
    # Merge: keep existing, add new (dedupe by slug)
    seen = {p["slug"] for p in existing}
    for prod in products:
        if prod["slug"] not in seen:
            existing.append(prod)
            seen.add(prod["slug"])

    with open(pp, "w") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    print(f"\n{'='*60}")
    print(f"Total: {len(existing)} products ({len(products)} new)")
    print(f"Open: http://localhost:8765/")


# ── Auto-discover Indiegogo ──
def _discover_igg(ctx):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto("https://www.indiegogo.com/zh/explore/technology?sort=trending", wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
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
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto("https://www.kickstarter.com/discover/advanced?category_id=16&sort=most_funded&seed=2851098&page=1", wait_until="domcontentloaded", timeout=45000)
    time.sleep(5)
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
    return urls


# ── Scrape Kickstarter ──
def _scrape_ks(ctx, url):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(8)

    raw = page.evaluate("""() => {
        const p = window.current_project;
        if (!p || !p.data) return null;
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
    }""")
    if not raw: page.close(); return None

    slug = raw["slug"]
    for y in range(0, 8000, 300):
        page.evaluate(f"window.scrollTo(0, {y})"); time.sleep(0.1)
    time.sleep(2)
    page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{slug}_page.png"), full_page=False)
    page.close()

    # Download hero
    if raw.get("photo"):
        hu = raw["photo"].get("1536x864") or raw["photo"].get("1024x576") or raw["photo"].get("full")
        if hu: _dl(hu, os.path.join(RADAR_DIR, "images"), f"{slug}.jpg", "https://www.kickstarter.com/")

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
    page.screenshot(path=os.path.join(RADAR_DIR, "images", f"{raw['slug']}_page.png"), full_page=False)
    page.close()

    # Download hero image
    if raw.get("img"):
        _dl(raw["img"], os.path.join(RADAR_DIR, "images"), f"{raw['slug']}.jpg", "https://www.indiegogo.com/")

    # Build product in KS-compatible format
    igg_cat = _igg_cat(raw.get("category", ""))
    pl = int(raw.get("raised", 0))
    bk = int(raw.get("backers", 0))
    pct = raw.get("pct", 0)

    prod = {
        "name": raw["title"].split(" by ")[0].strip() if raw["title"] else raw["slug"],
        "cat": igg_cat,
        "status": "live",
        "raised": f"${pl:,.0f}",
        "heat": min(100, int(pl/1000)) if pl else 0,
        "tag": raw["desc"][:60] if raw["desc"] else raw["slug"],
        "slug": raw["slug"],
        "img": raw["slug"],
        "platform": "Indiegogo",
        "region": "海外",
        "maker": f"Indiegogo · {raw.get('creator','未知')}",
        "src": url,
        "src_label": "Indiegogo",
        "accent": ACCENT.get(igg_cat, "104,115,125"),
        "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{raw['title']} {raw['desc']}".lower() for k in ["ai","gpt","llm"]),
        "card_verdict": f"Indiegogo 众筹中的{CAT_CN.get(igg_cat,'科技')}产品，达成率 {pct}%。",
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

    prod = {
        "name": nm, "cat": cat,
        "status": "live" if st=="live" else ("funded" if st=="successful" else "other"),
        "raised": f"{raw.get('currency_symbol','$')}{pl:,.0f}",
        "heat": min(100, int(pl/1000)) if pl else 0,
        "tag": bl[:60] if bl else nm[:60],
        "slug": slug, "img": slug,
        "platform": platform, "region": reg,
        "maker": f"{platform} · {reg}",
        "src": url, "src_label": platform,
        "accent": accent, "date": datetime.now().strftime("%Y-%m-%d"),
        "ai_native": any(k in f"{nm} {bl}".lower() for k in ["ai","gpt","llm"]),
        "card_verdict": f"一款主打差异化的{cn}，成败取决于量产交付与市场接受度。",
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


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args == ["--all"]:
        build(auto_igg=True, auto_ks=True)
    elif args == ["--igg"]:
        build(auto_igg=True)
    elif args == ["--ks"]:
        build(auto_ks=True)
    else:
        build(urls=args)
