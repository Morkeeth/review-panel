"""Draw the invented sample pictures again. Needs Playwright. Run from anywhere."""
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / 'examples/media'

if __name__ == '__main__':
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 700, 'height': 1720}, device_scale_factor=2)
        page.goto((HERE / 'samples.html').as_uri())
        page.evaluate('document.fonts.ready')
        page.wait_for_timeout(300)
        for name in ('sun', 'leaf', 'first-try', 'second-try'):
            page.locator('#' + name).screenshot(path=str(OUT / f'{name}.png'))
        browser.close()
