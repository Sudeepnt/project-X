import { formatMoney } from "@/lib/format";

export const TESTS = "/api/v1/pricing-tests";
/** Plan prices are whole or part dollars; the money format wants cents. */
export const usd = (dollars: number): string => formatMoney(Math.round(dollars * 100), "USD");
