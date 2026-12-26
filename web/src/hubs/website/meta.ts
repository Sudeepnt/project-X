import { Globe } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "website",
  title: "Website",
  blurb: "Your site, how it greets each visitor, and your own address",
  icon: Globe,
  group: "work",
  order: 20,
  area: "product",
  tabs: [
    { id: "site", label: "Your website", keywords: ["publish", "go live", "draft", "theme", "agency", "build"] },
    {
      id: "living",
      label: "Living site",
      keywords: ["visitors", "remember", "welcome back", "nudges", "returning", "personal", "enquiries", "privacy"],
    },
    { id: "pages", label: "Pages", keywords: ["sections", "edit", "headline", "prices", "questions", "contact form"] },
    { id: "look", label: "Look", keywords: ["theme", "logo", "name", "colour", "design"] },
    { id: "address", label: "Your address", keywords: ["domain", "dns", "records", "www", "connect"] },
    { id: "messages", label: "Messages", keywords: ["contact form", "enquiries", "leads", "who wrote"] },
    { id: "sell", label: "What you sell", keywords: ["services", "offers", "products", "prices", "how people buy"] },
    { id: "campaigns", label: "Campaign pages", keywords: ["landing page", "sign-up", "form", "test", "waiting list"] },
    { id: "links", label: "Short links", keywords: ["tracked link", "clicks", "share"] },
  ],
  keywords: ["site", "web", "homepage", "domain", "visitors", "landing", "online"],
  opens: ["site", "offer"],
};
