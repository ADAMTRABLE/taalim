# Cold-load timing on throttled "Fast 3G" (1.6 Mbps down / 750 Kbps up / 150 ms RTT, Chrome's preset)
from playwright.sync_api import sync_playwright
def run(name, url, ready):
    with sync_playwright() as p:
        b=p.chromium.launch(); ctx=b.new_context(viewport={"width":390,"height":800}); page=ctx.new_page()
        cdp=ctx.new_cdp_session(page); cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":150,"downloadThroughput":1.6*1024*1024/8,"uploadThroughput":750*1024/8})
        total=[0]
        cdp.on("Network.loadingFinished", lambda e: total.__setitem__(0,total[0]+e["encodedDataLength"]))
        import time; t=time.time(); page.goto(url, wait_until="commit"); page.wait_for_selector(ready); dt=time.time()-t
        page.wait_for_timeout(800)
        print(f"{name}: usable after {dt:.1f}s, {total[0]/1024:.0f} KB over the wire (cold)")
        b.close()
run("parent app (login screen)", "http://localhost:4173/", "#school")
run("admin app (login screen)", "http://localhost:4174/login", "#school")
