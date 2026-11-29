# Connectors

Generated from `backend/src/projectx/spine/apps/catalog.py` and `directory.py`. Regenerate after changing them.

**294 tools.** Key or token: 190, Through a hub (Zapier, Make, Pipedream, n8n): 45, One click (OAuth): 44, One click (maker's MCP server): 13, Paste an address: 2.

What the AI gets once connected:
- MCP apps: every tool the maker's server offers (reads at once; writes become decision cards).
- OAuth and keyed apps: `api_request` on the app's own API (GET at once; anything else needs write access and approval), plus hand-written actions where listed.
- Any API with an OpenAPI or Swagger description: one tool per operation.
- Hub apps: through the hub's MCP server once Zapier, Make, Pipedream or n8n is connected.

Addresses come from each maker's public docs and haven't been tried with real accounts yet.

## Files (10)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Backblaze B2 | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Box | One click (OAuth) | MCP server, API request tool |  |
| Dropbox | One click (OAuth) | API request tool | 2 |
| Egnyte | Key or token | API request tool |  |
| Google Docs | One click (OAuth) | API request tool | 2 |
| Google Drive | One click (OAuth) | API request tool | 2 |
| Google Sheets | One click (OAuth) | API request tool | 2 |
| OneDrive | One click (OAuth) | API request tool | 2 |
| pCloud | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| SharePoint | One click (OAuth) | API request tool |  |

## Docs (7)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Airtable | One click (OAuth) | API request tool |  |
| Baserow | Key or token | API request tool |  |
| Coda | Key or token | API request tool |  |
| Confluence | One click (OAuth) | MCP server |  |
| Evernote | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| NocoDB | Key or token | API request tool |  |
| Notion | One click (OAuth) | MCP server, API request tool | 2 |

## Email (7)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Amazon SES | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Gmail | One click (OAuth) | API request tool | 1 |
| Mailgun | Key or token | API request tool |  |
| Outlook mail | One click (OAuth) | API request tool | 1 |
| Postmark | Key or token | API request tool |  |
| Resend | Key or token | API request tool |  |
| SendGrid | Key or token | API request tool |  |

## Chat (7)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Front | Key or token | API request tool |  |
| Google Chat | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Mattermost | Key or token | API request tool |  |
| Microsoft Teams | One click (OAuth) | API request tool |  |
| Missive | Key or token | API request tool |  |
| Rocket.Chat | Key or token | API request tool |  |
| Slack | One click (OAuth) | API request tool | 3 |

## Meetings (10)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Cal.com | Key or token | API request tool |  |
| Calendly | One click (OAuth) | API request tool |  |
| Fathom (meetings) | Key or token | API request tool |  |
| Fireflies.ai | One click (maker's MCP server) |  |  |
| Google Meet | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Otter.ai | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| tl;dv | Key or token | API request tool |  |
| Webex | Key or token | API request tool |  |
| Whereby | Key or token | API request tool |  |
| Zoom | One click (OAuth) | API request tool |  |

## Crm (12)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Attio | One click (maker's MCP server) |  |  |
| Capsule CRM | Key or token | API request tool |  |
| Close | One click (maker's MCP server) | API request tool |  |
| Copper | Key or token | API request tool |  |
| Freshsales | Key or token | API request tool |  |
| HubSpot | One click (OAuth) | MCP server, API request tool | 1 |
| Insightly | Key or token | API request tool |  |
| Keap | Key or token | API request tool |  |
| Nutshell | Key or token | API request tool |  |
| Pipedrive | One click (OAuth) | API request tool |  |
| Salesforce | One click (OAuth) | API request tool |  |
| Zoho CRM | One click (OAuth) | API request tool |  |

## Projects (17)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Aha! | Key or token | API request tool |  |
| Asana | One click (OAuth) | MCP server, API request tool |  |
| Basecamp | One click (OAuth) | API request tool |  |
| ClickUp | One click (OAuth) | API request tool |  |
| GitHub | One click (OAuth) | MCP server, API request tool | 1 |
| GitLab | One click (OAuth) | API request tool |  |
| Jira | One click (OAuth) | MCP server |  |
| Linear | One click (OAuth) | MCP server, API request tool |  |
| monday.com | One click (OAuth) | MCP server, API request tool |  |
| Productboard | Key or token | API request tool |  |
| Shortcut | Key or token | API request tool |  |
| Smartsheet | Key or token | API request tool |  |
| Teamwork.com | Key or token | API request tool |  |
| Todoist | One click (OAuth) | API request tool |  |
| Trello | Key or token | API request tool |  |
| Wrike | Key or token | API request tool |  |
| YouTrack | Key or token | API request tool |  |

## Finance (15)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| BILL | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Expensify | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| FreeAgent | Key or token | API request tool |  |
| FreshBooks | Key or token | API request tool |  |
| NetSuite | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| PayPal | Key or token | API request tool |  |
| QuickBooks | One click (OAuth) | API request tool |  |
| Sage Accounting | Key or token | API request tool |  |
| Tally Prime | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Tipalti | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Wave | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Wise | Key or token | API request tool |  |
| Xero | One click (OAuth) | API request tool |  |
| Zoho Books | One click (OAuth) | API request tool |  |
| Zoho Invoice | Key or token | API request tool |  |

## Marketing (21)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| ActiveCampaign | Key or token | API request tool |  |
| Ahrefs | Key or token | API request tool |  |
| beehiiv | Key or token | API request tool |  |
| Bitly | Key or token | API request tool |  |
| Braze | Key or token | API request tool |  |
| Brevo | Key or token | API request tool |  |
| Constant Contact | Key or token | API request tool |  |
| Customer.io | Key or token | API request tool |  |
| Drip | Key or token | API request tool |  |
| Google Analytics | One click (OAuth) | API request tool |  |
| Google Search Console | One click (OAuth) | API request tool |  |
| Kit (ConvertKit) | Key or token | API request tool |  |
| Klaviyo | Key or token | API request tool |  |
| Mailchimp | One click (OAuth) | API request tool |  |
| MailerLite | Key or token | API request tool |  |
| Moz | Key or token | API request tool |  |
| Omnisend | Key or token | API request tool |  |
| Rebrandly | Key or token | API request tool |  |
| Semrush | Key or token | API request tool |  |
| Substack | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Unbounce | Key or token | API request tool |  |

## Forms (6)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Google Forms | One click (OAuth) | API request tool |  |
| Jotform | Key or token | API request tool |  |
| Qualtrics | Key or token | API request tool |  |
| SurveyMonkey | Key or token | API request tool |  |
| Tally | Key or token | API request tool |  |
| Typeform | One click (OAuth) | API request tool |  |

## Contracts (8)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Adobe Acrobat Sign | Key or token | API request tool |  |
| Clio | Key or token | API request tool |  |
| Docusign | One click (OAuth) | API request tool |  |
| Dropbox Sign | Key or token | API request tool |  |
| Ironclad | Key or token | API request tool |  |
| Juro | Key or token | API request tool |  |
| PandaDoc | Key or token | API request tool |  |
| Zoho Sign | Key or token | API request tool |  |

## Design (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Adobe Creative Cloud | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Canva | One click (OAuth) | MCP server, API request tool |  |
| Figma | One click (OAuth) | MCP server, API request tool |  |
| Miro | One click (OAuth) | API request tool |  |

## Support (11)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Crisp | Key or token | API request tool |  |
| Freshdesk | Key or token | API request tool |  |
| Gorgias | Key or token | API request tool |  |
| Help Scout | One click (OAuth) | API request tool |  |
| Intercom | One click (OAuth) | MCP server, API request tool |  |
| Kustomer | Key or token | API request tool |  |
| LiveChat | Key or token | API request tool |  |
| Statuspage | Key or token | API request tool |  |
| tawk.to | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Tidio | Key or token | API request tool |  |
| Zendesk | Key or token | API request tool |  |

## Store (13)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Adobe Commerce (Magento) | Key or token | API request tool |  |
| Amazon Seller Central | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| BigCommerce | Key or token | API request tool |  |
| EasyPost | Key or token | API request tool |  |
| eBay | Key or token | API request tool |  |
| Etsy | Key or token | API request tool |  |
| Gumroad | Key or token | API request tool |  |
| Printful | Key or token | API request tool |  |
| Shippo | Key or token | API request tool |  |
| ShipStation | Key or token | API request tool |  |
| Shopify | Key or token | API request tool |  |
| Squarespace | Key or token | API request tool |  |
| WooCommerce | Key or token | API request tool |  |

## Website (8)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Contentful | Key or token | API request tool |  |
| Framer | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Ghost | Key or token | API request tool |  |
| Sanity | Key or token | API request tool |  |
| Strapi | Key or token | API request tool |  |
| Webflow | One click (OAuth) | MCP server, API request tool |  |
| Wix | One click (maker's MCP server) |  |  |
| WordPress | Key or token | API request tool |  |

## Sales (7)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Apollo.io | Key or token | API request tool |  |
| Gong | Key or token | API request tool |  |
| Hunter | Key or token | API request tool |  |
| Instantly | Key or token | API request tool |  |
| lemlist | Key or token | API request tool |  |
| Outreach | Key or token | API request tool |  |
| Salesloft | Key or token | API request tool |  |

## Communication (8)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Aircall | Key or token | API request tool |  |
| Bird (MessageBird) | Key or token | API request tool |  |
| Dialpad | Key or token | API request tool |  |
| JustCall | Key or token | API request tool |  |
| Plivo | Key or token | API request tool |  |
| RingCentral | Key or token | API request tool |  |
| Twilio | Key or token | API request tool |  |
| Vonage | Key or token | API request tool |  |

## Social (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Buffer | Key or token | API request tool |  |
| Hootsuite | Key or token | API request tool |  |
| Later | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Sprout Social | Key or token | API request tool |  |

## Advertising (3)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| LinkedIn Ads | Key or token | API request tool |  |
| Microsoft Ads | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| TikTok Ads | Key or token | API request tool |  |

## Analytics (8)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Amplitude | Key or token | API request tool |  |
| Fathom Analytics | Key or token | API request tool |  |
| Hotjar | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Matomo | Key or token | API request tool |  |
| Mixpanel | Key or token | API request tool |  |
| Plausible | Key or token | API request tool |  |
| PostHog | One click (maker's MCP server) |  |  |
| Segment | Key or token | API request tool |  |

## Media (9)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Buzzsprout | Key or token | API request tool |  |
| Descript | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Frame.io | Key or token | API request tool |  |
| Pexels | Key or token | API request tool |  |
| Riverside | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Transistor | Key or token | API request tool |  |
| Unsplash | Key or token | API request tool |  |
| Vimeo | Key or token | API request tool |  |
| Wistia | Key or token | API request tool |  |

## Payments (11)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Adyen | Key or token | API request tool |  |
| Braintree | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Chargebee | Key or token | API request tool |  |
| Checkout.com | Key or token | API request tool |  |
| GoCardless | Key or token | API request tool |  |
| Lemon Squeezy | Key or token | API request tool |  |
| Mollie | Key or token | API request tool |  |
| Paddle | Key or token | API request tool |  |
| Recurly | Key or token | API request tool |  |
| Square | Key or token | API request tool |  |
| Stripe (data) | One click (maker's MCP server) |  |  |

## Banking (10)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Airwallex | Key or token | API request tool |  |
| Brex | Key or token | API request tool |  |
| GoCardless Bank Account Data | Key or token | API request tool |  |
| Mercury | Key or token | API request tool |  |
| Payoneer | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Plaid (bank feeds) | Key or token | API request tool |  |
| Ramp | Key or token | API request tool |  |
| Revolut Business | Key or token | API request tool |  |
| Setu (Account Aggregator) | Key or token | API request tool |  |
| TrueLayer | Key or token | API request tool |  |

## Tax (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Avalara | Key or token | API request tool |  |
| ClearTax | Key or token | API request tool |  |
| GST portal | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| TaxJar | Key or token | API request tool |  |

## Hr (17)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| 15Five | Key or token | API request tool |  |
| ADP | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| BambooHR | Key or token | API request tool |  |
| Deel | Key or token | API request tool |  |
| Deputy | Key or token | API request tool |  |
| Gusto | Key or token | API request tool |  |
| HiBob | Key or token | API request tool |  |
| Homebase | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Justworks | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Lattice | Key or token | API request tool |  |
| Personio | Key or token | API request tool |  |
| RazorpayX Payroll | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Remote | Key or token | API request tool |  |
| Rippling | Key or token | API request tool |  |
| When I Work | Key or token | API request tool |  |
| Workday | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Zoho People | Key or token | API request tool |  |

## Hiring (7)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Ashby | Key or token | API request tool |  |
| Breezy HR | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Greenhouse | Key or token | API request tool |  |
| Indeed | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Lever | Key or token | API request tool |  |
| Recruitee | Key or token | API request tool |  |
| Workable | Key or token | API request tool |  |

## Time (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Clockify | Key or token | API request tool |  |
| Everhour | Key or token | API request tool |  |
| Harvest | Key or token | API request tool |  |
| Toggl Track | Key or token | API request tool |  |

## Dev (18)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Amazon Web Services | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Azure DevOps | Key or token | API request tool |  |
| Better Stack | Key or token | API request tool |  |
| Bitbucket | Key or token | API request tool |  |
| Cloudflare | Key or token | API request tool |  |
| Datadog | Key or token | API request tool |  |
| DigitalOcean | Key or token | API request tool |  |
| Firebase | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| GoDaddy | Key or token | API request tool |  |
| Google Cloud | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Namecheap | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Netlify | One click (maker's MCP server) |  |  |
| Postman | Key or token | API request tool |  |
| Retool | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Sentry | One click (maker's MCP server) |  |  |
| Supabase | One click (maker's MCP server) |  |  |
| UptimeRobot | Key or token | API request tool |  |
| Vercel | One click (maker's MCP server) |  |  |

## Admin (8)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| 1Password | Key or token | API request tool |  |
| Bitwarden | Key or token | API request tool |  |
| Drata | Key or token | API request tool |  |
| Google Workspace admin | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| JumpCloud | Key or token | API request tool |  |
| Kandji | Key or token | API request tool |  |
| Okta | Key or token | API request tool |  |
| Vanta | Key or token | API request tool |  |

## Reviews (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Google Business Profile | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| REVIEWS.io | Key or token | API request tool |  |
| Trustpilot | Key or token | API request tool |  |
| Yelp | Key or token | API request tool |  |

## Scheduling (4)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Acuity Scheduling | Key or token | API request tool |  |
| Doodle | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Setmore | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| SimplyBook.me | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |

## Automation (5)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| IFTTT | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| Make | Key or token | API request tool |  |
| n8n | Key or token | API request tool |  |
| Pipedream (2,800+ apps) | One click (maker's MCP server) |  |  |
| Zapier (8,000+ apps) | One click (maker's MCP server) |  |  |

## Ai (3)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| ElevenLabs | Key or token | API request tool |  |
| Hugging Face | One click (maker's MCP server) |  |  |
| Perplexity | Key or token | API request tool |  |

## Travel (2)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Navan | Through a hub (Zapier, Make, Pipedream, n8n) |  |  |
| TravelPerk | Key or token | API request tool |  |

## Custom (2)

| Tool | Connects by | Also | AI actions |
|---|---|---|---|
| Any API | Paste an address |  |  |
| Any MCP server | Paste an address |  |  |
