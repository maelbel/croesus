# Design: household sharing

Status: draft, for review. Tracks #173. Depends on per-user ownership (#97, done).

## Goal

People who share an instance (a couple, a household) each have their own login and their own data,
and can choose which accounts and loans the others see. A **Mine / Household** switch shows either
what you own or everything the household shares.

Out of scope: shared editing, shared Cash flow, Envelopes or Assistant, several households per user,
and households across instances.

## Where we start

- Every user-data table mixes in `Owned` (`app/core/ownership.py`). Routes read rows only through
  `scoped` / `get_owned_or_404`, and another owner's row is reported as 404.
- An instance has exactly one user: `local` with auth off, the `ADMIN_USERNAME` with password login,
  or the configured owner with OIDC only. Nothing creates a second user.
- The OIDC callback maps **every** identity the provider accepts to the configured owner
  (`configured_owner_username`). That is safe with one user and unsafe with several.
- `adopt_single_owner_data` moves all data to the configured owner when the owner owns nothing and
  exactly one other user owns data. With members, that could hand a member's data to a fresh admin.
- Net worth and Insights services take a `user_id` and filter with `Model.user_id == user_id`.
- Amounts are converted to the currency the request asks for (`?currency=`, default
  `REFERENCE_CURRENCY`). Each viewer already picks their own.

With auth off (desktop app, self-hosted without login) there is one user and no way to tell people
apart, so the whole feature is hidden there.

## 1. Members and invites (prerequisite)

### Model

```
users            + oidc_subject  str | null, unique   -- the OIDC `sub` bound to this user
                 + display_name  str | null           -- shown on shared items ("Owned by Alex")

households       id, name, created_at
household_members  household_id FK, user_id FK unique, role ('owner' | 'member'), joined_at
household_invites  id, household_id FK, created_by FK users, token_hash (sha256), expires_at,
                   used_at | null, used_by FK users | null, revoked_at | null
```

A user belongs to at most one household (`user_id` unique on `household_members`). The household is
created lazily, by the first invite a user sends; its creator is its `owner`.

`households`, `household_members` and `household_invites` are **not** `Owned`. They are not
user data, and `_owned_tables()` must not pick them up. Their routes check membership
explicitly.

### Invite flow

1. In Settings › Household, any member (not only the household `owner`) clicks **Invite**.
   `POST /household/invites` returns a link `<app>/join?token=…` once. Only the SHA-256 of the token is stored. The token is 32 random bytes,
   valid 7 days, single use, revocable (`DELETE /household/invites/{id}`).
2. The invitee opens the link. `GET /household/invites/preview?token=…` returns the household name
   and the inviter's display name (or 404 for an unknown, used, expired or revoked token). It is
   rate-limited like `/auth/login`.
3. The invitee joins:
   - **Password login enabled:** `POST /household/join {token, username, password, display_name}`
     creates a user with a hashed password and adds them as `member`. It returns an access token.
     The username must be free (409 otherwise). The password policy is the same minimum length the
     app already enforces for the admin, if any; otherwise 12 characters.
   - **OIDC enabled:** the join page sends the invitee through `/auth/oidc/login?invite=<token>`.
     The invite's id (never its token: the state is signed, not encrypted, and passes through the
     provider) rides in the signed state. The callback checks the invite again, creates the user,
     binds `oidc_subject = sub` and adds the membership.
   - An **existing** user (already logged in) can accept an invite with `POST /household/join/existing
     {token}` if they're in no household yet.
4. Redeeming marks the invite used in the same transaction that adds the member, so a token can't
   be redeemed twice.

### Login changes

- **Password:** unchanged. `/auth/login` already looks up any user by username; members are
  ordinary users with a `password_hash`.
- **OIDC:** the callback resolves the user by `oidc_subject` first.
  - Subject bound to a user: that user.
  - Subject unbound, invite in the state: create the member (above).
  - Subject unbound, no invite: if no household exists and the configured owner has no
    `oidc_subject` yet, bind it (this is the owner's first OIDC login after the upgrade, and keeps
    today's single-user setup working). Otherwise reject with `error=not_invited`. Once a household
    exists, nothing is bound without an invite, so a member's own identity can never take the
    owner's place: the owner signs in with SSO before inviting anyone.

  **Behaviour change (accepted):** today any identity the provider accepts becomes the owner. After this, only
  the first one does, and the others need an invite. The release notes must say so. Someone who
  relied on several provider identities sharing the owner's data would invite them instead.
- `adopt_single_owner_data` must not run on an instance that has ever had a household. Otherwise it
  could move a member's data to a new admin. (A user count can't be the guard: turning login on
  already leaves two users, `local` and the admin, between whom the data has to move.)

### Leaving and removing

- `DELETE /household/members/{user_id}`: the household `owner` removes a member, or a member
  removes themself (leave). The household `owner` can't leave while others remain. They remove
  the others first. When the last member leaves, the household's invites are deleted and the
  household row stays, empty, so the adoption guard above keeps holding.
- Removing a membership deletes only the `household_members` row. The user, their login and all
  their data stay. Shared flags on their accounts stay too, so rejoining later restores the same
  sharing. Since visibility is always computed from the current membership (§2), sharing stops
  in both directions as soon as the row is gone, with no cleanup.
- Deleting users is out of scope.

## 2. Sharing and access

### Model

```
accounts     + shared  bool, default false, not null
liabilities  + shared  bool, default false, not null
```

Migration: add both columns with a `false` server default. Everything existing stays private.

### Who can read what

A user can **read** a row when they own it, or when all of the following hold:

- its root is an Account or Liability with `shared = true`;
- the root's owner and the reader are both in the same household right now.

Rows that hang off a shared root and become readable with it:

| Root      | Readable with it                                                           |
|-----------|-----------------------------------------------------------------------------|
| Account   | Valuation, Asset, InvestmentOperation (and holdings derived from them)       |
| Liability | LiabilityBalance                                                             |

The following hang off an account but are **not** shared:

- import history: `Import`, `OperationImport`, `PositionImport`;
- CSV layouts;
- Cash flow data: `Transaction`, `Recurring`, `Rule`, splits.

The issue keeps Cash flow per person, and import history reveals file names. A shared current
account therefore shows its balance and valuations, not its transactions.

**Writes always require ownership.** Every create, update and delete keeps going through
`get_owned_or_404`. So a shared item is read-only for anyone else, and writing to it returns 404,
exactly like a private one. The UI never offers the write, so the 404 is only a backstop.

### Helpers (`app/core/ownership.py` + new `app/core/household.py`)

```python
def household_user_ids(db, user) -> list[int]
    # [user.id] plus every other member of the user's household; [user.id] if none.

def readable(db, model, user) -> Query
    # model is Account or Liability:
    #   user_id == user.id OR (shared AND user_id IN household_user_ids)

def readable_children(db, model, user) -> Query
    # model hangs off a root (table above): joins to the root and applies the same rule.

def get_readable_or_404(db, model, item_id, user, entity_name)
```

`scoped` stays the default and the only helper write routes use. `readable*` is used only by the read
routes listed in §3. That way a forgotten change keeps data private instead of exposing it. The
existing ownership tests get household twins (see §5).

### Scope

```python
class Scope(str, Enum):
    mine = "mine"
    household = "household"

@dataclass(frozen=True)
class Holdings:  # what a computation runs over
    account_ids: list[int]
    liability_ids: list[int]
```

`holdings_for(db, user, scope)` returns:

- **mine:** the user's own accounts and liabilities, shared or not.
- **household:** the user's own accounts and liabilities, shared or not, plus the shared ones of
  the other members. "Household" therefore includes your own private accounts: it shows the
  household's total *as you know it*. The issue's "Household adds up what's shared" read literally
  would hide your own private accounts from your own household view. **Decided:** own private
  items are included (Household is "my view of the household").

Net worth and Insights services change from `user_id: int` to `Holdings` (their filters become
`Model.account_id.in_(…)` / `Model.id.in_(…)`). This is a mechanical refactor that leaves
behaviour unchanged in `mine` scope, and it lands before any household code.

## 3. API

New `scope: Scope = Scope.mine` query parameter on:

| Endpoint                                   | Household behaviour                                              |
|--------------------------------------------|-------------------------------------------------------------------|
| `GET /dashboard/net-worth`, `/history`      | Totals over `holdings_for(household)`, in the requested currency    |
| `GET /accounts`, `GET /accounts/{id}`       | Adds others' shared accounts, each with `owner` and `read_only`     |
| `GET /accounts/{id}/valuations`, assets, operations, derived holdings | Readable if the account is   |
| `GET /liabilities`, `GET /liabilities/{id}`, balances | Same as accounts                                        |
| `GET /insights`, `GET /insights/benchmark`  | See below                                                         |
| Dashboard widgets' data endpoints           | Follow the dashboard's scope                                       |

Read schemas for Account and Liability gain:

- `shared: bool`;
- `owner: {id, display_name} | null` (null when it's yours);
- `read_only: bool`.

`user_id` itself stays out of responses. Without a household, `scope=household` behaves like
`mine`, not an error, so the frontend needn't special-case it.

New routes (§1): `GET /household` (name, members, pending invites, your role),
`POST /household/invites`, `DELETE /household/invites/{id}`, `GET /household/invites/preview`,
`POST /household/join`, `DELETE /household/members/{user_id}`, `PATCH /household` (rename).
They are hidden (404) when auth is off.

### Currency

Each viewer sees household totals in **their own** currency. The household endpoints take the same
`?currency=` as today and convert every account and liability, whoever owns it, through the
existing FX path. There is no household currency.

### Insights in household scope

| Insight                     | Household? | Why                                                              |
|-----------------------------|------------|------------------------------------------------------------------|
| Concentration               | Yes        | Exposure is about the pooled assets                               |
| Mortgage above return       | Yes        | Compares shared loans with shared returns                         |
| Behind benchmark            | Yes        | Per account, read-only on others' accounts                        |
| Projection                  | Yes        | Uses the viewer's own projection settings over the pooled total   |
| Emergency fund too large    | Mine only  | Needs spending, which is Cash flow and stays per person           |
| Ceilings / wrappers (PEA…)  | Mine only  | Legal ceilings are per person                                      |

In household scope, the Mine-only sections come back absent and the UI says "Switch to Mine to see
this". The viewer's own `InsightsSettings` (benchmark, wrapper choices) always apply. Others'
settings are never read.

The Assistant's tools keep running in `mine` scope. Sharing household data with an AI provider is
a separate decision, not taken here.

## 4. Frontend

- **Settings › Household** (hidden when auth is off):
  - household name, members with role;
  - **Invite** (shows the link once, with copy), pending invites with revoke;
  - **Remove** (owner) / **Leave** (member).
- **`/join?token=…`** page, reachable logged out. It shows the inviter and household from the
  preview, then:
  - a username/password form (password login);
  - a "Continue with <SSO>" button (OIDC);
  - "Join" (already logged in).

  Error states: expired, used, already in a household.
- **Shared toggle** on the account and liability forms and detail pages: "Shared with household".
  It's off by default, and disabled with a hint when you're in no household.
- **Mine / Household switch** in the top bar next to the net worth. Shown only when you're in a
  household. It is persisted per user in local storage and applies to Dashboard, Accounts,
  Liabilities and Insights. Switching refetches, and pages outside that list ignore it.
- **Others' items:** an "Owned by Alex" badge. Edit, delete, import and valuation entry are hidden.
  Item pages open read-only.
- **Cash flow, Envelopes, Assistant and settings** are unchanged and never show the switch.

## 5. Tests

Backend (pytest, two or three users built directly in the DB, plus a member who has left):

- **Private stays private (AC 1):** for every read route touched in §3, another member gets 404 on
  a private account or liability, and doesn't see it in lists or totals in either scope. Writes to
  a *shared* item owned by someone else return 404.
- **Children:** valuations, assets, operations and balances follow their root's visibility. Import
  history, CSV layouts and transactions of a shared account stay invisible to others.
- **Totals (AC 2):**
  - Mine = what you own;
  - Household = Mine plus others' shared items (per the §2 decision);
  - mixed currencies are converted into the requested currency.
- **Removal (AC 3):** after removal, neither side sees the other's shared items. Rejoining
  restores them.
- **Invites:**
  - single use, expiry, revoke;
  - unknown token is 404;
  - username taken is 409;
  - can't join twice;
  - rate limit on preview and join.
- **OIDC:**
  - the first subject binds to the owner;
  - an unbound subject without an invite is rejected;
  - a subject with an invite becomes a member;
  - a bound subject logs in as its user.
- **`adopt_single_owner_data`** doesn't run once there is a second user.
- **Auth off:** the household routes return 404 and `scope=household` equals `mine`.
- A generic test walks every route that uses `readable*`, and fails if a new one appears without a
  household test (same spirit as the existing ownership tests).

Frontend (vitest): the scope store and its persistence, read-only rendering of others' items, the
switch hidden without a household, and the join page states.

## 6. Delivery

The work splits into four issues, merged in this order:

1. **refactor(wealth, insights): services take holdings instead of a user id.** Behaviour
   unchanged.
2. **feat(auth): household members and invite links.** §1, backend and the Settings and join
   pages, without sharing. Members get separate logins.
3. **feat(wealth): shared accounts and loans, household scope.** §2 and §3, backend.
4. **feat(frontend): shared toggle and Mine / Household switch.** §4, the rest.

## Decisions

1. Household includes your own private items (§2, option a).
2. Any member can invite, not only the household `owner`.
3. OIDC stops mapping every provider identity to the owner (§1). This is an accepted behaviour
   change, called out in the release notes.
