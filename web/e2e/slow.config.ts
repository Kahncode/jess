import base from "./playwright.config";
export default { ...base, timeout: 240_000, expect: { timeout: 45_000 }, reporter: [["list"]] };
