"""Cloud version: checks once and exits. GitHub Actions runs it every ~15 min."""

import os
import re
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

# ---------------- settings ----------------
URL = os.environ["PRODUCT_URL"]
SIZES = ["28.5", "29.0"]           # sizes exactly as shown on the page
NTFY_TOPIC = os.environ["NTFY_TOPIC"]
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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        result = check_once(browser)
        browser.close()
    print(dt.datetime.now().isoformat(timespec="minutes"), result)
    for size, ok in result.items():
        if ok:
            notify(f"Size {size} is IN STOCK - go go go")
    if all(v is None for v in result.values()):
        print("couldn't find size buttons - layout changed or blocked")


if __name__ == "__main__":
    main()
