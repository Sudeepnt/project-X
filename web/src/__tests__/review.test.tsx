import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type Choice, ReviewChoices, TEAM } from "@/components/review";
import type { Decision } from "@/lib/types";

const card = (choices: Partial<NonNullable<Decision["choices"]>> = {}) =>
  ({
    id: "d1",
    kind: "approval",
    title: "Publish a post",
    status: "pending",
    choices: {
      may_send: true,
      may_always: true,
      price_minor: 25,
      currency: "USD",
      enough_for: 40,
      can_top_up: false,
      scope: "gtm.content",
      kind: "Content publishing",
      waiting_like_it: 3,
      waiting_in_all: 9,
      rule: "me",
      ...choices,
    },
  }) as unknown as Decision;

function Card({ d }: { d: Decision }) {
  const [choice, setChoice] = useState<Choice>("me");
  return (
    <QueryClientProvider client={new QueryClient()}>
      <ReviewChoices bid="b1" d={d} choice={choice} onChoice={setChoice} />
    </QueryClientProvider>
  );
}

/** What the browser sent, once it has been sent. */
function sending() {
  const fetch = vi.fn(
    async (_url: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify({ sent: 1, left: 0, scope: null }), {
        headers: { "content-type": "application/json" },
      }),
  );
  vi.stubGlobal("fetch", fetch);
  return async () => {
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    const [url, init] = fetch.mock.calls[0]!;
    return { url: String(url), body: JSON.parse(String(init?.body)) };
  };
}

describe("who reviews a waiting card", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("offers three choices, and the first asks for nothing", () => {
    render(<Card d={card()} />);
    expect(screen.getAllByRole("radio")).toHaveLength(3);
    expect(screen.getByLabelText("Review it myself")).toBeChecked();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("sends this one only", async () => {
    const sent = sending();
    render(<Card d={card()} />);
    fireEvent.click(screen.getByLabelText(`Send to ${TEAM}`));
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    expect(await sent()).toEqual({ url: "/api/v1/b/b1/decisions/d1/review", body: { to: "projectx" } });
  });

  it("always sends this kind, and leaves what waits now unless asked", async () => {
    const sent = sending();
    render(<Card d={card()} />);
    fireEvent.click(screen.getByLabelText(`Always send to ${TEAM}`));
    expect(screen.getByText(/Also send the 3 others/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Always send" }));
    expect((await sent()).body).toEqual({ to: "projectx", always: true, everything: false, waiting_too: false });
  });

  it("does not let someone choose for good when only the owner may", () => {
    render(<Card d={card({ may_always: false })} />);
    fireEvent.click(screen.getByLabelText(`Always send to ${TEAM}`));
    expect(screen.queryByRole("button", { name: "Always send" })).toBeNull();
    expect(screen.getByText(/Only the owner or an admin/)).toBeInTheDocument();
  });

  it("shows nothing for a card only they can do", () => {
    render(<Card d={card({ may_send: false })} />);
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
  });
});
