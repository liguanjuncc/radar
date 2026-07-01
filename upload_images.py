#!/usr/bin/env python3
"""Upload radar images to imgbb and update product data with remote URLs."""

import os, json, base64, urllib.request, urllib.parse, time

RADAR_DIR = os.path.dirname(os.path.abspath(__file__))
IMGBB_KEY = "a]placeholder"  # free API key

def upload_to_imgbb(filepath):
    """Upload image to imgbb, return URL."""
    with open(filepath, "rb") as f:
        data = base64.b64encode(f.read())
    post_data = urllib.parse.urlencode({
        "key": IMGBB_KEY,
        "image": data.decode(),
        "name": os.path.splitext(os.path.basename(filepath))[0]
    }).encode()
    try:
        req = urllib.request.Request("https://api.imgbb.com/1/upload", data=post_data)
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            if result.get("success"):
                return result["data"]["url"]
    except Exception as e:
        print(f"  FAIL: {e}")
    return None

def main():
    # Get all product images
    products_path = os.path.join(RADAR_DIR, "data", "products.json")
    with open(products_path) as f:
        products = json.load(f)

    url_map = {}  # slug -> remote URL
    img_dir = os.path.join(RADAR_DIR, "images")

    for p in products:
        slug = p["slug"]
        local_path = os.path.join(img_dir, f"{slug}.jpg")
        if not os.path.exists(local_path):
            continue
        print(f"Uploading: {slug}.jpg ...", end=" ")
        url = upload_to_imgbb(local_path)
        if url:
            url_map[slug] = url
            print(f"OK -> {url[:60]}")
        else:
            print("FAILED")
        time.sleep(0.5)  # rate limit

    # Update products.json with remote URLs
    for p in products:
        if p["slug"] in url_map:
            p["img_url"] = url_map[p["slug"]]

    with open(products_path, "w") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)

    print(f"\nUploaded: {len(url_map)} images")
    print(f"Updated: {products_path}")

    # Save URL mapping
    with open(os.path.join(RADAR_DIR, "data", "image_urls.json"), "w") as f:
        json.dump(url_map, f, indent=2)

if __name__ == "__main__":
    main()
