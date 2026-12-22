// Writes site/og.jpg, the picture a link to the site shows in chat and on social pages: the front page's own first
// screen with the name, the headline and the opened part. Run it after changing the hero or its headline:
//   node scripts/build_site_og.cjs        (needs Playwright with Chromium: npm install -g playwright)
const path = require("path");
const { chromium } = require("playwright");

const SITE = path.join(__dirname, "..", "site");

(async () => {
  const browser = await chromium.launch();
  // reduced motion is the hero's still frame, with the six layers already open
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, colorScheme: "light", reducedMotion: "reduce" });
  await page.route("http://site/**", (route) => {
    const name = new URL(route.request().url()).pathname;
    return route.fulfill({ path: path.join(SITE, name === "/" ? "index.html" : name) });
  });
  await page.goto("http://site/", { waitUntil: "load" });
  await page.addStyleTag({ content: `
    .nav nav, .navend, .xh-ctas, .xh-eyebrow { display: none !important; }
    .nav { height: 65px; border: 0 !important; background: none !important; }
    .nav .brand { position: absolute; left: 72px; top: 60px; font-size: 28px; gap: 14px; } .nav .brand .mark { width: 42px; height: 42px; }
    .xh-intro { top: 178px !important; } .xh-intro p { font-size: 20px; }` });
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(SITE, "og.jpg"), type: "jpeg", quality: 82 });
  await browser.close();
  console.log("wrote site/og.jpg");
})();
