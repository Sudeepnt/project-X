import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  Outlet,
  redirect,
} from "@tanstack/react-router";
import { knownFirstParts, resolveLink, tabInAddress } from "@/cockpit/places";
import { AppShell } from "@/components/layout/AppShell";
import { LEGACY } from "@/hubs/legacy";
import { areaPath, DESK_PAGES, deskLoader, HUBS, hubLoader, PUBLIC_PAGES, publicLoader } from "@/hubs/registry";
import { ApiError, api } from "@/lib/api";
import type { Me } from "@/lib/types";
import { NotFound, RouteError } from "@/pages/system";

interface Ctx {
  queryClient: QueryClient;
}

// Kept until something says it changed (a business made or joined): then it is asked for again before the next page,
// or a person's new business would be unknown and they would be sent back to where they came from.
const fetchMe = (qc: QueryClient) =>
  qc
    .fetchQuery<Me>({
      queryKey: ["/api/v1/auth/me"],
      queryFn: () => api.get<Me>("/api/v1/auth/me"),
      staleTime: Number.POSITIVE_INFINITY,
    })
    .catch((e) => {
      if (e instanceof ApiError && e.status === 401) return { user: null, businesses: [], csrf_token: null } as Me;
      throw e;
    });

const root = createRootRouteWithContext<Ctx>()({
  component: Outlet,
  notFoundComponent: NotFound,
  errorComponent: RouteError,
});

const page = (loader: () => Promise<Record<string, unknown>>, name: string) =>
  lazyRouteComponent(loader as never, name);

/* ---------------------------------------------------------------- public (signed out) */
const guest = createRoute({
  getParentRoute: () => root,
  id: "guest",
  component: Outlet,
});
const auth = () => import("@/pages/auth");
const login = createRoute({ getParentRoute: () => guest, path: "/login", component: page(auth, "Login") });
const signup = createRoute({ getParentRoute: () => guest, path: "/signup", component: page(auth, "Signup") });
const forgot = createRoute({
  getParentRoute: () => guest,
  path: "/forgot-password",
  component: page(auth, "ForgotPassword"),
});
const reset = createRoute({
  getParentRoute: () => guest,
  path: "/reset-password",
  component: page(auth, "ResetPassword"),
});
const verify = createRoute({
  getParentRoute: () => guest,
  path: "/verify-email",
  component: page(auth, "VerifyEmail"),
});
const invite = createRoute({ getParentRoute: () => guest, path: "/invite", component: page(auth, "AcceptInvite") });

/* ---------------------------------------------------------------- signed in */
const authed = createRoute({
  getParentRoute: () => root,
  id: "authed",
  beforeLoad: async ({ context, location }) => {
    const me = await fetchMe(context.queryClient);
    if (!me.user) throw redirect({ to: "/login", search: { next: location.href } });
    return { me };
  },
  component: Outlet,
});

const index = createRoute({
  getParentRoute: () => authed,
  path: "/",
  beforeLoad: ({ context }) => {
    const first = context.me.businesses[0];
    const { user } = context.me;
    if (!first) throw redirect({ to: user?.desk ? "/desk" : user?.professional ? "/desk/cases" : "/onboarding" });
    const last = localStorage.getItem("px-business");
    const bid = context.me.businesses.some((b) => b.id === last) ? (last as string) : first.id;
    throw redirect({ to: "/b/$bid/today", params: { bid } });
  },
});

const deskPages = () => import("@/pages/desk-pages");
const desk = createRoute({
  getParentRoute: () => authed,
  path: "/desk",
  beforeLoad: ({ context, location }) => {
    // Someone from outside gets only the pages meant for them; the server checks every answer by itself too.
    const page = location.pathname.split("/")[2];
    if (!context.me.user?.desk && !DESK_PAGES.some((d) => d.outside && d.id === page)) throw redirect({ to: "/" });
  },
  component: page(() => import("@/components/layout/DeskShell"), "DeskShell"),
});
const deskRoutes = [
  createRoute({ getParentRoute: () => desk, path: "/", component: page(() => import("@/pages/desk"), "Desk") }),
  createRoute({ getParentRoute: () => desk, path: "/how", component: page(deskPages, "HowWorkIsDone") }),
  createRoute({
    getParentRoute: () => desk,
    path: "/team",
    beforeLoad: ({ context }) => {
      if (!context.me.user?.is_staff) throw redirect({ to: "/desk" });
    },
    component: page(deskPages, "TeamPage"),
  }),
  // More pages of the desk are folders under src/deskhubs.
  ...DESK_PAGES.map((d) =>
    createRoute({
      getParentRoute: () => desk,
      path: `/${d.id}`,
      beforeLoad: ({ context }) => {
        if (d.staffOnly && !context.me.user?.is_staff) throw redirect({ to: "/desk" });
      },
      component: page(deskLoader(d.id), "Page"),
    }),
  ),
];

const onboarding = createRoute({
  getParentRoute: () => authed,
  path: "/onboarding",
  component: page(() => import("@/pages/onboarding"), "Onboarding"),
});

const business = createRoute({
  getParentRoute: () => authed,
  path: "/b/$bid",
  beforeLoad: ({ context, params }) => {
    if (!context.me.businesses.some((b) => b.id === params.bid)) throw redirect({ to: "/" });
    localStorage.setItem("px-business", params.bid);
  },
  component: AppShell,
});

const businessIndex = createRoute({
  getParentRoute: () => business,
  path: "/",
  beforeLoad: ({ params }) => {
    throw redirect({ to: "/b/$bid/today", params });
  },
});

const child = <P extends string>(path: P, loader: () => Promise<Record<string, unknown>>, name: string) =>
  createRoute({ getParentRoute: () => business, path, component: page(loader, name) });

const P = {
  today: () => import("@/pages/today"),
  decisions: () => import("@/pages/decisions"),
  goals: () => import("@/pages/goals"),
  campaigns: () => import("@/pages/campaigns"),
  content: () => import("@/pages/content"),
  channels: () => import("@/pages/channels"),
  ads: () => import("@/pages/ads"),
  audience: () => import("@/pages/audience"),
  inbox: () => import("@/pages/inbox"),
  email: () => import("@/pages/email"),
  pages: () => import("@/pages/growth"),
  analytics: () => import("@/pages/analytics"),
  village: () => import("@/pages/village"),
  tools: () => import("@/pages/tools"),
  help: () => import("@/pages/help"),
  whatIf: () => import("@/pages/what-if"),
  brand: () => import("@/pages/brand"),
  settings: () => import("@/pages/settings"),
  everything: () => import("@/pages/everything"),
};

/** Notifications link to the backend's own names for the village; send them to the right panel. */
const moved = <T extends string>(path: T, search: (p: { id?: string }) => Record<string, string>) =>
  createRoute({
    getParentRoute: () => business,
    path,
    beforeLoad: ({ params }) => {
      const p = params as { bid: string; id?: string };
      throw redirect({ to: `/b/${p.bid}/village` as string, search: search(p) as never });
    },
  });
const villageLinks = [
  moved("/network/village", () => ({ tab: "house" })),
  moved("/network/village/deals/$id", (p) => ({ tab: "deals", deal: p.id ?? "" })),
  moved("/network/referrals", () => ({ tab: "deals" })),
];
/** Where another app sends people back after they sign in there. */
const backFromApp = createRoute({
  getParentRoute: () => business,
  path: "/settings/apps",
  beforeLoad: ({ params, location }) => {
    throw redirect({ to: `/b/${params.bid}/tools` as string, search: location.search as never });
  },
});

const businessRoutes = [
  businessIndex,
  child("/today", P.today, "Today"),
  child("/everything", P.everything, "Everything"),
  child("/decisions", P.decisions, "Decisions"),
  child("/decisions/$id", P.decisions, "Decisions"),
  child("/goals", P.goals, "Goals"),
  child("/goals/new", P.goals, "NewGoal"),
  child("/goals/$id", P.goals, "GoalDetail"),
  child("/campaigns", P.campaigns, "Campaigns"),
  child("/content", P.content, "Content"),
  child("/channels", P.channels, "Channels"),
  child("/ads", P.ads, "Ads"),
  child("/audience", P.audience, "Audience"),
  child("/inbox", P.inbox, "Inbox"),
  child("/email", P.email, "Email"),
  child("/pages", P.pages, "Growth"),
  child("/analytics", P.analytics, "Analytics"),
  child("/analytics/reports/$id", P.analytics, "Report"),
  child("/village", P.village, "Village"),
  child("/tools", P.tools, "Tools"),
  child("/help", P.help, "Help"),
  child("/help/$id", P.help, "Help"),
  child("/what-if", P.whatIf, "WhatIf"),
  child("/brand", P.brand, "Brand"),
  ...villageLinks,
  backFromApp,
  child("/settings", P.settings, "Settings"),
  // Every hub is a folder under src/hubs; it gets its page and a page for one record inside it.
  // (A hub that takes the address of a page listed in hubs/legacy.ts is skipped: the page that exists stays.)
  ...HUBS.filter((h) => !LEGACY.some((l) => l.id === h.id)).flatMap((h) => [
    child(`/${h.id}`, hubLoader(h.id), "Page"),
    createRoute({
      getParentRoute: () => business,
      path: `/${h.id}/$id`,
      // The server writes some links as "/people/hiring": a tab's name where a record's id would be.
      beforeLoad: ({ params }) => {
        const p = params as { bid: string; id: string };
        const tab = tabInAddress(h, p.id);
        if (tab) throw redirect({ href: areaPath(p.bid, h.id, tab) });
      },
      component: page(hubLoader(h.id), "Page"),
    }),
  ]),
  // Anything else inside a business: an address the server uses for something that lives on another
  // screen ("/finance/forecast", "/incidents/<id>") goes to that screen; the rest gets a plain "not found".
  createRoute({
    getParentRoute: () => business,
    path: "$",
    beforeLoad: ({ params, location }) => {
      const p = params as { bid: string; _splat?: string };
      const to = resolveLink(p._splat ?? "", location.search as Record<string, unknown>);
      if (to) throw redirect({ href: `/b/${p.bid}${to}` });
    },
    component: page(() => import("@/cockpit/Lost"), "Lost"),
  }),
];

/**
 * Links from emails, notifications and OAuth callbacks are business-relative ("/channels?tab=queue").
 * Send them into the business the person last used.
 */
const relative = createRoute({
  getParentRoute: () => authed,
  path: "$",
  beforeLoad: ({ context, location }) => {
    // Every area (hubs and older pages), the shell's own screens, and the server's names for them.
    const known = [...knownFirstParts(), "decisions", "network"];
    const first = location.pathname.split("/")[1] ?? "";
    const last = localStorage.getItem("px-business");
    const bid = context.me.businesses.find((b) => b.id === last)?.id ?? context.me.businesses[0]?.id;
    if (bid && known.includes(first)) throw redirect({ href: `/b/${bid}${location.href}` });
  },
  component: NotFound,
});

/** Pages a customer opens from an email, with no sign-in: folders under src/publicpages. */
const publicRoutes = PUBLIC_PAGES.map((p) =>
  createRoute({ getParentRoute: () => root, path: p.path, component: page(publicLoader(p.id), "Page") }),
);

const tree = root.addChildren([
  ...publicRoutes,
  guest.addChildren([login, signup, forgot, reset, verify, invite]),
  authed.addChildren([index, desk.addChildren(deskRoutes), onboarding, business.addChildren(businessRoutes), relative]),
]);

export const router = createRouter({
  routeTree: tree,
  context: { queryClient: undefined as unknown as QueryClient },
  defaultPreload: "intent",
  defaultPendingMs: 150,
  scrollRestoration: true,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
