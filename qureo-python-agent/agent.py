from dataclasses import dataclass
from typing import Any
from browser import BrowserSession

@dataclass
class CourseAgent:
    browser: BrowserSession

    async def inspect_page(self) -> dict[str, Any]:
        page = await self.browser.page()
        return await page.evaluate("""() => ({title: document.title, url: location.href,
          headings: [...document.querySelectorAll('h1,h2,h3')].map(x=>x.innerText.trim()).filter(Boolean).slice(0,80),
          links: [...document.querySelectorAll('a[href]')].map(a=>({text:a.innerText.trim(),href:a.href})).filter(x=>x.text && new URL(x.href).origin===location.origin).slice(0,200),
          tasks: [...document.querySelectorAll('input,textarea,[contenteditable=true],button')].map(x=>({tag:x.tagName,type:x.type||'',text:(x.innerText||x.getAttribute('aria-label')||'').trim().slice(0,160)})).slice(0,150)})""")

    async def open(self, url: str) -> None:
        await self.browser.navigate(url)
