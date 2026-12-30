/** The toolbox for our own people: use a tool, see how the tools run, and what each one is built on. */
import { type Column, DataTable, HubPage, Loaded, Section } from "@/components/kit";
import { Catalogue } from "@/components/toolbox/catalogue";
import type { Catalogue as Data, Door } from "@/components/toolbox/types";
import { Badge } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/queries";

const BASE = "/api/v1/bench/toolbox";
const DOOR: Door = { use: (key) => `${BASE}/use/${key}`, refresh: [BASE] };

interface Run {
  key: string;
  title: string;
  group: string;
  engine: string;
  written_in: string;
  runs: number;
  failed: number;
  by_ai: number;
  average_ms: number | null;
  slowest_ms: number | null;
  missing: string[];
}
interface Engine {
  name: string;
  by: string;
  licence: string;
  written_in: string;
  home: string;
  program: string;
  tools: number;
}
interface Desk extends Data {
  staff: boolean;
  how_they_run: Run[];
  built_on: Engine[];
  cut_off_from_the_network: boolean;
  days: number;
}

const time = (ms: number | null) =>
  ms === null ? "—" : ms < 1000 ? `${ms}\u00a0ms` : `${(ms / 1000).toFixed(1)}\u00a0s`;

const RUNS: Column<Run>[] = [
  {
    header: "Tool",
    cell: (r) => (
      <span className="font-medium">
        {r.title}
        {r.missing.length ? <Badge className="ms-2">Needs {r.missing.join(", ")}</Badge> : null}
      </span>
    ),
  },
  { header: "Built on", cell: (r) => r.engine, wide: true },
  { header: "Written in", cell: (r) => r.written_in, wide: true },
  { header: "Uses", cell: (r) => formatNumber(r.runs), align: "right" },
  { header: "By the AI", cell: (r) => formatNumber(r.by_ai), align: "right", wide: true },
  {
    header: "Failed",
    cell: (r) => (r.failed ? <Badge tone="critical">{formatNumber(r.failed)}</Badge> : "0"),
    align: "right",
  },
  { header: "Usual time", cell: (r) => time(r.average_ms), align: "right" },
  { header: "Slowest", cell: (r) => time(r.slowest_ms), align: "right", wide: true },
];

const ENGINES: Column<Engine>[] = [
  {
    header: "Library or program",
    cell: (e) => (
      <a href={e.home} target="_blank" rel="noreferrer" className="font-medium underline-offset-2 hover:underline">
        {e.name}
      </a>
    ),
  },
  { header: "Made by", cell: (e) => e.by, wide: true },
  { header: "Written in", cell: (e) => e.written_in },
  { header: "Licence", cell: (e) => e.licence },
  { header: "Tools on it", cell: (e) => formatNumber(e.tools), align: "right" },
];

function HowTheyRun({ d }: { d: Desk }) {
  const rows = [...d.how_they_run].sort((a, b) => b.runs * (b.average_ms ?? 0) - a.runs * (a.average_ms ?? 0));
  const missing = d.how_they_run.filter((r) => r.missing.length);
  return (
    <>
      {missing.length ? (
        <Section
          title="Not set up on this server"
          subtitle="Clients see these greyed out until the program is installed."
        >
          <ul className="space-y-1 text-sm">
            {missing.map((r) => (
              <li key={r.key}>
                {r.title}: needs <span className="font-medium">{r.missing.join(", ")}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      <Section
        title={`How the tools ran, last ${d.days} days`}
        subtitle="Across every business, as counts and times only. The ones that cost the most machine time are first: those are the ones worth a faster engine."
        flush
      >
        <DataTable rows={rows} columns={RUNS} rowKey={(r) => r.key} label="How the tools ran" />
      </Section>
    </>
  );
}

function BuiltOn({ d }: { d: Desk }) {
  return (
    <>
      <Section title="How a client's file is handled">
        <ul className="list-disc space-y-1.5 ps-5 text-sm">
          <li>
            Each file is opened in a process of its own, with no keys, no database and limits on time, memory and size.
          </li>
          <li>
            While it works, that process{" "}
            {d.cut_off_from_the_network
              ? "has no network at all on this server."
              : "is not cut off from the network on this server: the machine doesn't allow an ordinary process to do that."}
          </li>
          <li>
            The file handed in is not kept. What was made is kept for {d.keep_days} days, in that business's own folder.
          </li>
          <li>A password typed into a tool is used and never written down.</li>
        </ul>
      </Section>
      <Section
        title="What the tools are built on"
        subtitle="Nothing here is written from scratch. Each tool is a few lines over one of these."
        flush
      >
        <DataTable rows={d.built_on} columns={ENGINES} rowKey={(e) => e.name} label="What the tools are built on" />
      </Section>
    </>
  );
}

export function Page() {
  const data = useApi<Desk>(BASE);
  return (
    <HubPage
      title="Toolbox"
      subtitle="The same tools our clients and their AI use. What you make here comes straight back to you and is not kept."
      tabs={[
        {
          id: "tools",
          label: "Use a tool",
          render: () => (
            <Loaded query={data} rows={6}>
              {(d) => <Catalogue data={d} door={DOOR} keeps={false} />}
            </Loaded>
          ),
        },
        {
          id: "runs",
          label: "How they run",
          render: () => (
            <Loaded query={data} rows={6}>
              {(d) => <HowTheyRun d={d} />}
            </Loaded>
          ),
        },
        {
          id: "built",
          label: "What they are built on",
          render: () => (
            <Loaded query={data} rows={6}>
              {(d) => <BuiltOn d={d} />}
            </Loaded>
          ),
        },
      ]}
    />
  );
}
