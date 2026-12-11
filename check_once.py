"""Checks the size boxes once and exits. GitHub Actions runs it on a schedule.

Sold-out sizes on the page are grey with a diagonal slash; in-stock sizes are white.
This reads the colour/slash of the size box directly - no clicking.
"""

import os
import datetime as dt

import requests
from playwright.sync_api import sync_playwright

URL = os.environ["PRODUCT_URL"]
NTFY_TOPIC = os.environ["NTFY_TOPIC"]
SIZES = ["27.5"]  # write sizes exactly as on the page, e.g. "27.0" not "27"

JS = r"""
(size) => {
  // find the smallest element whose text is exactly the size
  const all = Array.from(document.querySelectorAll('body *'));
  const hits = all.filter(e => (e.textContent || '').trim() === size &&
      !Array.from(e.children).some(c => (c.textContent || '').trim() === size));
  if (!hits.length) return null;
  const el = hits.find(e => e.offsetParent !== null) || hits[0];

  const rgb = s => { const m = (s || '').match(/[\d.]+/g); return m ? m.slice(0, 4).map(Number) : null; };
  const isGreyBg = s => { const c = rgb(s); if (!c) return false;
      if (c.length === 4 && c[3] === 0) return false;
      const [r, g, b] = c; return r < 245 && r > 150 && Math.abs(r - g) < 15 && Math.abs(g - b) < 15; };
  const isLightText = s => { const c = rgb(s); if (!c) return false;
      const [r, g, b] = c; return r > 140 && g > 140 && b > 140; };

  const reasons = [];
  // text colour of the label itself (available = dark text, sold out = light grey)
  if (isLightText(getComputedStyle(el).color)) reasons.push('light grey text ' + getComputedStyle(el).color);

  let n = el;
  for (let k = 0; k < 4 && n && n !== document.body; k++, n = n.parentElement) {
    const cs = getComputedStyle(n);
    const cls = (typeof n.className === 'string' ? n.className : '') + ' ' + (n.getAttribute('data-state') || '');
    if (/disabled|sold|unavailable|out-?of-?stock|\boos\b|inactive|notify/i.test(cls)) reasons.push('class "' + cls.trim() + '"');
    if (n.disabled === true || n.getAttribute('aria-disabled') === 'true') reasons.push('disabled');
    if (isGreyBg(cs.backgroundColor)) reasons.push('grey background ' + cs.backgroundColor);
    if (/gradient|url\(/.test(cs.backgroundImage)) reasons.push('slash background');
    for (const p of ['::before', '::after']) {
      const ps = getComputedStyle(n, p);
      if (ps.content !== 'none' && (/gradient/.test(ps.backgroundImage) || (ps.transform && ps.transform !== 'none')))
        reasons.push('slash ' + p);
    }
    if (n.querySelector && n.querySelector('svg line, svg path')) reasons.push('slash svg');
    if (parseFloat(cs.opacity) < 0.7) reasons.push('faded opacity ' + cs.opacity);
    if (cs.textDecorationLine.includes('line-through')) reasons.push('strikethrough');
  }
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
