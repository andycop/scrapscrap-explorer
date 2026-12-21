// Where the browser checks get playwright-core and the headless browser from. Nothing here is a dependency of the
// editor: the browser tier is opt-in (README.md).
//   SCRAPEDIT_PLAYWRIGHT  a folder whose node_modules holds playwright-core (default: normal resolution from this
//                         folder, so `npm install playwright-core` in editor/tests/browser works)
//   SCRAPEDIT_CHROMIUM    the headless browser's executable (default: the one playwright-core installed itself)
import { createRequire } from "module";
import path from "path";
const dir = process.env.SCRAPEDIT_PLAYWRIGHT;
export const require = createRequire(dir ? path.join(path.resolve(dir), "package.json") : import.meta.url);
export const { chromium } = require("playwright-core");
export const CHROMIUM = process.env.SCRAPEDIT_CHROMIUM || undefined;
