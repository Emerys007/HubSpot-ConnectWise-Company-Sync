# HubSpot → ConnectWise company sync

> **Hosted edition:** For a hosted two-way ConnectWise PSA and HubSpot sync (Free up to 25 ConnectWise companies, covering companies, contacts, tickets, opportunities, and Agreement MRR/ARR), see **[PSA Bridge for HubSpot](https://app-sync.com/connectwise-bridge)**.

A small, review-first integration for reconciling HubSpot companies with ConnectWise PSA companies. It reads both systems, matches a company only when the normalized domain is unique on each side, and writes a JSON plan before touching ConnectWise. Missing domains, duplicate domains, and companies with no match stay in a review queue.

The current slice updates the ConnectWise company name and phone number for existing matches. It does not rewrite the website used as the match key, create companies, delete records, or sync contacts. The project is under active development; live tenant behavior has not been verified yet.

## Try it locally

Python 3.10 or newer, with no runtime dependencies:

```sh
python3 -m h2cw plan --hubspot-json examples/hubspot.json --connectwise-json examples/connectwise.json --output plans/example.json
python3 -m unittest discover -s tests -v
```

Open `plans/example.json` to see the proposed updates and the decisions left for review. Plans and audit files are ignored by Git because they can contain customer details.

## Use tenant credentials

Set these variables in your shell or a local secrets manager; never commit them:

| Variable | Purpose |
| --- | --- |
| `HUBSPOT_TOKEN` | HubSpot private app or OAuth access token with company read access |
| `CW_BASE_URL` | ConnectWise PSA REST root, ending in `/v4_6_release/apis/3.0` |
| `CW_COMPANY` | ConnectWise company code |
| `CW_PUBLIC_KEY`, `CW_PRIVATE_KEY` | API member keys |
| `CW_CLIENT_ID` | ConnectWise registered client ID |

```sh
python3 -m h2cw plan --output plans/live.json
# Review every change and every review item in plans/live.json.
python3 -m h2cw apply plans/live.json --commit --audit audit/live.jsonl
```

`apply` refuses fixture plans, checks every target against the values seen during planning before the first write, and records each completed or failed write in the audit log. A mid-run API failure can leave earlier changes committed; consult the audit log and make a new plan before retrying. Never run `apply` against production without inspecting the plan.

## Design notes

- HubSpot uses cursor pagination; ConnectWise uses numbered pages. A repeated HubSpot cursor and malformed pages fail closed.
- HTTP 429 and selected server errors get bounded retries. Authorization failures do not retry.
- Blank source values do not erase ConnectWise fields. A website domain is only a matching clue, so duplicate domains always require review.
- The plan records old and proposed values. On apply, a changed ConnectWise value blocks the run.

API references: [HubSpot CRM companies](https://developers.hubspot.com/docs/api-reference/crm-companies-v3/guide), [ConnectWise developer network](https://developer.connectwise.com/Products/ConnectWise_PSA/REST).
