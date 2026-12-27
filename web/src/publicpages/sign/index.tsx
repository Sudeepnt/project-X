/** A contract, as the person asked to sign it sees it: the words, then their name and their agreement. No sign-in. */

import { useState } from "react";
import { Loaded } from "@/components/kit";
import { Message, PublicFrame } from "@/components/public";
import { Button, Field, Input } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface SigningPage {
  from: string;
  title: string;
  body: string;
  sha256: string;
  signer: string;
  signed: boolean;
}
interface Signed {
  signed: boolean;
  everyone_signed: boolean;
}

function Words({ doc }: { doc: SigningPage }) {
  return (
    <div className="border-y border-hairline bg-fill-2 px-6 py-4">
      <div
        // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrolling region must be reachable by keyboard
        tabIndex={0}
        className="max-h-[26rem] overflow-y-auto text-[14.5px] leading-relaxed break-words whitespace-pre-wrap focus-visible:outline-2 focus-visible:outline-accent print:max-h-none"
      >
        {doc.body}
      </div>
      <p className="mt-3 text-[12.5px] text-muted">
        Fingerprint of this text: <span className="font-mono break-all">{doc.sha256}</span>
        <br />A code made from the exact words above. It is kept with your signature, so it shows which text you signed.
      </p>
    </div>
  );
}

function Done({ doc, result }: { doc: SigningPage; result: Signed | null }) {
  return (
    <>
      <Message mood="good" title={result ? "Signed. Thank you." : "You have already signed this"}>
        {result?.everyone_signed
          ? `Everyone has now signed “${doc.title}”.`
          : result
            ? `Your signature on “${doc.title}” is recorded. Others still have to sign.`
            : `Your signature on “${doc.title}” from ${doc.from} is recorded.`}
      </Message>
      <Words doc={doc} />
      <div className="flex justify-center px-6 py-4 print:hidden">
        <Button variant="ghost" onClick={() => window.print()}>
          Print or save a copy
        </Button>
      </div>
    </>
  );
}

function SignForm({ doc, token, onSigned }: { doc: SigningPage; token: string; onSigned: (r: Signed) => void }) {
  const [name, setName] = useState("");
  const [agree, setAgree] = useState(false);
  const path = `/api/v1/public/sign/${encodeURIComponent(token)}`;
  const sign = useAction(() => api.post<Signed>(path, { typed_name: name.trim(), agree, sha256: doc.sha256 }), {
    invalidate: [path],
    onSuccess: onSigned,
  });
  return (
    <>
      <div className="px-6 pt-7 pb-5">
        <p className="text-[13px] font-medium text-muted">{doc.from} has sent you this to sign</p>
        <h1 className="mt-1 font-display text-[28px] leading-tight font-semibold tracking-[-0.02em] break-words">
          {doc.title}
        </h1>
        <p className="mt-1 text-[14px] text-text-2">For {doc.signer}. Read it through before you sign.</p>
      </div>
      <Words doc={doc} />
      <form
        className="space-y-4 px-6 py-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim() && agree && !sign.isPending) sign.mutate();
        }}
      >
        <Field label="Type your full name" hint={`As it is written here: ${doc.signer}`}>
          {(id) => (
            <Input
              id={id}
              required
              maxLength={200}
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <label className="flex items-start gap-3 text-[14.5px]">
          <input
            type="checkbox"
            className="mt-0.5 size-5 shrink-0 accent-[var(--accent)]"
            checked={agree}
            onChange={(e) => setAgree(e.target.checked)}
          />
          <span>I have read this and I agree to sign it electronically.</span>
        </label>
        {sign.error ? (
          <p role="alert" className="rounded-[12px] bg-[var(--critical-soft)] px-4 py-3 text-[14px] text-critical">
            {errorMessage(sign.error)}
          </p>
        ) : null}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[12.5px] text-muted">
            Your typed name, the time and your internet address are recorded with your signature.
          </p>
          <Button
            type="submit"
            size="lg"
            variant="primary"
            className="shrink-0 justify-center"
            loading={sign.isPending}
            disabled={!name.trim() || !agree}
          >
            Sign
          </Button>
        </div>
      </form>
    </>
  );
}

export function Page() {
  const { token } = useParams({ strict: false }) as { token?: string };
  const query = useApi<SigningPage>(token ? `/api/v1/public/sign/${encodeURIComponent(token)}` : null);
  const [result, setResult] = useState<Signed | null>(null);
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <PublicFrame wide note={`Sent with ${BRAND.name}`}>
      {missing || !token ? (
        <Message mood="problem" title="This link is not valid any more">
          The contract may have changed since it was sent, or the link is incomplete. Open it again from the email, or
          ask the sender for a new one.
        </Message>
      ) : (
        <div className={query.data ? undefined : "p-6"}>
          <Loaded query={query} rows={3}>
            {(doc) =>
              result || doc.signed ? (
                <Done doc={doc} result={result} />
              ) : (
                <SignForm doc={doc} token={token} onSigned={setResult} />
              )
            }
          </Loaded>
        </div>
      )}
    </PublicFrame>
  );
}
