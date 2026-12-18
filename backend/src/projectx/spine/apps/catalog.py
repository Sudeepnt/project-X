"""The tools companies already use, ready to connect in one click, so the business's AI can work with them.

Each app connects one of two ways:
- OAuth ("one click"): the person is sent to the tool, approves, and comes back connected. The platform's own
  OAuth app is used by default (client ids from the environment); a business can register its own OAuth app
  for a provider instead.
- Keys: for tools that only offer API keys or per-store tokens, a short form (the same vault as integrations).

`actions` names what the AI can do with a connected app (see `actions.py`). An app with no actions yet can still
be connected, so the person's setup is ready the day its actions arrive; the catalog says which is which.

Provider endpoints are from each provider's published OAuth documentation (late 2026). None of them has been
exercised against the real service from here yet: check each with a real account before launch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from projectx.spine.integrations.catalog import KeyField


@dataclass(frozen=True)
class OAuthProvider:
    key: str
    title: str
    authorize_url: str
    token_url: str
    extra: tuple[tuple[str, str], ...] = ()  # fixed query parameters on the consent page
    exchange_auth: str = "body"  # body: client id and secret in the form; basic: HTTP basic auth
    exchange_format: str = "form"  # form | json
    scope_sep: str = " "
    pkce: bool = True


@dataclass(frozen=True)
class App:
    key: str
    title: str
    category: str
    description: str
    provider: str | None = None  # an OAuthProvider key; None means the app connects with keys
    scopes: tuple[str, ...] = ()
    write_scopes: tuple[str, ...] = ()  # asked for instead of `scopes` when the platform keeps records there too
    fields: tuple[KeyField, ...] = ()
    actions: tuple[str, ...] = ()  # action keys, filled in by actions.py
    mcp_url: str | None = None  # the maker's own MCP server: tools discovered, sign-in discovered
    api: dict[str, Any] | None = None  # {"base", "auth", "auth_name", "prefix", "openapi_url"} for direct API calls
    bridge: bool = False  # no public API or MCP: reached through an automation hub (Zapier, Make, Pipedream, n8n)
    mcp_paste: bool = False  # an MCP server whose address is personal (Zapier, Pipedream): the business pastes it

    @property
    def connect(self) -> str:
        if self.provider:
            return "oauth"
        if self.mcp_url or self.mcp_paste:
            return "mcp"
        if self.fields:
            return "keys"
        if self.api and self.api.get("openapi_url"):
            return "api"
        return "bridge" if self.bridge else "custom"


P = OAuthProvider
PROVIDERS: dict[str, OAuthProvider] = {
    p.key: p
    for p in (
        P(
            "google",
            "Google",
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token",
            (("access_type", "offline"), ("prompt", "consent"), ("include_granted_scopes", "true")),
        ),
        P(
            "microsoft",
            "Microsoft",
            "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        ),
        P(
            "slack",
            "Slack",
            "https://slack.com/oauth/v2/authorize",
            "https://slack.com/api/oauth.v2.access",
            scope_sep=",",
            pkce=False,
        ),
        P(
            "notion",
            "Notion",
            "https://api.notion.com/v1/oauth/authorize",
            "https://api.notion.com/v1/oauth/token",
            (("owner", "user"),),
            exchange_auth="basic",
            exchange_format="json",
            pkce=False,
        ),
        P(
            "dropbox",
            "Dropbox",
            "https://www.dropbox.com/oauth2/authorize",
            "https://api.dropboxapi.com/oauth2/token",
            (("token_access_type", "offline"),),
        ),
        P("box", "Box", "https://account.box.com/api/oauth2/authorize", "https://api.box.com/oauth2/token", pkce=False),
        P(
            "atlassian",
            "Atlassian",
            "https://auth.atlassian.com/authorize",
            "https://auth.atlassian.com/oauth/token",
            (("audience", "api.atlassian.com"), ("prompt", "consent")),
            exchange_format="json",
            pkce=False,
        ),
        P(
            "hubspot",
            "HubSpot",
            "https://app.hubspot.com/oauth/authorize",
            "https://api.hubapi.com/oauth/v1/token",
            pkce=False,
        ),
        P(
            "salesforce",
            "Salesforce",
            "https://login.salesforce.com/services/oauth2/authorize",
            "https://login.salesforce.com/services/oauth2/token",
        ),
        P(
            "pipedrive",
            "Pipedrive",
            "https://oauth.pipedrive.com/oauth/authorize",
            "https://oauth.pipedrive.com/oauth/token",
            exchange_auth="basic",
            pkce=False,
        ),
        P(
            "zoho",
            "Zoho",
            "https://accounts.zoho.com/oauth/v2/auth",
            "https://accounts.zoho.com/oauth/v2/token",
            (("access_type", "offline"), ("prompt", "consent")),
            scope_sep=",",
            pkce=False,
        ),
        P("asana", "Asana", "https://app.asana.com/-/oauth_authorize", "https://app.asana.com/-/oauth_token"),
        P(
            "linear",
            "Linear",
            "https://linear.app/oauth/authorize",
            "https://api.linear.app/oauth/token",
            scope_sep=",",
        ),
        P(
            "clickup",
            "ClickUp",
            "https://app.clickup.com/api",
            "https://api.clickup.com/api/v2/oauth/token",
            pkce=False,
        ),
        P(
            "monday",
            "monday.com",
            "https://auth.monday.com/oauth2/authorize",
            "https://auth.monday.com/oauth2/token",
            pkce=False,
        ),
        P(
            "todoist",
            "Todoist",
            "https://todoist.com/oauth/authorize",
            "https://todoist.com/oauth/access_token",
            scope_sep=",",
            pkce=False,
        ),
        P(
            "basecamp",
            "Basecamp",
            "https://launchpad.37signals.com/authorization/new",
            "https://launchpad.37signals.com/authorization/token",
            (("type", "web_server"),),
            pkce=False,
        ),
        P(
            "github",
            "GitHub",
            "https://github.com/login/oauth/authorize",
            "https://github.com/login/oauth/access_token",
            pkce=False,
        ),
        P("gitlab", "GitLab", "https://gitlab.com/oauth/authorize", "https://gitlab.com/oauth/token"),
        P(
            "intuit",
            "Intuit",
            "https://appcenter.intuit.com/connect/oauth2",
            "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer",
            exchange_auth="basic",
            pkce=False,
        ),
        P(
            "xero",
            "Xero",
            "https://login.xero.com/identity/connect/authorize",
            "https://identity.xero.com/connect/token",
            exchange_auth="basic",
        ),
        P(
            "mailchimp",
            "Mailchimp",
            "https://login.mailchimp.com/oauth2/authorize",
            "https://login.mailchimp.com/oauth2/token",
            pkce=False,
        ),
        P(
            "typeform",
            "Typeform",
            "https://api.typeform.com/oauth/authorize",
            "https://api.typeform.com/oauth/token",
            pkce=False,
        ),
        P("calendly", "Calendly", "https://auth.calendly.com/oauth/authorize", "https://auth.calendly.com/oauth/token"),
        P(
            "docusign",
            "Docusign",
            "https://account.docusign.com/oauth/auth",
            "https://account.docusign.com/oauth/token",
            exchange_auth="basic",
        ),
        P(
            "figma",
            "Figma",
            "https://www.figma.com/oauth",
            "https://api.figma.com/v1/oauth/token",
            scope_sep=",",
            exchange_auth="basic",
        ),
        P(
            "canva",
            "Canva",
            "https://www.canva.com/api/oauth/authorize",
            "https://api.canva.com/rest/v1/oauth/token",
            exchange_auth="basic",
        ),
        P("miro", "Miro", "https://miro.com/oauth/authorize", "https://api.miro.com/v1/oauth/token", pkce=False),
        P("zoom", "Zoom", "https://zoom.us/oauth/authorize", "https://zoom.us/oauth/token", exchange_auth="basic"),
        P(
            "intercom",
            "Intercom",
            "https://app.intercom.com/oauth",
            "https://api.intercom.io/auth/eagle/token",
            pkce=False,
        ),
        P(
            "helpscout",
            "Help Scout",
            "https://secure.helpscout.net/authentication/authorizeClientApplication",
            "https://api.helpscout.net/v2/oauth2/token",
            pkce=False,
        ),
        P(
            "webflow",
            "Webflow",
            "https://webflow.com/oauth/authorize",
            "https://api.webflow.com/oauth/access_token",
            pkce=False,
        ),
        P(
            "airtable",
            "Airtable",
            "https://airtable.com/oauth2/v1/authorize",
            "https://airtable.com/oauth2/v1/token",
            exchange_auth="basic",
        ),
    )
}

K = KeyField
G = "https://www.googleapis.com/auth/"
_APPS = (
    # Files and documents
    App(
        "google_drive",
        "Google Drive",
        "files",
        "Search and read your files, docs and decks.",
        "google",
        ("openid", "email", G + "drive.readonly"),
    ),
    App(
        "google_docs",
        "Google Docs",
        "files",
        "Read your documents.",
        "google",
        ("openid", "email", G + "documents.readonly", G + "drive.readonly"),
    ),
    App(
        "google_sheets",
        "Google Sheets",
        "files",
        "Read your spreadsheets.",
        "google",
        ("openid", "email", G + "spreadsheets.readonly", G + "drive.readonly"),
    ),
    App(
        "onedrive",
        "OneDrive",
        "files",
        "Search and read your files.",
        "microsoft",
        ("openid", "email", "offline_access", "User.Read", "Files.Read.All"),
    ),
    App(
        "sharepoint",
        "SharePoint",
        "files",
        "Search your team sites and documents.",
        "microsoft",
        ("openid", "email", "offline_access", "User.Read", "Sites.Read.All"),
    ),
    App(
        "dropbox",
        "Dropbox",
        "files",
        "Search and read your files.",
        "dropbox",
        ("account_info.read", "files.metadata.read", "files.content.read"),
    ),
    App("box", "Box", "files", "Search and read your files.", "box"),
    App("notion", "Notion", "docs", "Search and read the pages you share with the app.", "notion"),
    App(
        "confluence",
        "Confluence",
        "docs",
        "Search your team's spaces and pages.",
        "atlassian",
        ("read:confluence-content.all", "search:confluence", "offline_access"),
    ),
    App(
        "airtable",
        "Airtable",
        "docs",
        "Read your bases and records.",
        "airtable",
        ("data.records:read", "schema.bases:read"),
    ),
    # Email and chat
    App("gmail", "Gmail", "email", "Search and read your email.", "google", ("openid", "email", G + "gmail.readonly")),
    App(
        "outlook_mail",
        "Outlook mail",
        "email",
        "Search and read your email.",
        "microsoft",
        ("openid", "email", "offline_access", "User.Read", "Mail.Read"),
    ),
    App(
        "slack",
        "Slack",
        "chat",
        "Read channels the app is added to, and post with your approval.",
        "slack",
        ("channels:read", "channels:history", "chat:write"),
    ),
    App(
        "microsoft_teams",
        "Microsoft Teams",
        "chat",
        "Read your teams and channels.",
        "microsoft",
        ("openid", "email", "offline_access", "User.Read", "Team.ReadBasic.All", "Channel.ReadBasic.All"),
    ),
    App(
        "google_chat",
        "Google Chat",
        "chat",
        "Read your spaces and their messages.",
        "google",
        ("openid", "email", G + "chat.spaces.readonly", G + "chat.messages.readonly", G + "chat.memberships.readonly"),
    ),
    App(
        "google_meet",
        "Google Meet",
        "meetings",
        "See your meetings, who came and what was said (where a transcript was made).",
        "google",
        ("openid", "email", G + "meetings.space.readonly"),
    ),
    App(
        "zoom",
        "Zoom",
        "meetings",
        "See your meetings and recordings.",
        "zoom",
        ("meeting:read:list_meetings", "cloud_recording:read:list_user_recordings"),
    ),
    App("calendly", "Calendly", "meetings", "See bookings made through your scheduling links.", "calendly"),
    App(
        "cal_com",
        "Cal.com",
        "meetings",
        "See bookings made through your scheduling links.",
        fields=(K("api_key", "API key"),),
    ),
    # CRM and sales
    App(
        "hubspot",
        "HubSpot",
        "crm",
        "Search your contacts, companies and deals.",
        "hubspot",
        ("oauth", "crm.objects.contacts.read", "crm.objects.companies.read", "crm.objects.deals.read"),
    ),
    App(
        "salesforce",
        "Salesforce",
        "crm",
        "Search your accounts, contacts and opportunities.",
        "salesforce",
        ("api", "refresh_token"),
    ),
    App("pipedrive", "Pipedrive", "crm", "Search your people, organisations and deals.", "pipedrive"),
    App("zoho_crm", "Zoho CRM", "crm", "Search your leads, contacts and deals.", "zoho", ("ZohoCRM.modules.READ",)),
    App("close", "Close", "crm", "Search your leads and opportunities.", fields=(K("api_key", "API key"),)),
    # Projects and work
    App("asana", "Asana", "projects", "See projects and tasks.", "asana", ("default",)),
    App(
        "jira",
        "Jira",
        "projects",
        "Search issues across your projects.",
        "atlassian",
        ("read:jira-work", "read:jira-user", "offline_access"),
    ),
    App("linear", "Linear", "projects", "Search issues and projects.", "linear", ("read",)),
    App(
        "trello",
        "Trello",
        "projects",
        "See boards and cards.",
        fields=(K("api_key", "API key", secret=False), K("token", "Token")),
    ),
    App("clickup", "ClickUp", "projects", "See spaces, lists and tasks.", "clickup"),
    App("monday", "monday.com", "projects", "See boards and items.", "monday", ("boards:read",)),
    App("todoist", "Todoist", "projects", "See projects and tasks.", "todoist", ("data:read",)),
    App("basecamp", "Basecamp", "projects", "See projects, to-dos and messages.", "basecamp"),
    App("github", "GitHub", "projects", "Search issues and pull requests.", "github", ("read:user", "repo")),
    App("gitlab", "GitLab", "projects", "Search issues and merge requests.", "gitlab", ("read_api",)),
    # Finance
    App(
        "quickbooks",
        "QuickBooks",
        "finance",
        "Read invoices, bills and reports.",
        "intuit",
        ("com.intuit.quickbooks.accounting", "openid", "email"),
    ),
    App(
        "xero",
        "Xero",
        "finance",
        "Read invoices, bills and reports.",
        "xero",
        # Xero apps made since 2 March 2026 only get these narrower permissions, not "accounting.transactions"
        (
            "openid",
            "email",
            "offline_access",
            "accounting.invoices.read",
            "accounting.payments.read",
            "accounting.contacts.read",
            "accounting.settings.read",
        ),
        (
            "openid",
            "email",
            "offline_access",
            "accounting.invoices",
            "accounting.payments",
            "accounting.contacts",
            "accounting.settings.read",
        ),
    ),
    App(
        "zoho_books",
        "Zoho Books",
        "finance",
        "Read invoices and expenses.",
        "zoho",
        ("ZohoBooks.fullaccess.READ",),
        (
            "ZohoBooks.settings.READ",
            "ZohoBooks.contacts.READ",
            "ZohoBooks.contacts.CREATE",
            "ZohoBooks.invoices.READ",
            "ZohoBooks.invoices.CREATE",
            "ZohoBooks.customerpayments.READ",
            "ZohoBooks.customerpayments.CREATE",
            "ZohoBooks.creditnotes.READ",
            "ZohoBooks.creditnotes.CREATE",
        ),
    ),
    App("freshbooks", "FreshBooks", "finance", "Read invoices and expenses.", fields=(K("token", "Access token"),)),
    App(
        "paypal",
        "PayPal",
        "finance",
        "Read payments and payouts.",
        fields=(K("client_id", "Client id", secret=False), K("client_secret", "Secret")),
    ),
    App("wise", "Wise", "finance", "Read balances and transfers.", fields=(K("token", "API token"),)),
    # Marketing and forms
    App("mailchimp", "Mailchimp", "marketing", "Read audiences and campaign results.", "mailchimp"),
    App("brevo", "Brevo", "marketing", "Read contacts and campaign results.", fields=(K("api_key", "API key"),)),
    App("kit", "Kit (ConvertKit)", "marketing", "Read subscribers and broadcasts.", fields=(K("api_key", "API key"),)),
    App(
        "google_analytics",
        "Google Analytics",
        "marketing",
        "Read website traffic and conversions.",
        "google",
        ("openid", "email", G + "analytics.readonly"),
    ),
    App(
        "google_search_console",
        "Google Search Console",
        "marketing",
        "Read search traffic and queries.",
        "google",
        ("openid", "email", G + "webmasters.readonly"),
    ),
    App(
        "typeform",
        "Typeform",
        "forms",
        "Read forms and responses.",
        "typeform",
        ("forms:read", "responses:read", "offline"),
    ),
    App(
        "google_forms",
        "Google Forms",
        "forms",
        "Read form responses.",
        "google",
        ("openid", "email", G + "forms.responses.readonly", G + "forms.body.readonly"),
    ),
    App("tally", "Tally", "forms", "Read forms and submissions.", fields=(K("api_key", "API key"),)),
    App("jotform", "Jotform", "forms", "Read forms and submissions.", fields=(K("api_key", "API key"),)),
    # Contracts and design
    App("docusign", "Docusign", "contracts", "See envelopes and their status.", "docusign", ("signature", "extended")),
    App("pandadoc", "PandaDoc", "contracts", "See documents and their status.", fields=(K("api_key", "API key"),)),
    App("figma", "Figma", "design", "Read files and comments.", "figma", ("file_content:read", "file_comments:read")),
    App("canva", "Canva", "design", "See your designs.", "canva", ("design:meta:read", "profile:read")),
    App("miro", "Miro", "design", "Read your boards.", "miro", ("boards:read",)),
    # Support
    App("intercom", "Intercom", "support", "Read conversations and contacts.", "intercom"),
    App(
        "zendesk",
        "Zendesk",
        "support",
        "Read tickets.",
        fields=(
            K("subdomain", "Subdomain", secret=False, hint="yourcompany"),
            K("email", "Agent email", secret=False),
            K("api_token", "API token"),
        ),
    ),
    App(
        "freshdesk",
        "Freshdesk",
        "support",
        "Read tickets.",
        fields=(K("domain", "Domain", secret=False, hint="yourcompany.freshdesk.com"), K("api_key", "API key")),
    ),
    App("helpscout", "Help Scout", "support", "Read conversations.", "helpscout"),
    # The organisation's own accounts (read by an administrator of the Google Workspace)
    App(
        "google_workspace_admin",
        "Google Workspace admin",
        "admin",
        "See the people and groups in your organisation (sign in as a Workspace administrator).",
        "google",
        (
            "openid",
            "email",
            G + "admin.directory.user.readonly",
            G + "admin.directory.group.readonly",
            G + "admin.directory.group.member.readonly",
        ),
    ),
    # Website and store
    App(
        "shopify",
        "Shopify",
        "store",
        "Read orders, products and customers.",
        fields=(
            K("shop", "Store domain", secret=False, hint="yourstore.myshopify.com"),
            K("access_token", "Admin API access token"),
        ),
    ),
    App(
        "woocommerce",
        "WooCommerce",
        "store",
        "Read orders and products.",
        fields=(
            K("url", "Store URL", secret=False),
            K("key", "Consumer key", secret=False),
            K("secret", "Consumer secret"),
        ),
    ),
    App("webflow", "Webflow", "website", "Read sites and collections.", "webflow", ("sites:read", "cms:read")),
    App(
        "wordpress",
        "WordPress",
        "website",
        "Read posts and pages.",
        fields=(
            K("url", "Site URL", secret=False),
            K("username", "Username", secret=False),
            K("app_password", "Application password"),
        ),
    ),
)

APPS: dict[str, App] = {a.key: a for a in _APPS}
CATEGORIES: tuple[str, ...] = (
    "files",
    "docs",
    "email",
    "chat",
    "meetings",
    "crm",
    "projects",
    "finance",
    "marketing",
    "forms",
    "contracts",
    "design",
    "support",
    "store",
    "website",
)

from projectx.spine.apps.directory import extend as _extend  # noqa: E402 - the directory adds to the lists above

_extend()
