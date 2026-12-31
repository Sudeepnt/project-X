import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProgramsTab } from "@/hubs/extras/programs";
import { api } from "@/lib/api";

const keys = {
  address: "https://px.example/api/v1/b/b1/sdk",
  ontology: "ri.projectx.main.ontology.b1",
  days: [7, 90],
  items: [
    {
      id: "k1",
      name: "Old report",
      ending: "ab12",
      can: "read",
      made_by: "Ada",
      made_at: "2026-12-01T00:00:00Z",
      expires_at: "2027-12-01T00:00:00Z",
      last_used_at: null,
      status: "working",
    },
  ],
};

function open(role: string) {
  vi.spyOn(api, "get").mockImplementation(async (path: string) =>
    path.endsWith("/auth/me") ? { user: { id: "u" }, businesses: [{ id: "b1", role }] } : keys,
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ProgramsTab bid="b1" />
    </QueryClientProvider>,
  );
}

describe("keys for programs", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("shows a new key once, and says what it may see and never do before it is made", async () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({ key: "pxk_the-only-time" });
    open("owner");
    expect((await screen.findAllByText("Old report")).length).toBeGreaterThan(0);
    expect(screen.queryByText(/pxk_/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Make a key" }));
    expect(await screen.findByText(/never sees what people are paid/)).toBeInTheDocument();
    const make = screen.getByRole("button", { name: "Make the key" });
    expect(make).toBeDisabled();
    fireEvent.change(screen.getByLabelText("What is it for?"), { target: { value: "Monthly report" } });
    fireEvent.change(screen.getByLabelText("What may it do?"), { target: { value: "ask" } });
    fireEvent.click(make);
    expect(await screen.findByText("pxk_the-only-time")).toBeInTheDocument();
    expect(screen.getByText(/can't be read back/)).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith(expect.stringContaining("/sdk-keys"), {
      name: "Monthly report",
      can: "ask",
      days: 90,
    });
  });

  it("tells anyone else who to ask, without asking the server for the keys", async () => {
    open("editor");
    expect(await screen.findByText("Keys are for the owner and admins")).toBeInTheDocument();
    await waitFor(() => expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("sdk-keys")));
  });
});
