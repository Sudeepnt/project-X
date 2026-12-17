# ruff: noqa: E501  (the directory is a data table: one tool per line reads best)
"""The directory: the tools businesses run on, by department, and how each one connects.

How each connects (`how`):
- mcp:    the maker runs an MCP server. One click: sign-in is discovered and the platform registers itself.
- rest:   a key (or token) and the API's address. The AI gets a request tool on that address: reads at once,
          anything that changes data becomes a decision card. `detail` is "base;auth" where auth is bearer,
          header:Name, header:Name:Prefix, query:name, basic (key as the user name) or basic_user.
          Placeholders like {subdomain} in the base become fields to fill in.
- bridge: no public API or MCP server: reached through an automation hub's MCP server (Zapier, Make, Pipedream,
          n8n), which connects thousands of apps at once.

Addresses and MCP servers come from each maker's public documentation (late 2026). None has been tried against
the real service from here: check each with a real account before relying on it.
"""

from __future__ import annotations

import re

from projectx.spine.integrations.catalog import KeyField

# key | title | category | how | detail | what the AI can do there
ROWS = """
attio|Attio|crm|mcp|https://mcp.attio.com/mcp|Records, lists and notes in your CRM
copper|Copper|crm|rest|https://api.copper.com/developer_api/v1;header:X-PW-AccessToken|Leads, people and deals
freshsales|Freshsales|crm|rest|https://{domain}/crm/sales/api;header:Authorization:Token token=|Contacts, accounts, deals
insightly|Insightly|crm|rest|https://api.insightly.com/v3.1;basic|Contacts, organisations, opportunities
keap|Keap|crm|rest|https://api.infusionsoft.com/crm/rest/v1;header:X-Keap-API-Key|Contacts, tags, orders
capsule|Capsule CRM|crm|rest|https://api.capsulecrm.com/api/v2;bearer|Parties, opportunities, tasks
nutshell|Nutshell|crm|rest|https://app.nutshell.com/rest;basic_user|Leads, contacts, accounts
apollo|Apollo.io|sales|rest|https://api.apollo.io/api/v1;header:X-Api-Key|Prospects, sequences, enrichment
lemlist|lemlist|sales|rest|https://api.lemlist.com/api;basic|Campaigns, leads, activities
instantly|Instantly|sales|rest|https://api.instantly.ai/api/v2;bearer|Cold email campaigns and leads
outreach|Outreach|sales|rest|https://api.outreach.io/api/v2;bearer|Prospects, sequences, mailings
salesloft|Salesloft|sales|rest|https://api.salesloft.com/v2;bearer|People, cadences, calls
hunter|Hunter|sales|rest|https://api.hunter.io/v2;query:api_key|Find and verify email addresses
gong|Gong|sales|rest|https://api.gong.io/v2;basic_user|Calls, transcripts, deal signals
fireflies|Fireflies.ai|meetings|mcp|https://api.fireflies.ai/mcp|Meeting transcripts and summaries
fathom_video|Fathom (meetings)|meetings|rest|https://api.fathom.ai/external/v1;header:X-Api-Key|Meeting notes and recordings
tldv|tl;dv|meetings|rest|https://pasta.tldv.io/v1alpha1;header:x-api-key|Meeting recordings and notes
otter|Otter.ai|meetings|bridge||Meeting transcripts
google_meet|Google Meet|meetings|bridge||Meeting spaces and recordings (through Google Workspace)
webex|Webex|meetings|rest|https://webexapis.com/v1;bearer|Meetings, messages, recordings
whereby|Whereby|meetings|rest|https://api.whereby.dev/v1;bearer|Meeting rooms
twilio|Twilio|communication|rest|https://api.twilio.com/2010-04-01;basic_user|SMS, voice calls, WhatsApp
vonage|Vonage|communication|rest|https://api.nexmo.com;basic_user|SMS and voice
plivo|Plivo|communication|rest|https://api.plivo.com/v1;basic_user|SMS and voice
messagebird|Bird (MessageBird)|communication|rest|https://api.bird.com;header:Authorization:AccessKey |SMS, WhatsApp, email
sendgrid|SendGrid|email|rest|https://api.sendgrid.com/v3;bearer|Transactional email and stats
postmark|Postmark|email|rest|https://api.postmarkapp.com;header:X-Postmark-Server-Token|Transactional email
mailgun|Mailgun|email|rest|https://api.mailgun.net/v3;basic_user|Email sending and logs
resend|Resend|email|rest|https://api.resend.com;bearer|Transactional email
aws_ses|Amazon SES|email|bridge||Email sending (AWS signed requests: through a hub or your own SMTP)
front|Front|chat|rest|https://api2.frontapp.com;bearer|Shared inbox conversations
missive|Missive|chat|rest|https://public.missiveapp.com/v1;bearer|Shared inbox
mattermost|Mattermost|chat|rest|https://{server}/api/v4;bearer|Channels and messages
rocket_chat|Rocket.Chat|chat|rest|https://{server}/api/v1;header:X-Auth-Token|Channels and messages
google_chat|Google Chat|chat|bridge||Spaces and messages (through Google Workspace)
aircall|Aircall|communication|rest|https://api.aircall.io/v1;basic_user|Calls and contacts
ringcentral|RingCentral|communication|rest|https://platform.ringcentral.com/restapi/v1.0;bearer|Calls, SMS, fax
dialpad|Dialpad|communication|rest|https://dialpad.com/api/v2;bearer|Calls, SMS, contacts
justcall|JustCall|communication|rest|https://api.justcall.io/v2.1;header:Authorization|Calls and SMS
activecampaign|ActiveCampaign|marketing|rest|https://{account}.api-us1.com/api/3;header:Api-Token|Contacts, automations, campaigns
klaviyo|Klaviyo|marketing|rest|https://a.klaviyo.com/api;header:Authorization:Klaviyo-API-Key |Profiles, lists, flows, campaigns
constant_contact|Constant Contact|marketing|rest|https://api.cc.email/v3;bearer|Contacts and campaigns
beehiiv|beehiiv|marketing|rest|https://api.beehiiv.com/v2;bearer|Newsletter posts and subscribers
substack|Substack|marketing|bridge||Newsletter posts and subscribers
mailerlite|MailerLite|marketing|rest|https://connect.mailerlite.com/api;bearer|Subscribers, groups, campaigns
omnisend|Omnisend|marketing|rest|https://api.omnisend.com/v3;header:X-API-KEY|Contacts and campaigns
drip|Drip|marketing|rest|https://api.getdrip.com/v2;basic|Subscribers and workflows
customer_io|Customer.io|marketing|rest|https://api.customer.io/v1;bearer|People, campaigns, messages
braze|Braze|marketing|rest|https://{instance}.braze.com;bearer|Users, campaigns, canvases
semrush|Semrush|marketing|rest|https://api.semrush.com;query:key|Keywords, rankings, competitors
ahrefs|Ahrefs|marketing|rest|https://api.ahrefs.com/v3;bearer|Backlinks, keywords, site audit
moz|Moz|marketing|rest|https://lsapi.seomoz.com/v2;basic_user|Links and domain authority
buffer|Buffer|social|rest|https://api.bufferapp.com/1;query:access_token|Scheduled social posts
hootsuite|Hootsuite|social|rest|https://platform.hootsuite.com/v1;bearer|Scheduled social posts
later|Later|social|bridge||Scheduled social posts
sprout_social|Sprout Social|social|rest|https://api.sproutsocial.com/v1;bearer|Social posts and analytics
linkedin_ads|LinkedIn Ads|advertising|rest|https://api.linkedin.com/rest;bearer|Campaigns and results
tiktok_ads|TikTok Ads|advertising|rest|https://business-api.tiktok.com/open_api/v1.3;header:Access-Token|Campaigns and results
microsoft_ads|Microsoft Ads|advertising|bridge||Campaigns and results
mixpanel|Mixpanel|analytics|rest|https://mixpanel.com/api;basic_user|Events, funnels, retention
amplitude|Amplitude|analytics|rest|https://amplitude.com/api/2;basic_user|Events, cohorts, charts
posthog|PostHog|analytics|mcp|https://mcp.posthog.com/mcp|Product analytics, flags, session data
segment|Segment|analytics|rest|https://api.segmentapis.com;bearer|Sources, destinations, events
plausible|Plausible|analytics|rest|https://plausible.io/api/v2;bearer|Website traffic
fathom_analytics|Fathom Analytics|analytics|rest|https://api.usefathom.com/v1;bearer|Website traffic
matomo|Matomo|analytics|rest|https://{server};query:token_auth|Website traffic
hotjar|Hotjar|analytics|bridge||Heatmaps and feedback
bitly|Bitly|marketing|rest|https://api-ssl.bitly.com/v4;bearer|Short links and clicks
rebrandly|Rebrandly|marketing|rest|https://api.rebrandly.com/v1;header:apikey|Short links and clicks
unbounce|Unbounce|marketing|rest|https://api.unbounce.com;bearer|Landing pages and leads
surveymonkey|SurveyMonkey|forms|rest|https://api.surveymonkey.com/v3;bearer|Surveys and responses
qualtrics|Qualtrics|forms|rest|https://{datacenter}.qualtrics.com/API/v3;header:X-API-TOKEN|Surveys and responses
wistia|Wistia|media|rest|https://api.wistia.com/v1;bearer|Videos and stats
vimeo|Vimeo|media|rest|https://api.vimeo.com;bearer|Videos and stats
buzzsprout|Buzzsprout|media|rest|https://www.buzzsprout.com/api;header:Authorization:Token token=|Podcast episodes
transistor|Transistor|media|rest|https://api.transistor.fm/v1;header:x-api-key|Podcast episodes and analytics
riverside|Riverside|media|bridge||Recordings
descript|Descript|media|bridge||Video and audio projects
frame_io|Frame.io|media|rest|https://api.frame.io/v4;bearer|Video review
unsplash|Unsplash|media|rest|https://api.unsplash.com;header:Authorization:Client-ID |Free photos
pexels|Pexels|media|rest|https://api.pexels.com/v1;header:Authorization|Free photos and videos
stripe|Stripe (data)|payments|mcp|https://mcp.stripe.com|Customers, payments, invoices, subscriptions
square|Square|payments|rest|https://connect.squareup.com/v2;bearer|Payments, orders, customers, catalog
paddle|Paddle|payments|rest|https://api.paddle.com;bearer|Subscriptions and transactions
lemon_squeezy|Lemon Squeezy|payments|rest|https://api.lemonsqueezy.com/v1;bearer|Orders, subscriptions, licences
chargebee|Chargebee|payments|rest|https://{site}.chargebee.com/api/v2;basic|Subscriptions and invoices
recurly|Recurly|payments|rest|https://v3.recurly.com;basic|Subscriptions and invoices
gocardless|GoCardless|payments|rest|https://api.gocardless.com;bearer|Direct debit payments
braintree|Braintree|payments|bridge||Payments (GraphQL with signed keys)
adyen|Adyen|payments|rest|https://management-test.adyen.com/v3;header:X-API-Key|Payments and payouts
mollie|Mollie|payments|rest|https://api.mollie.com/v2;bearer|Payments and refunds
checkout_com|Checkout.com|payments|rest|https://api.checkout.com;bearer|Payments
wave|Wave|finance|bridge||Invoices and accounting (GraphQL)
sage|Sage Accounting|finance|rest|https://api.accounting.sage.com/v3.1;bearer|Invoices, bills, ledgers
netsuite|NetSuite|finance|bridge||ERP records (token-based signing)
tally_prime|Tally Prime|finance|bridge||Books kept in Tally (runs on your computer)
zoho_invoice|Zoho Invoice|finance|rest|https://www.zohoapis.com/invoice/v3;header:Authorization:Zoho-oauthtoken |Invoices and estimates
freeagent|FreeAgent|finance|rest|https://api.freeagent.com/v2;bearer|Invoices, bills, banking
bill_com|BILL|finance|bridge||Payables and receivables (session-based API)
expensify|Expensify|finance|bridge||Expense reports (job-based API)
ramp|Ramp|banking|rest|https://api.ramp.com/developer/v1;bearer|Cards, transactions, bills
brex|Brex|banking|rest|https://platform.brexapis.com;bearer|Cards, transactions, budgets
mercury|Mercury|banking|rest|https://api.mercury.com/api/v1;bearer|Bank accounts and transactions
plaid|Plaid (bank feeds)|banking|rest|https://production.plaid.com;header:PLAID-SECRET|Bank transactions, read-only
gocardless_bank_data|GoCardless Bank Account Data|banking|rest|https://bankaccountdata.gocardless.com/api/v2;bearer|Bank transactions (EU/UK)
truelayer|TrueLayer|banking|rest|https://api.truelayer.com/data/v1;bearer|Bank transactions (UK/EU)
setu|Setu (Account Aggregator)|banking|rest|https://fiu-uat.setu.co;header:x-client-secret|Bank data in India, with consent
revolut_business|Revolut Business|banking|rest|https://b2b.revolut.com/api/1.0;bearer|Accounts and transactions
airwallex|Airwallex|banking|rest|https://api.airwallex.com/api/v1;bearer|Accounts, FX, payouts
payoneer|Payoneer|banking|bridge||Payouts
tipalti|Tipalti|finance|bridge||Supplier payouts (SOAP)
avalara|Avalara|tax|rest|https://rest.avatax.com/api/v2;basic_user|Sales tax rates and filings
taxjar|TaxJar|tax|rest|https://api.taxjar.com/v2;bearer|Sales tax rates and reports
cleartax|ClearTax|tax|rest|https://api.clear.in;header:x-cleartax-auth-token|GST and e-invoicing in India
gst_portal|GST portal|tax|bridge||Government portal (needs a browser agent; not built yet)
gusto|Gusto|hr|rest|https://api.gusto.com/v1;bearer|Payroll, employees, contractors
deel|Deel|hr|rest|https://api.letsdeel.com/rest/v2;bearer|Contracts and global payroll
remote|Remote|hr|rest|https://gateway.remote.com/v1;bearer|Global employment and payroll
rippling|Rippling|hr|rest|https://api.rippling.com/platform/api;bearer|Employees, payroll, devices
bamboohr|BambooHR|hr|rest|https://api.bamboohr.com/api/gateway.php/{subdomain}/v1;basic|Employees and time off
personio|Personio|hr|rest|https://api.personio.de/v2;bearer|Employees, absences, attendance
hibob|HiBob|hr|rest|https://api.hibob.com/v1;basic_user|People and time off
workday|Workday|hr|bridge||HR records (SOAP and tenant-specific)
adp|ADP|hr|bridge||Payroll and HR (partner programme required)
justworks|Justworks|hr|bridge||Payroll and benefits
razorpayx_payroll|RazorpayX Payroll|hr|bridge||Payroll in India
zoho_people|Zoho People|hr|rest|https://people.zoho.com/people/api;header:Authorization:Zoho-oauthtoken |Employees and leave
greenhouse|Greenhouse|hiring|rest|https://harvest.greenhouse.io/v1;basic|Jobs, candidates, applications
lever|Lever|hiring|rest|https://api.lever.co/v1;basic|Postings and candidates
workable|Workable|hiring|rest|https://{subdomain}.workable.com/spi/v3;bearer|Jobs and candidates
ashby|Ashby|hiring|rest|https://api.ashbyhq.com;basic|Jobs and candidates
recruitee|Recruitee|hiring|rest|https://api.recruitee.com/c/{company_id};bearer|Jobs and candidates
breezy|Breezy HR|hiring|bridge||Jobs and candidates
indeed|Indeed|hiring|bridge||Job posts and applicants
lattice|Lattice|hr|rest|https://api.latticehq.com/v1;bearer|Reviews, goals, feedback
fifteen_five|15Five|hr|rest|https://my.15five.com/api/public;bearer|Check-ins and objectives
deputy|Deputy|hr|rest|https://{install}.deputy.com/api/v1;bearer|Rosters and timesheets
when_i_work|When I Work|hr|rest|https://api.wheniwork.com/2;header:W-Token|Shifts and timesheets
homebase|Homebase|hr|bridge||Shifts and timesheets
harvest|Harvest|time|rest|https://api.harvestapp.com/v2;bearer|Time, projects, invoices
toggl|Toggl Track|time|rest|https://api.track.toggl.com/api/v9;basic|Time entries and projects
clockify|Clockify|time|rest|https://api.clockify.me/api/v1;header:X-Api-Key|Time entries and projects
everhour|Everhour|time|rest|https://api.everhour.com;header:X-Api-Key|Time and budgets
smartsheet|Smartsheet|projects|rest|https://api.smartsheet.com/2.0;bearer|Sheets and rows
wrike|Wrike|projects|rest|https://www.wrike.com/api/v4;bearer|Tasks and projects
teamwork|Teamwork.com|projects|rest|https://{site}.teamwork.com;basic|Projects, tasks, time
coda|Coda|docs|rest|https://coda.io/apis/v1;bearer|Docs and tables
evernote|Evernote|docs|bridge||Notes
shortcut|Shortcut|projects|rest|https://api.app.shortcut.com/api/v3;header:Shortcut-Token|Stories and epics
youtrack|YouTrack|projects|rest|https://{server}/api;bearer|Issues and projects
azure_devops|Azure DevOps|dev|rest|https://dev.azure.com/{organization};basic|Work items, repos, pipelines
bitbucket|Bitbucket|dev|rest|https://api.bitbucket.org/2.0;bearer|Repositories and pull requests
productboard|Productboard|projects|rest|https://api.productboard.com;bearer|Features and customer notes
aha|Aha!|projects|rest|https://{subdomain}.aha.io/api/v1;bearer|Roadmaps and ideas
nocodb|NocoDB|docs|rest|https://{server}/api/v2;header:xc-token|Tables and records
baserow|Baserow|docs|rest|https://api.baserow.io/api;header:Authorization:Token |Tables and records
okta|Okta|admin|rest|https://{domain}/api/v1;header:Authorization:SSWS |Users, groups, apps
jumpcloud|JumpCloud|admin|rest|https://console.jumpcloud.com/api;header:x-api-key|Users, devices, groups
google_workspace_admin|Google Workspace admin|admin|bridge||Users and groups (through Google Workspace)
one_password|1Password|admin|rest|https://events.1password.com/api/v2;bearer|Sign-in and item-usage events
bitwarden|Bitwarden|admin|rest|https://api.bitwarden.com/public;bearer|Members, groups, collections
kandji|Kandji|admin|rest|https://{subdomain}.api.kandji.io/api/v1;bearer|Devices
vanta|Vanta|admin|rest|https://api.vanta.com/v1;bearer|Compliance tests and evidence
drata|Drata|admin|rest|https://public-api.drata.com;bearer|Compliance controls and evidence
gorgias|Gorgias|support|rest|https://{domain}.gorgias.com/api;basic_user|Tickets and customers
kustomer|Kustomer|support|rest|https://api.kustomerapp.com/v1;bearer|Conversations and customers
crisp|Crisp|support|rest|https://api.crisp.chat/v1;basic_user|Chats and contacts
livechat|LiveChat|support|rest|https://api.livechatinc.com/v3.5;bearer|Chats and customers
tidio|Tidio|support|rest|https://api.tidio.co;header:X-Tidio-Openapi-Client-Secret|Chats and contacts
tawk_to|tawk.to|support|bridge||Chats
statuspage|Statuspage|support|rest|https://api.statuspage.io/v1;header:Authorization:OAuth |Incidents and components
trustpilot|Trustpilot|reviews|rest|https://api.trustpilot.com/v1;header:apikey|Reviews and invitations
google_business_profile|Google Business Profile|reviews|bridge||Reviews and listing (through Google Workspace)
yelp|Yelp|reviews|rest|https://api.yelp.com/v3;bearer|Business listing and reviews
reviews_io|REVIEWS.io|reviews|rest|https://api.reviews.io;header:apikey|Reviews
bigcommerce|BigCommerce|store|rest|https://api.bigcommerce.com/stores/{store_hash}/v3;header:X-Auth-Token|Orders, products, customers
magento|Adobe Commerce (Magento)|store|rest|https://{server}/rest/V1;bearer|Orders, products, customers
squarespace|Squarespace|store|rest|https://api.squarespace.com/1.0;bearer|Orders, products, inventory
wix|Wix|website|mcp|https://mcp.wix.com/mcp|Sites, stores, bookings
etsy|Etsy|store|rest|https://openapi.etsy.com/v3;header:x-api-key|Listings and orders
amazon_seller|Amazon Seller Central|store|bridge||Orders and listings (partner approval required)
ebay|eBay|store|rest|https://api.ebay.com;bearer|Listings and orders
gumroad|Gumroad|store|rest|https://api.gumroad.com/v2;query:access_token|Products and sales
shippo|Shippo|store|rest|https://api.goshippo.com;header:Authorization:ShippoToken |Shipping labels and tracking
shipstation|ShipStation|store|rest|https://ssapi.shipstation.com;basic_user|Orders and shipments
easypost|EasyPost|store|rest|https://api.easypost.com/v2;basic|Shipping labels and tracking
printful|Printful|store|rest|https://api.printful.com;bearer|Print-on-demand orders
framer|Framer|website|bridge||Sites
ghost|Ghost|website|rest|https://{domain}/ghost/api/admin;header:Authorization:Ghost |Posts and members
contentful|Contentful|website|rest|https://api.contentful.com;bearer|Content entries
sanity|Sanity|website|rest|https://{project_id}.api.sanity.io/v2024-01-01;bearer|Content documents
strapi|Strapi|website|rest|https://{server}/api;bearer|Content entries
vercel|Vercel|dev|mcp|https://mcp.vercel.com|Deployments, projects, logs
netlify|Netlify|dev|mcp|https://netlify-mcp.netlify.app/mcp|Sites and deploys
cloudflare|Cloudflare|dev|rest|https://api.cloudflare.com/client/v4;bearer|DNS, domains, pages
godaddy|GoDaddy|dev|rest|https://api.godaddy.com/v1;header:Authorization:sso-key |Domains and DNS
namecheap|Namecheap|dev|bridge||Domains and DNS (IP-allowlisted API)
supabase|Supabase|dev|mcp|https://mcp.supabase.com/mcp|Databases, auth, storage
firebase|Firebase|dev|bridge||Databases and auth (Google service accounts)
aws|Amazon Web Services|dev|bridge||Cloud resources (signed requests)
google_cloud|Google Cloud|dev|bridge||Cloud resources (service accounts)
digitalocean|DigitalOcean|dev|rest|https://api.digitalocean.com/v2;bearer|Servers, apps, databases
sentry|Sentry|dev|mcp|https://mcp.sentry.dev/mcp|Errors and performance
datadog|Datadog|dev|rest|https://api.datadoghq.com/api;header:DD-API-KEY|Monitors and metrics
uptime_robot|UptimeRobot|dev|rest|https://api.uptimerobot.com/v2;query:api_key|Uptime monitors
better_stack|Better Stack|dev|rest|https://uptime.betterstack.com/api/v2;bearer|Uptime, incidents, logs
postman|Postman|dev|rest|https://api.getpostman.com;header:X-Api-Key|API collections
retool|Retool|dev|bridge||Internal apps
dropbox_sign|Dropbox Sign|contracts|rest|https://api.hellosign.com/v3;basic|Signature requests
zoho_sign|Zoho Sign|contracts|rest|https://sign.zoho.com/api/v1;header:Authorization:Zoho-oauthtoken |Signature requests
adobe_sign|Adobe Acrobat Sign|contracts|rest|https://api.na1.adobesign.com/api/rest/v6;bearer|Agreements and signatures
ironclad|Ironclad|contracts|rest|https://ironcladapp.com/public/api/v1;bearer|Contracts and workflows
juro|Juro|contracts|rest|https://api.juro.com/v3;header:x-api-key|Contracts
clio|Clio|contracts|rest|https://app.clio.com/api/v4;bearer|Matters, contacts, bills (law firms)
adobe_creative_cloud|Adobe Creative Cloud|design|bridge||Files and libraries
acuity|Acuity Scheduling|scheduling|rest|https://acuityscheduling.com/api/v1;basic_user|Appointments
simplybook|SimplyBook.me|scheduling|bridge||Appointments
setmore|Setmore|scheduling|bridge||Appointments
doodle|Doodle|scheduling|bridge||Polls and bookings
zapier|Zapier (8,000+ apps)|automation|mcp||Every app you've connected in Zapier, through your own Zapier MCP address
make|Make|automation|rest|https://{zone}.make.com/api/v2;header:Authorization:Token |Scenarios and runs
pipedream|Pipedream (2,800+ apps)|automation|mcp||Every app connected in Pipedream, through your own MCP address
n8n|n8n|automation|rest|https://{server}/api/v1;header:X-N8N-API-KEY|Workflows and runs (self-hosted or cloud)
ifttt|IFTTT|automation|bridge||Applets
perplexity|Perplexity|ai|rest|https://api.perplexity.ai;bearer|Web research answers
elevenlabs|ElevenLabs|ai|rest|https://api.elevenlabs.io/v1;header:xi-api-key|Voices and speech
huggingface|Hugging Face|ai|mcp|https://huggingface.co/mcp|Models, datasets, spaces
pcloud|pCloud|files|bridge||Files
egnyte|Egnyte|files|rest|https://{domain}.egnyte.com/pubapi/v1;bearer|Files and folders
backblaze|Backblaze B2|files|bridge||File storage (signed requests)
travelperk|TravelPerk|travel|rest|https://api.travelperk.com;header:Authorization:ApiKey |Trips and invoices
navan|Navan|travel|bridge||Trips and expenses
"""

# Existing apps: their makers' MCP servers, and their API address for the generic request tool.
ENRICH: dict[str, dict[str, object]] = {
    "notion": {"mcp_url": "https://mcp.notion.com/mcp", "api": {"base": "https://api.notion.com/v1"}},
    "linear": {"mcp_url": "https://mcp.linear.app/mcp", "api": {"base": "https://api.linear.app"}},
    "jira": {"mcp_url": "https://mcp.atlassian.com/v1/mcp"},
    "confluence": {"mcp_url": "https://mcp.atlassian.com/v1/mcp"},
    "asana": {"mcp_url": "https://mcp.asana.com/v2/mcp", "api": {"base": "https://app.asana.com/api/1.0"}},
    "hubspot": {"mcp_url": "https://mcp.hubspot.com/", "api": {"base": "https://api.hubapi.com"}},
    "intercom": {"mcp_url": "https://mcp.intercom.com/mcp", "api": {"base": "https://api.intercom.io"}},
    "monday": {"mcp_url": "https://mcp.monday.com/mcp", "api": {"base": "https://api.monday.com/v2"}},
    "webflow": {"mcp_url": "https://mcp.webflow.com/mcp", "api": {"base": "https://api.webflow.com/v2"}},
    "canva": {"mcp_url": "https://mcp.canva.com/mcp", "api": {"base": "https://api.canva.com/rest/v1"}},
    "box": {"mcp_url": "https://mcp.box.com", "api": {"base": "https://api.box.com/2.0"}},
    "github": {"mcp_url": "https://api.githubcopilot.com/mcp/", "api": {"base": "https://api.github.com"}},
    "figma": {"mcp_url": "https://mcp.figma.com/mcp", "api": {"base": "https://api.figma.com/v1"}},
    "close": {"mcp_url": "https://mcp.close.com/mcp", "api": {"base": "https://api.close.com/api/v1", "auth": "basic"}},
    "google_drive": {"api": {"base": "https://www.googleapis.com/drive/v3"}},
    "google_docs": {"api": {"base": "https://docs.googleapis.com/v1"}},
    "google_sheets": {"api": {"base": "https://sheets.googleapis.com/v4"}},
    "gmail": {"api": {"base": "https://gmail.googleapis.com/gmail/v1"}},
    "google_analytics": {"api": {"base": "https://analyticsdata.googleapis.com/v1beta"}},
    "google_search_console": {"api": {"base": "https://searchconsole.googleapis.com"}},
    "google_forms": {"api": {"base": "https://forms.googleapis.com/v1"}},
    "onedrive": {"api": {"base": "https://graph.microsoft.com/v1.0"}},
    "sharepoint": {"api": {"base": "https://graph.microsoft.com/v1.0"}},
    "outlook_mail": {"api": {"base": "https://graph.microsoft.com/v1.0"}},
    "microsoft_teams": {"api": {"base": "https://graph.microsoft.com/v1.0"}},
    "dropbox": {"api": {"base": "https://api.dropboxapi.com/2"}},
    "airtable": {"api": {"base": "https://api.airtable.com/v0"}},
    "slack": {"api": {"base": "https://slack.com/api"}},
    "zoom": {"api": {"base": "https://api.zoom.us/v2"}},
    "calendly": {"api": {"base": "https://api.calendly.com"}},
    "salesforce": {"api": {"base": "{instance_url}/services/data/v62.0"}},
    "pipedrive": {"api": {"base": "https://api.pipedrive.com/v1"}},
    "zoho_crm": {"api": {"base": "{api_domain}/crm/v7"}},
    "clickup": {"api": {"base": "https://api.clickup.com/api/v2"}},
    "todoist": {"api": {"base": "https://api.todoist.com/rest/v2"}},
    "basecamp": {"api": {"base": "https://3.basecampapi.com"}},
    "gitlab": {"api": {"base": "https://gitlab.com/api/v4"}},
    "quickbooks": {"api": {"base": "https://quickbooks.api.intuit.com/v3/company/{company}"}},
    "xero": {"api": {"base": "https://api.xero.com/api.xro/2.0", "headers": {"xero-tenant-id": "{company}"}}},
    "zoho_books": {"api": {"base": "{api_domain}/books/v3", "query": {"organization_id": "{company}"}}},
    "mailchimp": {"api": {"base": "{api_endpoint}/3.0"}},
    "typeform": {"api": {"base": "https://api.typeform.com"}},
    "docusign": {"api": {"base": "{base_uri}/restapi/v2.1/accounts/{account_id}"}},
    "miro": {"api": {"base": "https://api.miro.com/v2"}},
    "helpscout": {"api": {"base": "https://api.helpscout.net/v2"}},
    "cal_com": {"api": {"base": "https://api.cal.com/v2", "auth": "bearer"}},
    "trello": {"api": {"base": "https://api.trello.com/1", "auth": "trello"}},
    "freshbooks": {"api": {"base": "https://api.freshbooks.com", "auth": "bearer"}},
    "paypal": {"api": {"base": "https://api-m.paypal.com", "auth": "basic_user"}},
    "wise": {"api": {"base": "https://api.transferwise.com", "auth": "bearer"}},
    "brevo": {"api": {"base": "https://api.brevo.com/v3", "auth": "header", "auth_name": "api-key"}},
    "kit": {"api": {"base": "https://api.kit.com/v4", "auth": "header", "auth_name": "X-Kit-Api-Key"}},
    "tally": {"api": {"base": "https://api.tally.so", "auth": "bearer"}},
    "jotform": {"api": {"base": "https://api.jotform.com", "auth": "header", "auth_name": "APIKEY"}},
    "pandadoc": {
        "api": {
            "base": "https://api.pandadoc.com/public/v1",
            "auth": "header",
            "auth_name": "Authorization",
            "prefix": "API-Key ",
        }
    },
    "zendesk": {"api": {"base": "https://{subdomain}.zendesk.com/api/v2", "auth": "zendesk"}},
    "freshdesk": {"api": {"base": "https://{domain}/api/v2", "auth": "basic"}},
    "shopify": {
        "api": {
            "base": "https://{shop}/admin/api/2025-10",
            "auth": "header",
            "auth_name": "X-Shopify-Access-Token",
            "secret": "access_token",
        }
    },
    "woocommerce": {"api": {"base": "{url}/wp-json/wc/v3", "auth": "woo"}},
    "wordpress": {"api": {"base": "{url}/wp-json/wp/v2", "auth": "wordpress"}},
}

NEW_CATEGORIES = (
    "sales",
    "meetings",
    "communication",
    "social",
    "advertising",
    "analytics",
    "media",
    "payments",
    "banking",
    "tax",
    "hr",
    "hiring",
    "time",
    "dev",
    "admin",
    "reviews",
    "scheduling",
    "automation",
    "ai",
    "travel",
    "custom",
)


def _auth(spec: str) -> tuple[dict[str, str], tuple[KeyField, ...]]:
    kind, _, rest = spec.partition(":")
    name, _, prefix = rest.partition(":")
    if kind == "basic_user":
        return {"auth": "basic_user"}, (
            KeyField("username", "Username or account id", secret=False),
            KeyField("password", "Password or secret"),
        )
    out = {"auth": kind}
    if name:
        out["auth_name"] = name
    if prefix:  # rows are trimmed, so the space before the key comes back here ("Token token=" takes none)
        out["prefix"] = prefix if prefix.endswith("=") else f"{prefix} "
    return out, (KeyField("api_key", "API key or token"),)


def extend() -> None:
    from dataclasses import replace

    from projectx.spine.apps import catalog

    for line in ROWS.strip().splitlines():
        key, title, category, how, detail, what = (x.strip() for x in line.split("|"))
        if key in catalog.APPS:
            raise ValueError(f"directory: {key} is already in the catalog")
        if how == "mcp":
            catalog.APPS[key] = catalog.App(key, title, category, what, mcp_url=detail or None, mcp_paste=not detail)
        elif how == "rest":
            base, _, auth_spec = detail.partition(";")
            auth, secret_fields = _auth(auth_spec or "bearer")
            placeholders = tuple(
                KeyField(
                    p,
                    p.replace("_", " ").capitalize(),
                    secret=False,
                    hint="Shown in your account's address or settings",
                )
                for p in dict.fromkeys(re.findall(r"\{(\w+)\}", base))
            )
            catalog.APPS[key] = catalog.App(
                key, title, category, what, fields=placeholders + secret_fields, api={"base": base, **auth}
            )
        elif how == "bridge":
            catalog.APPS[key] = catalog.App(key, title, category, what, bridge=True)
        else:
            raise ValueError(f"directory: {key} has an unknown way to connect: {how}")
    for key, extra in ENRICH.items():
        app = catalog.APPS[key]
        api = {**(app.api or {}), **dict(extra.get("api") or {})}  # type: ignore[call-overload]
        catalog.APPS[key] = replace(
            app,
            mcp_url=extra.get("mcp_url") or app.mcp_url,  # type: ignore[arg-type]
            api=api or None,
        )
    catalog.APPS["custom_mcp"] = catalog.App(
        "custom_mcp", "Any MCP server", "custom", "Paste the address of any MCP server; its tools become the AI's tools"
    )
    catalog.APPS["custom_api"] = catalog.App(
        "custom_api",
        "Any API",
        "custom",
        "Paste an OpenAPI or Swagger description and a key; every operation becomes a tool",
    )
    catalog.CATEGORIES = (*catalog.CATEGORIES, *[c for c in NEW_CATEGORIES if c not in catalog.CATEGORIES])
