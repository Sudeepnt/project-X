/** Countries and currencies by name, from the browser's own lists, so nobody types a code and none is missing. */

export interface Named {
  code: string;
  name: string;
}

// Not places a business is in: groups, test values and spots that share another country's law.
const NOT_COUNTRIES = new Set("EU EZ UN QO XA XB ZZ AC CP CQ DG EA IC TA".split(" "));

export function countries(locale?: string): Named[] {
  const names = new Intl.DisplayNames(locale, { type: "region", fallback: "none" });
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  const out: Named[] = [];
  for (const a of letters)
    for (const b of letters) {
      const code = a + b;
      const name = NOT_COUNTRIES.has(code) ? undefined : names.of(code);
      // An old code ("UK", "DD") turns into today's one: only the current one is listed.
      if (name && new Intl.Locale(`und-${code}`).region === code) out.push({ code, name });
    }
  return out.sort((x, y) => x.name.localeCompare(y.name, locale));
}

const COMMON = ["USD", "EUR", "GBP", "INR", "AED", "AUD", "CAD", "SGD", "JPY"];

/** The usual ones first, then every other currency by name. */
export function currencies(locale?: string): { common: Named[]; others: Named[] } {
  const names = new Intl.DisplayNames(locale, { type: "currency" });
  const named = (code: string) => ({ code, name: names.of(code) ?? code });
  const all = Intl.supportedValuesOf("currency");
  return {
    common: COMMON.map(named),
    others: all
      .filter((c) => !COMMON.includes(c))
      .map(named)
      .filter((c) => c.name !== c.code)
      .sort((x, y) => x.name.localeCompare(y.name, locale)),
  };
}
