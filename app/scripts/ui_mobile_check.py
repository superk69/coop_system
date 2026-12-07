"""Phone-size UI check for the student pages (and a desktop pass over the teacher overview).

Usage (server must be running and the users must exist):

    python scripts/ui_mobile_check.py --base http://127.0.0.1:8000 \
        --student stu1 --teacher teacher --password '...' [--cdn-dir DIR] [--out /tmp/ui_check]

--cdn-dir: folder holding the unpacked npm packages daisyui, @tailwindcss/browser and htmx.org
(``npm pack`` + extract) for machines that cannot reach the CDNs; other external requests are blocked.

Fails (exit 1) when, on a student page at 360px or 390px wide:
  * the page scrolls horizontally,
  * a visible .btn inside <main>-content or the bottom nav is shorter than 44px,
  * the bottom navigation is not visible,
and on any page when a JavaScript error is thrown.
"""
import argparse
import glob
import os
import sys

from playwright.sync_api import sync_playwright

STUDENT_PAGES = ["/student/dashboard/", "/student/training/", "/student/job/", "/student/report/",
                 "/supervision/student/", "/student/news/"]
TEACHER_PAGES = ["/teacher/dashboard/", "/teacher/verify-training/", "/teacher/verify-job/",
                 "/teacher/verify-report/", "/teacher/verify-final-report/", "/teacher/verify-evaluation/", "/teacher/news/",
                 "/teacher/company-summary/", "/teacher/company-account/"]
TABBED_TEACHER_PAGES = {"/teacher/dashboard/", "/teacher/verify-training/", "/teacher/verify-job/",
                        "/teacher/verify-report/", "/teacher/verify-final-report/", "/teacher/verify-evaluation/"}
PHONES = [(360, 740), (390, 844)]
MIN_TAP = 44

# CSS selectors for the buttons that must be finger-sized. The drawer sidebar (hidden on phones) is excluded.
SMALL_BUTTONS_JS = """(min) => [...document.querySelectorAll('.drawer-content .btn, #student-bottom-nav a')]
  .filter(e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                 return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && r.height < min; })
  .map(e => (e.innerText || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 40) + ' (' +
            Math.round(e.getBoundingClientRect().height) + 'px)')"""


def wait_for_tailwind(page, timeout=8000):
    """The Tailwind browser build styles the page after load; measure only once it has (nav becomes fixed)."""
    try:
        page.wait_for_function(
            "() => { const n = document.querySelector('#student-bottom-nav');"
            " return !n || getComputedStyle(n).position === 'fixed'; }", timeout=timeout)
    except Exception:
        pass  # reported below as "bottom navigation not visible" / layout problems
    page.wait_for_timeout(300)


def cdn_routes(cdn_dir):
    def find(pattern):
        hits = glob.glob(os.path.join(cdn_dir, "**", pattern), recursive=True)
        return hits[0] if hits else None
    return {
        "daisyui@5/themes.css": (find("*daisyui*/package/themes.css"), "text/css"),
        "daisyui@5": (find("*daisyui*/package/daisyui.css"), "text/css"),
        "tailwindcss/browser@4": (find("*browser*/package/dist/index.global.js"), "application/javascript"),
        "htmx.org": (find("*htmx*/package/dist/htmx.min.js"), "application/javascript"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--student", required=True)
    ap.add_argument("--teacher", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--cdn-dir")
    ap.add_argument("--out", default="/tmp/ui_check")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    routes = cdn_routes(args.cdn_dir) if args.cdn_dir else None
    problems = []

    def prepare(page):
        if routes:
            def handle(route):
                for key, (path, ctype) in routes.items():
                    if key in route.request.url and path:
                        return route.fulfill(path=path, content_type=ctype)
                return route.abort()
            page.route(lambda url: not url.startswith(args.base), handle)

    def login(page, user):
        page.goto(args.base + "/auth/login/")
        page.fill("input[name=username]", user)
        page.fill("input[name=password]", args.password)
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height in PHONES:
            ctx = browser.new_context(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True)
            page = ctx.new_page()
            prepare(page)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            login(page, args.student)
            for url in STUDENT_PAGES:
                errors.clear()
                page.goto(args.base + url)
                page.wait_for_load_state("networkidle")
                wait_for_tailwind(page)
                tag = f"{width}px {url} (landed on {page.url.replace(args.base, '')})"
                scroll = page.evaluate("document.documentElement.scrollWidth")
                if scroll > width:
                    problems.append(f"{tag}: horizontal scroll ({scroll}px > {width}px)")
                small = page.evaluate(SMALL_BUTTONS_JS, MIN_TAP)
                if small:
                    problems.append(f"{tag}: tap targets < {MIN_TAP}px: {small}")
                if not page.locator("#student-bottom-nav").is_visible():
                    problems.append(f"{tag}: bottom navigation not visible")
                if errors:
                    problems.append(f"{tag}: JS errors {errors}")
                page.screenshot(path=os.path.join(args.out, f"student_{width}{url.strip('/').replace('/', '_')}.png"),
                                full_page=True)
            ctx.close()

        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        prepare(page)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        login(page, args.teacher)
        for url in TEACHER_PAGES:
            errors.clear()
            page.goto(args.base + url)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(700)
            if not page.locator("#list-state").count():
                problems.append(f"teacher {url}: list state (#list-state) missing")
            if url in TABBED_TEACHER_PAGES:
                if page.locator('[role=tab][aria-selected="true"]').count() != 1:
                    problems.append(f"teacher {url}: expected exactly one active tab")
                if url == "/teacher/verify-training/" and page.locator("[role=tab]").count() > 1:
                    second = page.locator("[role=tab]").nth(1)
                    label = second.inner_text().split()[0]
                    second.click()
                    page.wait_for_timeout(900)
                    active = page.locator('[role=tab][aria-selected="true"]').inner_text()
                    if label not in active:
                        problems.append(f"teacher {url}: clicking tab '{label}' did not switch (active: {active!r})")
            if errors:
                problems.append(f"teacher {url}: JS errors {errors}")
            page.screenshot(path=os.path.join(args.out, f"teacher{url.strip('/').replace('/', '_')}.png"),
                            full_page=True)
        browser.close()

    for line in problems:
        print("FAIL:", line)
    print(f"{'OK' if not problems else 'FAILED'} — screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
