"""Cloud version: checks once and exits. GitHub Actions runs it on a schedule.

How it decides: clicks the size, then reads the main buy button.
"ADD TO CART" (clickable) = in stock. "SOLD OUT" / disabled = sold out.
"""

import os
import re
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

URL = os.environ["PRODUCT_URL"]
NTFY_TOPIC = os.environ["NTFY_TOPIC"].strip()
SIZES = ["27.0"]  # size exactly as shown on the page

CTA_TEXT = re.compile(r"add to (cart|bag)|sold out|out of stock|notify", re.I)


def notify(msg: str) -> None:
    print(f"[ALERT] {msg}")
    try:
        r = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=msg.encode(),
            headers={"Title": "Tokuten restock", "Priority": "urgent", "Click": URL},
            timeout=10,
        )
        print(f"  push sent, ntfy replied {r.status_code}")
    except Exception as e:
        print(f"  push failed: {e}")


def dismiss_popups(page) -> None:
    for label in ["Accept All", "Accept all", "Accept", "I Accept", "Agree", "OK", "Close"]:
        try:
            btn = page.get_by_role("button", name=label, exact=True)
            if btn.count() and btn.first.is_visible():
                btn.first.click(timeout=2000)
                page.wait_for_timeout(500)
        except Exception:
            pass


def read_buy_button(page):
    """Returns (in_stock: bool|None, button_text)."""
    buttons = page.locator("button").filter(has_text=CTA_TEXT)
    for i in range(buttons.count()):
        b = buttons.nth(i)
        if not b.is_visible():
            continue
        text = b.inner_text().strip()
        low = text.lower()
        if "sold out" in low or "out of stock" in low or "notify" in low:
            return False, text
        if b.is_disabled() or b.get_attribute("aria-disabled") == "true":
            return False, text
        return True, text
    return None, ""


def size_in_stock(page, size: str):
    """True = can add to cart, False = sold out, None = couldn't tell."""
    loc = page.get_by_text(size, exact=True)
    if loc.count() == 0:
        print(f"  size {size}: button not found on page")
        return None
    try:
        loc.first.scroll_into_view_if_needed(timeout=5000)
        loc.first.click(force=True, timeout=5000)
    except Exception as e:
        print(f"  size {size}: couldn't click it ({e})")
        return None
    page.wait_for_timeout(2500)
    ok, text = read_buy_button(page)
    print(f"  size {size}: buy button says '{text}' -> {ok}")
    return ok


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(5000)
        dismiss_popups(page)
        result = {s: size_in_stock(page, s) for s in SIZES}
        page.screenshot(path="screenshot.png", full_page=False)
        browser.close()

    print(dt.datetime.now().isoformat(timespec="minutes"), result)
    for size, ok in result.items():
        if ok:
            notify(f"Size {size} is IN STOCK - go go go")
    if all(v is None for v in result.values()):
        print("couldn't tell - check screenshot.png in the run's Artifacts")


if __name__ == "__main__":
    main()
