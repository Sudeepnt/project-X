import { Star } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "reputation",
  title: "Your name out there",
  blurb: "Reviews, press, talks, podcast, events and how easily you are found",
  icon: Star,
  group: "grow",
  order: 20,
  area: "gtm",
  opens: ["review", "crisis", "talk", "episode", "pitch", "story", "marketing_event"],
  tabs: [
    {
      id: "reviews",
      label: "What people say",
      keywords: ["reviews", "ratings", "stars", "complaints", "crisis", "answer a review", "ask for a review"],
    },
    { id: "press", label: "Press and talks", keywords: ["journalist", "story", "coverage", "news", "speaking", "bio"] },
    { id: "shows", label: "Podcast and events", keywords: ["episode", "webinar", "attendance", "sign-ups", "guests"] },
    { id: "found", label: "Being found", keywords: ["search engines", "AI assistants", "SEO", "visibility"] },
    {
      id: "ideas",
      label: "Ideas and costs",
      keywords: ["campaign ideas", "cost to win a customer", "ready-made", "dates", "pay back"],
    },
    {
      id: "look",
      label: "Look and pictures",
      keywords: ["style guide", "logo", "brand look", "post pictures", "colours", "boards"],
    },
    { id: "switches", label: "What is switched on", keywords: ["abilities", "turn off", "marketing settings"] },
  ],
  keywords: ["reputation", "reviews", "press", "PR", "podcast", "events", "marketing", "word of mouth"],
};
