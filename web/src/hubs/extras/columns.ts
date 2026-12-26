/** Which columns each kind of table needs, in the words people use, and guessing which of theirs is which. */
export interface Want {
  key: string;
  label: string;
  required?: boolean;
  /** Names other programs give it, in small letters without spaces or signs. */
  names: string[];
}
const amount = ["total", "amount", "gross", "value", "grandtotal", "totalamount", "invoiceamount", "billamount", "sum"];
const paid = ["paidon", "paiddate", "datepaid", "paid", "paymentdate", "lastpaymentdate"];
const due = ["due", "duedate", "dueon", "payby"];
const currency = ["currency", "ccy", "currencycode"];
const email = ["email", "emailaddress", "customeremail", "mail", "emailid", "contactemail"];

export const WANTS: Record<string, Want[]> = {
  contacts: [
    { key: "email", label: "Email", names: email },
    {
      key: "name",
      label: "Name",
      names: ["name", "customer", "customername", "contact", "fullname", "contactname", "displayname", "firstname"],
    },
    { key: "company", label: "Company", names: ["company", "companyname", "organisation", "organization", "business"] },
    { key: "phone", label: "Phone", names: ["phone", "mobile", "telephone", "phonenumber", "mobilenumber", "cell"] },
    { key: "type", label: "Customer or not yet", names: ["type", "stage", "status", "contacttype"] },
    { key: "tags", label: "Tags", names: ["tags", "labels", "group", "groups"] },
  ],
  invoices: [
    { key: "date", label: "Date", required: true, names: ["date", "issuedate", "invoicedate", "createddate"] },
    { key: "total", label: "Total", required: true, names: amount },
    { key: "paid_on", label: "Day it was paid", names: paid },
    { key: "email", label: "Customer's email", names: email },
    {
      key: "name",
      label: "Customer's name",
      names: ["name", "customer", "customername", "client", "clientname", "billto", "contact", "contactname"],
    },
    {
      key: "number",
      label: "Invoice number",
      names: ["number", "invoicenumber", "invoiceno", "invoice", "no", "invoiceid"],
    },
    { key: "due", label: "Pay by", names: due },
    { key: "currency", label: "Currency", names: currency },
    {
      key: "description",
      label: "What it was for",
      names: ["description", "memo", "details", "item", "itemname", "notes"],
    },
  ],
  bills: [
    {
      key: "supplier",
      label: "Who you paid",
      required: true,
      names: ["supplier", "vendor", "payee", "name", "suppliername", "vendorname", "paidto"],
    },
    {
      key: "date",
      label: "Date",
      required: true,
      names: ["date", "billdate", "invoicedate", "expensedate", "issuedate"],
    },
    { key: "total", label: "Total", required: true, names: amount },
    { key: "paid_on", label: "Day you paid it", names: paid },
    { key: "due", label: "Pay by", names: due },
    { key: "category", label: "What kind of cost", names: ["category", "type", "account", "expenseaccount"] },
    { key: "currency", label: "Currency", names: currency },
  ],
};

/** What to call one of our columns on screen, for a table of this kind. */
export const columnLabel = (kind: string, key: string): string =>
  WANTS[kind]?.find((w) => w.key === key)?.label ?? key.replace(/_/g, " ");

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/** Our column to the place of theirs. Earlier names in the list are better guesses; none of theirs is used twice. */
export function guess(kind: string, header: string[]): Record<string, number> {
  const theirs = header.map(norm);
  const taken = new Set<number>();
  const out: Record<string, number> = {};
  for (const w of WANTS[kind] ?? [])
    for (const n of w.names) {
      const i = theirs.findIndex((h, at) => h === n && !taken.has(at));
      if (i >= 0) {
        out[w.key] = i;
        taken.add(i);
        break;
      }
    }
  return out;
}

/** The table again with only the columns that are used, under the names the server knows. The rest stays behind. */
export function keep(rows: string[][], at: Record<string, number>): string[][] {
  const cols = Object.entries(at).filter(([, i]) => i >= 0);
  return [cols.map(([k]) => k), ...rows.slice(1).map((r) => cols.map(([, i]) => r[i] ?? ""))];
}
