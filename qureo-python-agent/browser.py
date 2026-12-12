import os
from pathlib import Path
from playwright.async_api import async_playwright

class BrowserSession:
    def __init__(self):
        self._pw = None
        self.context = None
        self._page = None
        self.profile = Path(os.getenv('BROWSER_PROFILE', '/data/chromium-profile'))

    async def start(self):
        self.profile.mkdir(parents=True, exist_ok=True)
        self._pw = await async_playwright().start()
        self.context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.profile), headless=True,
            args=['--no-sandbox','--disable-dev-shm-usage'], viewport={'width':1440,'height':900})
        self._page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        return self._page

    async def page(self):
        if self._page is None: await self.start()
        return self._page

    async def navigate(self, url: str):
        if not url.startswith('https://me-portal.qureo.education/'):
            raise ValueError('Only the official QUREO student portal is allowed.')
        p = await self.page()
        await p.goto(url, wait_until='domcontentloaded', timeout=60000)

    async def screenshot(self):
        p = await self.page()
        return await p.screenshot(type='png')

    async def close(self):
        if self.context: await self.context.close()
        if self._pw: await self._pw.stop()
