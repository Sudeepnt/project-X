import { UsersRound } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "ai-team",
  title: "Your AI team",
  blurb: "Who works for you, what each did, and how much they may do alone",
  icon: UsersRound,
  group: "ai",
  order: 10,
  opens: ["department", "skill", "trace"],
  tabs: [
    { id: "team", label: "Who works for you", keywords: ["departments", "department heads", "agents", "how well"] },
    {
      id: "trial",
      label: "Trial period",
      keywords: ["agreement", "limits", "how much alone", "who is asked"],
    },
    { id: "check", label: "To check", keywords: ["shadow", "practice", "would have done", "drafts", "right or wrong"] },
    { id: "corrections", label: "Corrections", keywords: ["examples", "changed", "said no", "remember"] },
    {
      id: "learned",
      minRole: "admin",
      label: "Lessons",
      keywords: ["learning", "what they learned", "improve", "share"],
    },
    { id: "finish", label: "Start to finish", keywords: ["work that finishes", "gaps", "proof"] },
    { id: "happened", label: "What happened", keywords: ["step by step", "did", "doing", "cost of AI", "story"] },
    { id: "turns", label: "Whose turn", keywords: ["order", "waiting behind", "one message at a time"] },
    { id: "ways", label: "Ways to do it", keywords: ["free", "cost", "a person does it", "options"] },
  ],
  keywords: ["agents", "AI", "assistants", "department", "skills", "trial", "trust"],
};
