"""Checks the size boxes once and exits. GitHub Actions runs it on a schedule.

Sold-out sizes carry the class "button-soldout-custom" (desktop and mobile layouts) - no clicking.
"""

import os
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

URL = os.environ["PRODUCT_URL"]
NTFY_TOPIC = os.environ["NTFY_TOPIC"].strip().split("/")[-1]  # tolerate spaces/newlines or a full ntfy.sh URL

# To test detection, temporarily use ["26.5", "27.5"] (26.5 is in stock, 27.5 sold out).
SIZES = ["27.5"]  # write sizes exactly as on the page, e.g. "27.0" not "27"

JS = r"""
(size) => {
  // Desktop layout: <input class="swatch-option ... custom-disabled button-soldout-custom"
  //                  data-option-label="27.5" data-sku="1183C430_020_27.5"> + <label>27.5</label>
  // Mobile layout:  <li class="size-option ... cross-outofstock-size button-soldout-custom" data-sku="..._27.5">
  const soldRe = /soldout|outofstock|custom-disabled/i;
  const el =
      document.querySelector('input.swatch-option[data-option-label="' + size + '"]') ||
      Array.from(document.querySelectorAll('input.swatch-option, li.size-option'))
          .find(e => (e.getAttribute('data-sku') || '').endsWith('_' + size));
  if (!el) return null;
  const cls = el.className;
  // "size-option-pending" = the site hasn't loaded stock yet -> unknown, never "in stock"
  if (/pending/i.test(cls) || !el.getAttribute('data-sku')) return {pending: true, reasons: [], info: 'pending class "' + cls + '"'};
  const reasons = soldRe.test(cls) || el.disabled ? ['class "' + cls + '"'] : [];
  return {reasons, info: el.tagName.toLowerCase() + ' ' + (el.getAttribute('data-sku') || '') + ' class "' + cls + '"'};
}
"""


def notify(msg: str) -> None:
    print(f"[ALERT] {msg}")
    try:
        r = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=msg.encode(),
            headers={"Title": "Tokuten restock", "Priority": "high", "Tags": "athletic_shoe", "Click": URL},
            timeout=10,
        )
        print(f"  push sent, ntfy replied {r.status_code}")
    except Exception as e:
        print(f"  (push failed: {e})")


def main() -> None:
    if os.environ.get("TEST_PUSH") == "1":
        notify("Test push from GitHub Actions")
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            viewport={"width": 1280, "height": 1800},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
        )
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        print("  landed on:", page.url)
        if page.url.split("?")[0].rstrip("/") != URL.split("?")[0].rstrip("/"):
            print("  WARNING: site redirected away from PRODUCT_URL - checking a different store/page")
        try:
            page.wait_for_selector("input.swatch-option, li.size-option", state="attached", timeout=30000)
            # wait until the site has filled in stock for every size (no "pending" tiles left)
            page.wait_for_function(
                """() => { const t = document.querySelectorAll('input.swatch-option, li.size-option');
                           return t.length > 0 && Array.from(t).every(e =>
                               !/pending/i.test(e.className) && e.getAttribute('data-sku')); }""",
                timeout=45000)
        except Exception:
            print("  stock status never finished loading")
        page.wait_for_timeout(2000)
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(1500)
        page.screenshot(path="screenshot.png", full_page=True)

        for size in SIZES:
            res = page.evaluate(JS, size)
            reasons = None if res is None else res["reasons"]
            if res is not None:
                print(f"  size {size}: checked {res['info']}")
            if res is not None and res.get("pending"):
                print(f"  size {size}: stock not loaded yet - skipping, no alert")
                result[size] = None
                continue
            if reasons is None:
                print(f"  size {size}: not found on page")
                result[size] = None
            elif reasons:
                print(f"  size {size}: sold out {reasons}")
                result[size] = False
            else:
                print(f"  size {size}: IN STOCK")
                result[size] = True

        if all(v is None for v in result.values()):
            print("  page title:", page.title())
            print("  page text:", page.inner_text("body")[:400].replace("\n", " | "))
        browser.close()

    print(dt.datetime.now().isoformat(timespec="minutes"), result)
    for size, ok in result.items():
        if ok:
            notify(f"Size {size} is IN STOCK - go go go")


if __name__ == "__main__":
    main()
