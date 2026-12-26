import { Laptop } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "office",
  title: "Office",
  blurb: "Equipment, software, who can get into what, buying, trips and papers",
  icon: Laptop,
  group: "company",
  order: 20,
  area: "admin",
  tabs: [
    { id: "things", label: "Equipment and software", keywords: ["laptop", "device", "subscription", "renewal", "app"] },
    {
      id: "access",
      label: "Who has access",
      minRole: "admin",
      keywords: ["accounts", "passwords", "logins", "keys", "left the company"],
    },
    { id: "seats", label: "Unused seats", keywords: ["licences", "seats", "save money", "software cost"] },
    { id: "buying", label: "Asking to buy", keywords: ["purchase", "quote", "procurement", "order"] },
    { id: "trips", label: "Trips", keywords: ["travel", "work trip", "hotel", "flight"] },
    { id: "documents", label: "Documents", keywords: ["files", "papers", "upload", "keep until", "filing cabinet"] },
    {
      id: "backups",
      minRole: "admin",
      label: "Backups",
      keywords: ["copy of my data", "download everything", "safe copy"],
    },
  ],
  keywords: ["admin", "it", "equipment", "assets", "office", "filing", "backup"],
  opens: ["asset", "access", "purchase_request", "trip", "document", "backup"],
};
