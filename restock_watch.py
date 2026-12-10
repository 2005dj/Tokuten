"""
Onitsuka Tiger restock watcher.

Opens the product page in a real (headless) browser every few minutes,
checks whether your sizes are clickable, and pings your phone when one is.

Setup (once):
    pip install playwright requests
    playwright install chromium

Phone alerts (free, no account):
    1. Install the "ntfy" app (iOS/Android)
    2. Subscribe to a random topic name, e.g. tokuten-yourname-8392
    3. Put that name in NTFY_TOPIC below

Run:
    python restock_watch.py
"""

import re
import time
import random
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

# ---------------- settings ----------------
URL = "PASTE_THE_PRODUCT_PAGE_URL_HERE"
SIZES = ["28.5", "29.0"]           # sizes exactly as shown on the page
CHECK_EVERY_MIN = 10               # don't go much lower or you may get blocked
NTFY_TOPIC = "tokuten-change-this-name"
# ------------------------------------------

SOLD_OUT_HINTS = re.compile(r"disabled|sold|unavailable|out-of-stock|oos|inactive", re.I)


def notify(msg: str) -> None:
    print(f"[ALERT] {msg}")
    try:
        requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=msg.encode(),
            headers={"Title": "Tokuten restock", "Priority": "urgent", "Click": URL},
            timeout=10,
        )
    except Exception as e:
        print(f"  (push failed: {e})")


def size_in_stock(page, size: str):
    """True = buyable, False = sold out, None = size button not found."""
    loc = page.get_by_text(size, exact=True)
    if loc.count() == 0:
        return None
    for i in range(loc.count()):
        el = loc.nth(i)
        # walk up to the clickable element (button / label / li)
        handle = el.element_handle()
        info = page.evaluate(
            """(el) => {
                let n = el;
                for (let k = 0; k < 4 && n; k++, n = n.parentElement) {
                    const tag = n.tagName.toLowerCase();
                    if (['button','label','li','a','input'].includes(tag) || n.getAttribute('role') === 'radio') break;
                }
                n = n || el;
                const cs = getComputedStyle(n);
                const input = n.querySelector && n.querySelector('input');
                return {
                    cls: (n.className || '') + ' ' + (el.className || ''),
                    disabled: n.disabled === true || n.getAttribute('aria-disabled') === 'true'
                              || (input && input.disabled === true),
                    strike: getComputedStyle(el).textDecorationLine.includes('line-through')
                            || cs.textDecorationLine.includes('line-through'),
                    bg: cs.backgroundImage,
                };
            }""",
            handle,
        )
        sold_out = (
            info["disabled"]
            or info["strike"]
            or bool(SOLD_OUT_HINTS.search(str(info["cls"])))
            or "linear-gradient" in str(info["bg"])   # diagonal "slash" style
        )
        return not sold_out
    return None


def check_once(browser) -> dict:
    page = browser.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(5000)  # let sizes render
        return {s: size_in_stock(page, s) for s in SIZES}
    finally:
        page.close()


def main() -> None:
    if "PASTE" in URL:
        raise SystemExit("Set URL at the top of the script first.")
    already_alerted = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        notify("Watcher started - you'll get a ping when a size drops.")
        while True:
            now = dt.datetime.now().strftime("%H:%M")
            try:
                result = check_once(browser)
                print(now, result)
                for size, ok in result.items():
                    if ok and size not in already_alerted:
                        notify(f"Size {size} is IN STOCK - go go go")
                        already_alerted.add(size)
                    elif ok is False:
                        already_alerted.discard(size)  # re-arm after it sells out again
                if all(v is None for v in result.values()):
                    print("  couldn't find size buttons - page layout may have changed or you got blocked")
            except Exception as e:
                print(now, "check failed:", e)
            time.sleep(CHECK_EVERY_MIN * 60 + random.randint(0, 60))


if __name__ == "__main__":
    main()
