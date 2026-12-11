"""Checks the size boxes once and exits. GitHub Actions runs it on a schedule.

Sold-out sizes on the page are grey with a diagonal slash; in-stock sizes are white.
This reads the size box itself (and nothing outside it) - no clicking.
"""

import os
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

URL = os.environ["PRODUCT_URL"]
NTFY_TOPIC = os.environ["NTFY_TOPIC"]

# TEST: 26.5 is in stock (should alert), 27.5 is sold out (should not).
# After the test push arrives, change this to ["27.5"].
SIZES = ["26.5", "27.5"]  # write sizes exactly as on the page, e.g. "27.0" not "27"

JS = r"""
(size) => {
  // every visible element whose full text is exactly the size
  const hits = Array.from(document.querySelectorAll('body *')).filter(e =>
      (e.textContent || '').trim() === size && e.offsetParent !== null);
  if (!hits.length) return null;
  // the size box = the outermost of those (its parent contains other text)
  const boxes = hits.filter(e => !hits.includes(e.parentElement));
  const box = boxes.find(e => e.getBoundingClientRect().width > 30) || boxes[0];
  const label = hits.find(e => !Array.from(e.children).some(c => hits.includes(c))) || box;

  const rgb = s => { const m = (s || '').match(/[\d.]+/g); return m ? m.slice(0, 4).map(Number) : null; };
  const isGreyBg = s => { const c = rgb(s); if (!c) return false;
      if (c.length === 4 && c[3] === 0) return false;
      const [r, g, b] = c; return r < 245 && r > 150 && Math.abs(r - g) < 15 && Math.abs(g - b) < 15; };
  const isLightText = s => { const c = rgb(s); if (!c) return false;
      const [r, g, b] = c; return r > 140 && g > 140 && b > 140; };

  const reasons = [];
  const els = [box, ...box.querySelectorAll('*')];   // only this box, nothing outside
  for (const n of els) {
    const cls = (typeof n.className === 'string' ? n.className : '') + ' ' + (n.getAttribute('data-state') || '');
    if (/disabled|sold|unavailable|out-?of-?stock|\boos\b|inactive/i.test(cls)) reasons.push('class "' + cls.trim() + '"');
    if (n.disabled === true || n.getAttribute('aria-disabled') === 'true') reasons.push('disabled');
  }
  const cs = getComputedStyle(box);
  if (isGreyBg(cs.backgroundColor)) reasons.push('grey background ' + cs.backgroundColor);
  if (/gradient/.test(cs.backgroundImage)) reasons.push('slash background');
  if (parseFloat(cs.opacity) < 0.7) reasons.push('faded ' + cs.opacity);
  if (box.querySelector('svg line, svg path')) reasons.push('slash svg');
  for (const p of ['::before', '::after']) {
    const ps = getComputedStyle(box, p);
    if (ps.content !== 'none' && /gradient/.test(ps.backgroundImage)) reasons.push('slash ' + p);
  }
  const ls = getComputedStyle(label);
  if (isLightText(ls.color)) reasons.push('light grey text ' + ls.color);
  if (ls.textDecorationLine.includes('line-through')) reasons.push('strikethrough');
  return reasons;
}
"""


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
        print(f"  (push failed: {e})")


def main() -> None:
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            viewport={"width": 1280, "height": 1800},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
        )
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)  # let the size grid render
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(1500)
        page.screenshot(path="screenshot.png", full_page=True)

        for size in SIZES:
            reasons = page.evaluate(JS, size)
            if reasons is None:
                print(f"  size {size}: not found on page")
                result[size] = None
            elif reasons:
                print(f"  size {size}: sold out {reasons}")
                result[size] = False
            else:
                print(f"  size {size}: IN STOCK (white box, no slash)")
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
