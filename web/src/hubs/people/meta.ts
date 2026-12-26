import { UsersRound } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "people",
  title: "People",
  blurb: "Your team, hiring, time off, pay and expenses",
  icon: UsersRound,
  group: "team",
  order: 10,
  area: "people",
  opens: [
    "employee",
    "opening",
    "candidate",
    "leave_request",
    "leave",
    "payroll_run",
    "expense_claim",
    "contractor",
    "hr_policy",
    "performance_review",
    "checklist",
    "course",
  ],
  tabs: [
    { id: "team", label: "Team", keywords: ["staff", "employees", "add a person", "last day", "who works here"] },
    { id: "hiring", label: "Hiring", keywords: ["job opening", "candidates", "applicants", "interview", "offer"] },
    { id: "time-off", label: "Time off", keywords: ["leave", "holiday", "sick", "vacation", "absence"] },
    { id: "pay", label: "Pay", keywords: ["payroll", "salary", "payslip", "wages", "pay day"] },
    { id: "expenses", label: "Expenses", keywords: ["claim", "reimburse", "receipt", "out of pocket"] },
    { id: "freelancers", label: "Freelancers", keywords: ["contractor", "freelance invoice", "hourly rate"] },
    { id: "rules", label: "Team rules", keywords: ["policy", "policies", "handbook", "accept", "acknowledge"] },
    { id: "reviews", label: "Reviews", keywords: ["performance", "probation", "goals", "appraisal"] },
    { id: "training", label: "Training", keywords: ["course", "learning", "required training"] },
    { id: "checklists", label: "Joining and leaving", keywords: ["onboarding", "offboarding", "checklist"] },
  ],
  keywords: ["hr", "human resources", "team", "staff", "employee", "hire", "payroll", "leave", "holiday"],
};
