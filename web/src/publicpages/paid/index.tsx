/** After paying an invoice online: thank you, still checking, not completed, or the link can't be used. */
import { Message, PublicFrame } from "@/components/public";
import { BRAND } from "@/lib/brand";
import { useSearch } from "@/lib/nav";

interface After {
  invoice?: string | number;
  pending?: string | number;
  cancelled?: string | number;
  error?: string;
}

export function Page() {
  const s = useSearch({ strict: false }) as After;
  const number = s.invoice ? String(s.invoice) : null;
  return (
    <PublicFrame note={`Sent with ${BRAND.name}`}>
      {s.error === "invalid" ? (
        <Message mood="problem" title="This payment link isn't complete">
          Open it again from the email it came in, or ask the business that sent it for a new one.
        </Message>
      ) : s.error ? (
        <Message mood="problem" title="This can't be paid online right now">
          {number
            ? `Invoice ${number} can't be paid through this link at the moment. Nothing was charged.`
            : "This link can't take a payment at the moment. Nothing was charged."}{" "}
          Ask the business that sent it how to pay.
        </Message>
      ) : s.cancelled ? (
        <Message mood="stopped" title="The payment was not completed">
          Nothing was charged. When you are ready, open the link in your email again.
        </Message>
      ) : s.pending ? (
        <Message mood="waiting" title="We are checking your payment">
          {number
            ? `Your bank has not confirmed the payment for invoice ${number} yet.`
            : "Your bank has not confirmed the payment yet."}{" "}
          This usually takes a few minutes. You don't need to pay again.
        </Message>
      ) : number ? (
        <Message mood="good" title="Thank you, it is paid">
          Invoice {number} is paid in full. The business has been told. You can close this page.
        </Message>
      ) : (
        <Message mood="stopped" title="Nothing to show here">
          This page is where you land after paying an invoice. Open the payment link from your email to start.
        </Message>
      )}
    </PublicFrame>
  );
}
