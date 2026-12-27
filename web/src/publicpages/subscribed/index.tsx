/** After signing up to a plan online: welcome, still checking, not completed, or the link can't be used. */
import { Message, PublicFrame } from "@/components/public";
import { BRAND } from "@/lib/brand";
import { useSearch } from "@/lib/nav";

interface After {
  plan?: string;
  pending?: string | number;
  cancelled?: string | number;
  error?: string;
}

export function Page() {
  const s = useSearch({ strict: false }) as After;
  return (
    <PublicFrame note={`Sent with ${BRAND.name}`}>
      {s.error === "invalid" ? (
        <Message mood="problem" title="This sign-up link isn't complete">
          Open it again from where you found it, or ask the business for a new one.
        </Message>
      ) : s.error ? (
        <Message mood="problem" title="You can't sign up through this link right now">
          The plan may no longer be offered, or paying online isn't available at the moment. Nothing was charged. Ask
          the business how to sign up.
        </Message>
      ) : s.cancelled ? (
        <Message mood="stopped" title="You did not sign up">
          Nothing was charged. When you are ready, open the sign-up link again.
        </Message>
      ) : s.pending ? (
        <Message mood="waiting" title="We are checking your payment">
          Your bank has not confirmed it yet. This usually takes a few minutes. You don't need to sign up again.
        </Message>
      ) : s.plan ? (
        <Message mood="good" title="You are signed up">
          Thank you. Your first payment went through, and the business has been told. You can close this page.
        </Message>
      ) : (
        <Message mood="stopped" title="Nothing to show here">
          This page is where you land after signing up to a plan. Open the sign-up link to start.
        </Message>
      )}
    </PublicFrame>
  );
}
