/** The shapes this page reads. */
export interface Profile {
  id: string;
  name: string;
  kind: string;
  licence_no: string;
  country: string;
  response_hours: number;
  /** pending until our staff have checked the licence; then verified. */
  status: string;
  rating: number | null;
  ratings: number;
  missed_response_times: number;
}
/** What may be seen of a case before taking it: never what it is about. */
export interface Waiting {
  request_id: string;
  business_id: string;
  kind: string;
  tier: number;
  tier_name: string;
  waiting_since: string;
  currency: string;
}
export interface CaseLine {
  request_id: string;
  business_id: string;
  kind: string;
  tier: number;
  tier_name: string;
  respond_by: string | null;
  title: string;
  status: string;
}
export interface MayPropose {
  action_type: string;
  title: string;
  description: string;
}
export interface Case {
  id: string;
  business_id: string;
  tier: number;
  tier_name: string;
  kind: string;
  title: string;
  status: string;
  currency: string | null;
  may_propose: MayPropose[];
  packet: {
    facts?: string;
    questions?: string[];
    draft?: string;
    original_draft?: string;
    documents?: { name?: string; note?: string; url?: string }[];
    answers?: { at: string; asked: string; text: string }[];
    action?: { title?: string; summary?: string; amount_minor?: number | null; currency?: string | null };
  };
  decision_id: string | null;
  created_at: string | null;
  accepted_at: string | null;
  respond_by: string | null;
  work_log: { at: string; by: string; note?: string; edited_draft?: boolean; signed?: boolean; decision?: string }[];
  final: string | null;
  signed_off_at: string | null;
  signer_licence: string | null;
  returned_reason: string | null;
  parent_id: string | null;
  quote: { amount_minor: number; currency: string | null; note: string | null } | null;
  proof: { executed_at?: string | null } | null;
}
