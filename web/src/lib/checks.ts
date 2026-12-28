/** The checks by our people that a plan includes each month. They pay before the help balance does. */
import { formatDay, formatNumber } from "./format";

export interface Included {
  /** Null: as many as they like. */
  a_month: number | null;
  used: number;
  left: number | null;
  /** The day the next ones come. */
  next_on: string;
}

/** The plan pays for the next one. */
export const planPays = (i: Included) => i.left === null || i.left > 0;
export const newOnesOn = (i: Included) => formatDay(i.next_on, { day: "numeric", month: "long", year: undefined });
/** "12 of 20 checks left this month" */
export const checksLeft = (i: Included) =>
  i.left === null
    ? "As many checks as you like"
    : `${formatNumber(i.left)} of ${formatNumber(i.a_month)} checks left this month`;
