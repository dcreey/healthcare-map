"""Render a page in a headless browser, for hospital price pages that build their file links with JavaScript.

Used by `discover.find_files` only after a plain fetch found nothing. It does not try to get past bot protection: it runs
the browser as it comes (no disguise), and if the answer is a challenge or "access denied" page it reports the page as
blocked and stops, so the hospital goes on the manual-file list (`python -m pipeline manual`). Runs anywhere Chromium does,
including a cloud VM with no desktop: `python -m playwright install --with-deps chromium`.
"""

import asyncio
import os
import re
import weakref

ENABLED = os.environ.get("PIPELINE_RENDER", "1") != "0"
BLOCK_MARKERS = ("just a moment", "access denied", "attention required", "verify you are human", "captcha",
                 "request unsuccessful", "pardon our interruption", "checking your browser", "enable javascript and cookies")
_JSON_URL = re.compile(r"""https?://[^\s"'<>\\)]+""")
_JSON_ESC_URL = re.compile(r"""https?:\\/\\/[^\s"'<>)]+""")
_sems: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = weakref.WeakKeyDictionary()


def available() -> bool:
    if not ENABLED:
        return False
    try:
        from pathlib import Path
        from playwright.sync_api import sync_playwright  # noqa: F401
        import playwright.async_api  # noqa: F401
        # Verify at least one Chromium binary is installed in Playwright's cache.
        cache = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / "Library/Caches/ms-playwright"))
        if not cache.exists():
            cache = Path.home() / ".cache/ms-playwright"
        return any(cache.glob("chromium*"))
    except Exception:
        return False


async def render(url: str, settle: float = 3.0, timeout: float = 30.0) -> tuple[str, str, list[str], bool]:
    """(html after scripts ran, final url, every URL the page requested, blocked). Never raises: a failure is `blocked`."""
    from playwright.async_api import async_playwright
    loop = asyncio.get_running_loop()
    sem = _sems.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(2)
        _sems[loop] = sem
    async with sem:
        requested: list[str] = []
        response_tasks: list[asyncio.Task] = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    page = await browser.new_page()
                    page.on("request", lambda r: requested.append(r.url))

                    async def _sniff_json(resp):
                        try:
                            if "json" in (resp.headers.get("content-type") or "").lower():
                                txt = await resp.text()
                                for m in _JSON_URL.findall(txt):
                                    requested.append(m)
                                for m in _JSON_ESC_URL.findall(txt):
                                    requested.append(m.replace("\\/", "/"))
                        except Exception:
                            pass

                    page.on("response", lambda resp: response_tasks.append(asyncio.create_task(_sniff_json(resp))))
                    resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=settle * 1000 + 5000)
                    except Exception:
                        pass
                    await asyncio.sleep(settle)
                    if response_tasks:
                        await asyncio.gather(*response_tasks, return_exceptions=True)
                    html = await page.content()
                    status = resp.status if resp else 0
                    blocked = status in (401, 403, 429, 503) or any(m in html[:6000].lower() for m in BLOCK_MARKERS)
                    return html, page.url, list(dict.fromkeys(requested)), blocked
                finally:
                    await browser.close()
        except Exception:
            return "", url, requested, True
