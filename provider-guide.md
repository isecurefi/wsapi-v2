## Maventa and MobilePay

Use the existing File Exchange API to read received-invoice details from Maventa
and funds/fees reports from MobilePay. These routes are available at
`https://ws-api.isecure.fi/v2`. They do not send invoices, initiate payments or delete
provider files.

### Provider setup is not bank certificate enrollment

| | Bank WebServices enrollment | Maventa / MobilePay connection |
| --- | --- | --- |
| What you supply | Bank-issued enrollment information | Existing provider API credentials and authorized company/ledger scope |
| Recommended endpoint | `POST /certs/{Bank}` | `PUT /providers/{provider}/connection` |
| What is stored | Bank certificate and private key | Encrypted provider credentials |
| What is issued | Bank certificate | No bank certificate and no new provider credentials |
| Lifecycle | Bank certificate renewal | Replace provider credentials when rotated; DELETE the connection to disable it |

Do not obtain a bank CSR, bank WS user ID or bank activation PIN for these providers.
The provider's credential validity/revocation rules still apply. ISECure does not
perform bank-style automatic certificate renewal for these connections.

### Bring your own provider credentials

ISECure does **not** create partner credentials, supply shared provider keys or
obtain customer authorizations for you. The customer or integrator supplies
credentials they are authorized to use, obtained through the provider's onboarding.
Having an ordinary provider account does not necessarily include API access.

| Provider | Required connection information | Environment |
| --- | --- | --- |
| Maventa | `CompanyUuid`, `UserApiKey`, `VendorApiKey`, `Environment` | `production` on production; `stage` on the ISECure test API |
| MobilePay | `Environment`, accounting `ClientId`, `ClientSecret`, `LedgerTimezone`, `LedgerCutoff`, plus the ledger scope below | `production`, including when accessed through the ISECure test API |

Maventa's `VendorApiKey` is supplied by the integrator under its provider authorization;
it is not an ISECure-issued key. MobilePay requires accounting/reporting credentials,
not an arbitrary payment API key. Keep all credentials out of source control and logs.
See [Maventa API onboarding](https://documentation.maventa.com/) and
[MobilePay Report API](https://developer.vippsmobilepay.com/api/report/) for provider requirements.

Access also requires an active `integration.maventa` or `integration.mobilepay`
entitlement on your ISECure tenant. Reading requires `file-exchange.read`;
configuration changes require `configuration.write` and an authenticated Admin session.
Connection metadata is Admin-only and requires `file-exchange.read`. Downloads require
Data mode. The same email's Admin and Data sign-ins use the same enrolled account
connection. Other accounts, including linked accounts under the same integrator,
do not inherit provider credentials.

### Set up and check the connection

1. Request the provider entitlement from ISECure and obtain your own authorized provider credentials.
2. Sign in as Admin and read `GET /providers/{provider}/connection` to get its current `Version`.
3. Set the complete credential bundle with `PUT /providers/{provider}/connection`.
   Send `If-Match` containing the quoted Version and `Idempotency-Key` containing
   a fresh lowercase nonzero UUID. A never-enrolled connection uses the all-zero UUID
   as Version. The server validates provider access before storing encrypted credentials.
4. Check `GET /providers/{provider}/check`. `Ready: true` confirms current access;
   discovery through `ListCerts` alone does not establish readiness.
5. Sign in as Data, select `Bank: "maventa"` or `Bank: "mobilepay"`, list files and
   download using the exact returned `FileType` and `FileReference`.

For the recommended PUT, send a JSON object with these fields directly; there is
no `Code`, `Company` or `WsUserId` wrapper:

**Maventa**

| Field | Value |
| --- | --- |
| `Environment` | `production` for production V2; `stage` for the ISECure test API |
| `CompanyUuid` | UUID of the authorized company in Maventa |
| `UserApiKey` | Authorized Maventa user API key |
| `VendorApiKey` | Integrator-supplied Maventa vendor API key |

**MobilePay**

| Field | Value |
| --- | --- |
| `Environment` | `production` |
| `ClientId`, `ClientSecret` | Authorized accounting/reporting credentials |
| `LedgerId`, `RecipientHandle` | Exact fixed ledger and recipient; omit both only when explicitly choosing AllAccessible |
| `LedgerTimezone`, `LedgerCutoff` | Provider accounting timezone and cutoff, for example `Europe/Helsinki` and `00:00` only if verified for your ledger |
| `DefaultLookbackDays` | Optional completed-day listing window, 1–31; default 7 |

Choose fixed ledger scope unless this account is explicitly authorized for all ledgers.
The detailed scope rules below also apply to compatibility enrollment.

The official TypeScript SDK 6.1.0 provides `getProviderConnection`,
`updateProviderConnection`, `disableProviderConnection`, `checkProviderConnection`,
`listFiles` and `downloadFile`. Use a separate client for each selected provider;
do not mutate a shared client's Bank during concurrent requests.

For existing clients, `POST /certs/{provider}` / `enrollCert` remains supported.
It enrolls provider credentials, **not a bank certificate**. `WsUserId` is the Maventa
company UUID or MobilePay accounting client ID; `Company` is a display name.
`Code` is a JSON **string** containing `SchemaVersion: 1`, `ChangeId`, `ExpectedVersion`,
`Environment` and the complete remaining provider configuration. Use the SDK's
`createProviderEnrollment` builder. Do not send the JSON object directly as Code.
Provider connections have `Certificates: []`; certificate sharing, retirement and
renewal do not apply. Use the provider connection DELETE operation to disable access.

### Data and scope

| FileType | Downloaded content |
| --- | --- |
| `MAVENTA_INVOICE_JSON_V1` | Received invoice details JSON; not original invoice XML or attachments |
| `MOBILEPAY_FUNDS_JSON_V1` | Complete funds report for one ledger date |
| `MOBILEPAY_FEES_JSON_V1` | Complete fees report for one ledger date |

MobilePay enrollment requires either both `LedgerId` and `RecipientHandle`, or
explicit `LedgerScope: "AllAccessible"` with both fixed selectors omitted.
AllAccessible includes future ledger grants on those credentials. Use it only when
this account is authorized to see every accessible ledger; use fixed scope for a
customer who must not see the accounting partner's other customers.

Set `LedgerTimezone` and `LedgerCutoff` to the provider's accounting calendar.
`DefaultLookbackDays` is optional (1–31, default 7 completed ledger dates).
A listing may use a suffix such as `MOBILEPAY_FUNDS_JSON_V1_7D`; download with the
returned canonical type, without that suffix. Omit FileType to list all supported
types; literal `FileType=ALL` is not supported. Omit Status or use `ALL` or `DLD`;
`NEW` is unsupported. `DLD` is a descriptor convention, **not download history**.
Your application tracks what it has processed.

`Content` is Base64-encoded JSON. MobilePay decodes to
`{schemaVersion, ledgerId, ledgerDate, topic, pages}`; preserve all pages and financial
values. Maventa returns invoice details JSON. These are current provider reads,
not immutable archived snapshots. Publication has verified MobilePay production
listing/download; a successful nonempty Maventa invoice download remains to be
qualified with an authorized account containing a received invoice.

### Changes, retries and errors

A PUT replaces this account's entire connection for that provider. DELETE disables
it and retains its revision. Read metadata before the next change, including after
disabling; do not reset a retained Version to the all-zero UUID. Changing the source
or ledger calendar can invalidate previously returned file references.

After an uncertain write, retain the exact body, expected Version and idempotency key.
Do not generate a new key and blindly retry. An identical replay is supported;
HTTP 409 means read current metadata and reconcile the change first.
Credentials are never returned by metadata or readiness responses.

HTTP 401 means authentication failed; 403 means role, account, tenant or entitlement
access is denied; 404 means the connection/file is unavailable; 400 means invalid
input; 413 means the complete result is too large; 503 means provider access or
complete retrieval failed. An error is not an empty result. Never fall back to another
account, provider or environment automatically. Keep response payloads and secrets
out of logs; give support the safe request identifier.
