#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从控制台首页导航进 IoTDA 实例列表。用 JS 点击绕过浮层遮挡。"""
import asyncio, sys
sys.path.insert(0, r"C:\Users\Lenovo\.workbuddy\skills\local-browser-automation")
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        await page.keyboard.press("Escape")
        await page.wait_for_timeout(500)

        # 用 JS 找到文本为 IoT物联网 的 span 并 click（触发 Angular 事件）
        r1 = await page.evaluate("""() => {
            const els = [...document.querySelectorAll('span,div,a')];
            const t = els.find(e => e.textContent.trim()==='IoT物联网' && e.children.length===0);
            if (!t) return 'NOT_FOUND';
            t.click();
            return 'CLICKED_IOT';
        }""")
        print("STEP1", r1, flush=True)
        await page.wait_for_timeout(1200)

        # 点击 设备接入 IoTDA
        r2 = await page.evaluate("""() => {
            const els = [...document.querySelectorAll('span,div,a')];
            const t = els.find(e => e.textContent.trim()==='设备接入 IoTDA');
            if (!t) return 'NOT_FOUND';
            t.click();
            return 'CLICKED_IOTDA';
        }""")
        print("STEP2", r2, flush=True)
        await page.wait_for_timeout(4000)

        print("URL:", page.url, flush=True)
        txt = await page.evaluate("document.body.innerText")
        print("BODY:", txt[:2500], flush=True)
        await page.screenshot(path=r"C:\Users\Lenovo\WorkBuddy\2026-11-30-14-48-33\iotda_nav.png")
        print("SCREENSHOT_OK", flush=True)
        await browser.close()

asyncio.run(main())
