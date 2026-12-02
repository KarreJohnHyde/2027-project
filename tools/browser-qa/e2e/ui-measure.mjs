// Shared helpers for the UI layout audit and regression specs (not a spec file itself).
import { expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
export const ROUTES = ["/", "/universal", "/cases", "/examples", "/documents", "/documents/verify", "/processing", "/upload", "/imaging",
  "/biomarkers", "/history", "/anatomy-studio", "/prognosis-studio", "/multimodal", "/risk", "/arena", "/research/lab",
  "/research/analytics", "/research/organ-coverage", "/models", "/datasets", "/validation", "/reports", "/attribution", "/settings", "/portal"];
export const VIEWPORTS = { desktop: { width: 1440, height: 900 }, laptop: { width: 1280, height: 800 }, phone: { width: 390, height: 844 } };

export async function enter(page, prefix = "SYNTHETIC-UI") {
  const response = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(response.ok()).toBeTruthy();
  const token = (await response.json()).access_token;
  const created = await page.request.post("/api/v1/cases", { headers: { Authorization: `Bearer ${token}` }, data: { pseudonymous_id: `${prefix}-${randomUUID().slice(0, 8)}` } });
  expect(created.ok()).toBeTruthy();
  const record = await created.json();
  await page.addInitScript(({ token, id }) => { localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(id)); }, { token, id: record.id });
  return { token, caseId: record.id };
}

/** Geometry of the shell and the page, in CSS pixels. */
export async function measure(page) {
  return page.evaluate(() => {
    const box = (element) => { if (!element) return null; const r = element.getBoundingClientRect(); return { x: Math.round(r.x * 10) / 10, y: Math.round(r.y * 10) / 10, w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10 }; };
    const visible = (element) => element.getClientRects().length > 0 && getComputedStyle(element).visibility !== "hidden";
    const header = document.querySelector("header.sticky");
    const shell = document.getElementById("primary-navigation-shell");
    const brand = shell?.querySelector(":scope > div > div:first-child") ?? null;
    const nav = shell?.querySelector('nav[aria-label="Primary"]') ?? null;
    const navFooter = nav?.nextElementSibling ?? null;
    const controls = header ? [...header.querySelectorAll("button, select")].filter(visible).map((element) => ({ kind: element.tagName.toLowerCase(), label: (element.getAttribute("aria-label") || element.textContent || "").trim().slice(0, 40), h: box(element).h, w: box(element).w })) : [];
    const pill = header ? [...header.querySelectorAll("span")].find((span) => visible(span) && /^API\s/.test(span.textContent.trim())) : null;
    const select = header?.querySelector("select");
    const h1s = [...document.querySelectorAll("h1")].filter(visible);
    const main = document.querySelector("main");
    const prose = main ? [...main.querySelectorAll("p, li")].filter((element) => visible(element) && element.textContent.trim().length > 160 && !element.closest("table")).map((element) => { const range = document.createRange(); range.selectNodeContents(element); return Math.round(range.getBoundingClientRect().width); }) : []; // rendered text extent, not the box
    const textElements = main ? [...main.querySelectorAll("*")].filter((element) => visible(element) && [...element.childNodes].some((node) => node.nodeType === 3 && node.textContent.trim())) : [];
    const sizes = {};
    for (const element of textElements) { const size = parseFloat(getComputedStyle(element).fontSize); sizes[size] = (sizes[size] ?? 0) + 1; }
    const tiny = textElements.filter((element) => parseFloat(getComputedStyle(element).fontSize) < 11 && !element.closest("sub, sup, svg")).map((element) => `${getComputedStyle(element).fontSize} ${element.textContent.trim().slice(0, 30)}`);
    const badges = main ? [...main.querySelectorAll("span.inline-flex.rounded-md.border")].filter(visible).map((element) => ({ h: box(element).h, icons: element.querySelectorAll("svg").length, text: element.textContent.trim().slice(0, 30) })) : [];
    const truncated = main ? [...main.querySelectorAll(".truncate")].filter((element) => visible(element) && element.scrollWidth > element.clientWidth + 1).map((element) => ({ text: element.textContent.trim().slice(0, 60), title: Boolean(element.title || element.closest("[title]")) })) : [];
    const firstH1 = h1s[0] ?? null;
    const headerRow = firstH1?.parentElement?.parentElement ?? null;
    const actions = headerRow && headerRow.children.length > 1 ? headerRow.lastElementChild : null;
    const lastLink = nav ? [...nav.querySelectorAll("a")].at(-1) : null;
    const metrics = main ? [...main.querySelectorAll("p.text-2xl")].filter(visible).map((element) => getComputedStyle(element).fontVariantNumeric) : [];
    const asides = main ? [...main.querySelectorAll("aside")].filter(visible).map((element) => ({ ...box(element), position: getComputedStyle(element).position, overflowY: getComputedStyle(element).overflowY })) : [];
    return {
      viewport: { w: window.innerWidth, h: window.innerHeight },
      overflow_x: document.documentElement.scrollWidth - window.innerWidth,
      document_height: document.documentElement.scrollHeight,
      header: box(header), brand: box(brand), controls, pill: box(pill),
      select: select ? { ...box(select), text: select.selectedOptions[0]?.textContent ?? "", clipped: select.scrollWidth > select.clientWidth } : null,
      nav: nav ? { ...box(nav), scroll_h: nav.scrollHeight, client_h: nav.clientHeight, overflow_y: getComputedStyle(nav).overflowY, min_h: getComputedStyle(nav).minHeight } : null,
      nav_footer: box(navFooter), last_link: lastLink ? { text: lastLink.textContent.trim(), ...box(lastLink) } : null,
      h1: { count: h1s.length, texts: h1s.map((element) => element.textContent.trim().slice(0, 60)), first: box(firstH1), font_px: firstH1 ? parseFloat(getComputedStyle(firstH1).fontSize) : null },
      page_actions: actions ? { ...box(actions) } : null,
      prose_over_900: prose.filter((width) => width > 900).length, prose_max: Math.max(0, ...prose),
      font_sizes: sizes, tiny: tiny.slice(0, 20), tiny_count: tiny.length,
      badges, truncated: truncated.slice(0, 20), truncated_count: truncated.length, metrics, asides,
    };
  });
}
