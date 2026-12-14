# Design: notifications (weekly summary, overspent envelopes, stale valuations)

Status: accepted; desktop notifications built, e-mail backend built (Decisions 8 to 13), its
Settings card still to come. Tracks #178. Builds on Pulse
(`app/platform/pulse.py`) and household sharing (#205, #206).

## Goal

Croesus only speaks when you open it: Pulse shows what needs attention, but only on screen. Three
notifications reach you when the app is closed:

- a **weekly summary** of your net worth;
- an **overspent envelope** alert;
- a **stale valuation** reminder when an account hasn't been valued for 30, 60 or 90 days (you
  choose).

Each one is switched on or off separately, and all are **off by default**. Nothing is sent
until you switch it on.

Out of scope:
- notifications for other Pulse items (low balance, unpriced holdings, upcoming payments...). The
  design leaves room for them (see 2), but this issue covers only the three above;
- a notification inbox or history page inside the app;
- push notifications to phones, apart from what a channel gives for free (see 1);
- digests in other periods (daily, monthly). The summary is weekly only.

## Where we start

- **Scheduler.** The backend already runs APScheduler's `BackgroundScheduler` (`app/main.py`),
  started in `lifespan` only when the price refresh is on. It has one job, the price refresh, on
  an interval. Nothing is persisted: jobs live in memory and restart with the process.
- **Pulse already detects two of the three.** `budget/pulse.py` reports `envelope_overspent` (spent
  this month > target, linked envelopes only). `wealth/pulse.py` reports `stale_valuation` when an
  account's latest valuation is more than a fixed **45 days** old. Both are computed on every read
  and never stored, and both filter on `user_id`, so they only see what the user **owns**.
- **Hidden apps.** `pulse_items` skips the providers of apps the user has hidden
  (`disabled_app_ids`).
- **Net worth** is `wealth/services/networth.get_current_net_worth(db, holdings)` and
  `get_net_worth_history`. `Holdings` comes from the user and a `Scope` (`mine` or `household`,
  `app/core/household.py`).
- **The Mine / Household choice is front-end only.** `useScopeStore` keeps it in `localStorage`
  (`croesus-scope:<user>`), per browser. The server doesn't know it.
- **Users have no e-mail address.** `User` has `username`, `display_name` and `oidc_subject`. OIDC
  asks for the `email` scope, but the address isn't stored.
- **Per-user settings** exist as small owned tables (`AppPreference`, `DashboardLayout`). There's
  no general "user settings" table.
- **Desktop app.** The backend is a sidecar that runs only while the Tauri window is open (no tray,
  no background service). Auth is off, and everything belongs to the `local` user. The Tauri app
  has no notification plugin.
- **Self-hosted.** One long-running backend, possibly several users and a household.
- **Envelopes are never shared.** Only accounts and loans have `shared` (#205), so an envelope
  alert only ever concerns its owner.

## 1. Channel (Decisions 5 and 8)

Each channel would be one sender behind the same interface (see 2), so the choice decides how much
is built now, not the rest of the design.

| | E-mail | Desktop notifications | Both |
|---|---|---|---|
| Reaches you when | anywhere, any time | only while the desktop app is running | either |
| Desktop app (auth off) | needs an address and SMTP typed in by hand, stored locally | natural fit: Tauri `notification` plugin | |
| Self-hosted (browser) | natural fit | not available: browser notifications need an open tab, or Web Push with a service worker and VAPID keys (out of scope) | |
| Setup | `SMTP_*` settings (`.env.example`, DOC-A-44); an address per user | one Tauri plugin and an OS permission prompt | both |
| New data | a verified e-mail address per user | none | both |
| Weekly summary | arrives on the day | shown at the next launch if the app was closed (see 3) | |
| Amount privacy (see 5) | subject and preview must be amount-free | title and body are both on screen: amounts only on opening the app | |

Recommendation to discuss: **e-mail first** if the self-hosted instance is the main use, because a
desktop notification only works while the app is open. **Desktop first** if the desktop app is the
main use, because it needs no setup and no new personal data. "Both" costs about the sum of the two.

## 2. How it works

### Rules

One module, `app/platform/notifications.py`, beside Pulse. A **rule** is a function of the
database, a user and a date. It returns zero or more **notifications**:

```python
@dataclass(frozen=True)
class Notification:
    key: str          # what it's about, stable: "envelope_overspent:12:2026-12"
    kind: str         # "weekly_summary" | "envelope_overspent" | "stale_valuation"
    params: dict      # like PulseItem.params; the sender words it in the user's language
```

- **Envelope overspent** and **stale valuation** reuse the existing Pulse detection. They don't
  copy it. `stale_valuations` takes a threshold instead of the fixed 45 days. Pulse keeps 45, and
  the rule passes the user's 30/60/90.
- **Weekly summary** calls `get_current_net_worth` and `get_net_worth_history` for the user's
  holdings in the summary's scope (see 4).
- A rule whose app the user has hidden isn't run, as with Pulse.

### Sending once (deduplication)

Pulse items are never stored, but a notification must be sent once, not on every run. A new
owned table records what was sent:

```
notification_log (Owned)
  id, user_id, kind, key, channel, sent_at
  unique (user_id, key, channel)
```

The key decides when the same thing may be sent again:

| Notification | Key | Sent again when |
|---|---|---|
| Weekly summary | `weekly_summary:<ISO year-week>` | next week |
| Envelope overspent | `envelope_overspent:<envelope>:<YYYY-MM>` | next month, if overspent again. Not again in the same month, even if it goes back under and over (Decision 3) |
| Stale valuation | `stale_valuation:<account>:<last valuation date>:<threshold>` | after a new valuation, if it goes stale again. Changing the threshold can send a new one |

The log is pruned of rows older than a year by the job itself.

### The job

One scheduler job, `notifications_job`, run **hourly** (in addition to the price refresh, and
started even when the price refresh is off):

1. For each user with at least one notification on:
2. run the rules that are on, for today in the instance's time zone;
3. drop what's already in the log for that channel;
4. send each new one, and log it only once the sender reports success. A failed send is retried at
   the next run, and logged (`logger.warning`) without its content.

The weekly summary is due once **the user's chosen day and hour has passed** in the current ISO
week (default: Monday 08:00), not only at that exact hour. So a backend that was down, or a desktop
app that was closed, sends it at the next run, once per week.

The overspent alert and the stale reminder are checked on every run, so they go out at most an hour
after the cause appears (or at the next launch on desktop).

## 3. Settings

A new owned table, one row per user, created with every switch off:

```
notification_settings (Owned)
  user_id (unique)
  weekly_summary_enabled      bool  default false
  weekly_summary_day          int   0-6, default 0 (Monday)
  weekly_summary_hour         int   0-23, default 8
  weekly_summary_scope        str   "mine" | "household", default "mine"   (see 4)
  envelope_overspent_enabled  bool  default false
  stale_valuation_enabled     bool  default false
  stale_valuation_days        int   30 | 60 | 90, default 60
  (e-mail channel only, Decisions 9 and 10)
  email                       str | null    the address, once typed
  email_confirmed_at          datetime | null   set when the code is entered; null = nothing sent
  email_language              str   "en" | "fr", the app's language when the address was saved
  email_code_hash             str | null    the pending confirmation code, hashed
  email_code_expires_at       datetime | null
  email_code_attempts         int   wrong tries; the code is wiped at 5
```

API, on the platform beside Pulse (`app/platform/notification_routes.py`), since every app's rules
share these settings:

- `GET /notifications/settings`: the row, or the defaults if none.
- `PUT /notifications/settings`: validates the values (day, hour, 30/60/90, scope `household`
  only when you're in one).
- `POST /notifications/test` (with the channel): sends a sample notification with no real figures, to check the
  channel works. It's never logged.
- E-mail address (Decision 9): `PUT /notifications/email {email, language}` saves the address,
  unconfirmed, and sends a 6-digit code to it (409 without SMTP, 429 when a code went out under a
  minute ago, 502 when it can't be sent, and then nothing is saved); the same confirmed address only
  changes language, with no code (`code_sent: false`). `POST /notifications/email/confirm {code}`
  confirms it (422 with `no_code`, `expired`, `wrong_code` or `too_many_attempts`); `DELETE
  /notifications/email` removes it. Both write endpoints are also limited per IP, like sign-in.
  `GET /notifications/settings` adds `email_available` (SMTP configured), `email`,
  `email_confirmed` and `email_language`, so the e-mail card only shows where it can work.
- `channels` lists the channels that can reach **you**: a sender says so with `available_for`
  (e-mail: once your address is confirmed; desktop: always). A run skips a sender that can't reach
  a user without logging anything, so what's due goes out once it can.

Frontend: a **Notifications** section in Settings, with one card per notification: a switch, its
options (day and hour, threshold) shown only when it's on, and the "Send a test" button. The
switches always work: when no channel can send (none built yet, no SMTP on the server, or
permission denied on desktop), a notice says nothing is sent and that the choices are kept for when
one can. `GET /notifications/settings` lists the channels that can send in `channels`.

## 4. The weekly summary and the household

The issue asks the summary to follow your Mine / Household choice. That choice lives only in the
browser, so the server can't read it when it sends the summary. Options:

- **a. Its own setting** (`weekly_summary_scope`), shown next to the summary's switch, and only when
  you're in a household. Simple, and the choice is explicit for a message you don't see being made.
- **b. Sync the switch to the server**: the scope store saves its choice through the API, and the
  summary uses the last one saved. It "follows" automatically, but the choice is per browser
  today, and two devices could disagree.

**Decided: a**, defaulting to the switch's current value when you first turn the summary on.
If you leave the household, a summary set to `household` falls back to `mine`, as the app does.

The household summary is the same "my view of the household" as on screen: your own accounts,
plus what the other members share (`readable`, household-sharing Decision 1).

Content (body only, see 5): net worth today, its change over the week and since the start of the
month, and the 3 largest moves by account. Shared accounts of other members appear under their
owner's shown name, as on screen.

## 5. Privacy

- **No amounts in a subject or preview.** The subject or title names the kind only: "Your weekly
  summary", "An envelope is overspent: Groceries", "Livret A hasn't been valued for 60 days". In an
  e-mail, the first line of the body (what mail clients show as a preview) is a hidden, amount-free
  preheader. Amounts only appear further down in the body. On desktop, where the whole notification
  is visible, there are no amounts at all, and clicking it opens the page.
- **Stale valuation goes to the owner only.** The rule runs on accounts the user **owns**
  (`Account.user_id == user.id`), never through `readable`, so a member never gets a reminder about
  an account shared with them. This is already how `stale_valuations` filters. It's kept as an
  explicit, tested rule, so nobody "fixes" it to household scope later.
- **Envelope overspent** concerns envelopes you own (envelopes are never shared).
- **The weekly summary** shows only what that user can read in the scope they chose. It's the
  same query as the dashboard, not a new one.
- **Logs** hold the kind and key, never amounts or the e-mail address.
- **E-mail address:** stored per user in `notification_settings`, never sent anywhere but the SMTP
  server, never written to a log, and left out of exports like the rest of the notification
  settings. Removing it deletes it. Nothing goes to an address until its code is confirmed, and
  the code is stored hashed. `SMTP_PASSWORD` goes in `.env`, never in the database.

## 6. Tests

Backend (`pytest`), with a fake sender that records what it would send and a frozen clock:

- Each notification is **sent** when its cause is there and it's on (one test per kind).
- Each notification is **not sent** when it's off (the default), when its cause is gone (envelope
  back under target, account valued again, below the threshold), when it's already in the log, or
  when its app is hidden.
- **Nothing is sent** for a user with no settings row, or whose switches are all off: a run over
  seeded data sends nothing.
- **Weekly summary:** sent once after the chosen day and hour, not before. Not twice in the same
  week. Sent at the next run after a missed slot. Uses `mine` or `household` holdings as set.
  Falls back to `mine` after leaving the household.
- **Stale valuation, shared account:** an account shared by A with B, stale. A is notified, and B
  isn't, even with B's reminder on and in household scope.
- **Thresholds:** 30/60/90 each, at the boundary day (exactly N days is not stale; N+1 is).
- **Amount-free subject and preview:** every kind is rendered with sample data, and the test checks
  that its subject, title and preheader contain no digit-and-currency pattern or the sample
  amounts.
- **Failed send** isn't logged and is retried at the next run.
- **E-mail:** no channel without SMTP configured; nothing sent to an unconfirmed address; the
  confirmation refuses a wrong or expired code, and asking for codes is rate-limited; the subject
  and preheader hold no amount while the body does, in English and French; the test e-mail goes
  out. Tested with a fake SMTP server (`smtplib.SMTP` replaced).
- API: the settings validation (scope `household` refused outside a household, threshold not in
  30/60/90), and one user can't read another's settings.

Frontend (Vitest): the settings section (switches off by default, options shown only when on, the
scope field only in a household, disabled state with no channel).

## 7. Delivery

Proposed split, merged in this order:

1. **feat(platform): notification rules, log and settings.** §2 and §3 backend, with the fake
   sender and all the tests in §6. Nothing can be sent yet.
2. **feat(...): the channels** (Decisions 5 and 8): the Tauri notification plugin and the desktop
   bridge, then the SMTP sender with `.env.example` (Decision 13).
3. **feat(frontend): Notifications settings.**

## Decisions

1. **Weekly summary scope:** its own setting, `weekly_summary_scope` (4a), defaulting to the
   switch's current value when the summary is first turned on, and falling back to `mine` outside a
   household.
2. **Weekly summary slot:** you choose the day and hour, defaulting to Monday 08:00 in the
   instance's time zone.
3. **Overspent envelope:** once per envelope per month.
4. **Stale valuation threshold:** 60 days by default once switched on (30/60/90). Pulse keeps its
   fixed 45 days: changing it is out of scope.
5. **Desktop notifications first.** The backend can't show anything on the desktop, so the desktop
   sender puts each notification in an outbox (`notification_outbox`, kind and amount-free params);
   the desktop app reads it when it starts and every 5 minutes, shows each item with Tauri's
   notification plugin in the app's language, and marks it shown. Unshown items wait 7 days (the
   system blocking notifications, the app closed), shown ones are pruned after 30. Only the desktop
   sidecar registers the sender (`desktop_main.py`), so a self-hosted server still has no channel.
   The system's permission is asked for when a notification is first switched on, never at launch.
6. **The weekly summary on desktop** says which way net worth moved and by what percentage, over
   the week and the month ("up 3.4% this week, down 1% this month"), never an amount. A percentage
   from zero or below is left out.
7. **A desktop app connected to a remote server** gets no desktop notifications for now: the server
   would have to know which users have a desktop app before offering the channel. The outbox doesn't
   stand in the way of adding it later.
8. **E-mail too, on a self-hosted server only**, and only once its admin has configured SMTP. The
   desktop app doesn't offer it: it has desktop notifications, and no server to send from. Sent
   with Python's `smtplib` and `email` (no new dependency), by an `EmailSender`
   (`app/platform/email_notifications.py`) registered at startup when `SMTP_HOST` and `SMTP_FROM`
   are both set; the desktop sidecar blanks `SMTP_HOST`. Configuration (`.env.example` and
   `config.py`, DOC-A-44): `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_SECURITY` (`starttls` |
   `ssl` | `none`, default `starttls`), `SMTP_USERNAME`, `SMTP_PASSWORD` (secret), `SMTP_FROM`.
9. **The address is typed in Settings › Notifications and confirmed with a 6-digit code** sent to
   it, valid for 15 minutes, stored hashed, and wiped after 5 wrong tries. A code needs no public URL, which a confirmation link would. The
   e-mail channel only counts as available (`channels`) once the address is confirmed. Prefilling
   it from the OIDC `email` claim is left for later: it means storing claims at sign-in.
10. **E-mail language:** English or French, taken from the app's language when the address is saved,
    and changeable in the same card. The server has no other way to know it: the language lives in
    the browser. Texts and number formats reuse the PDF report's (`export/report/text.py`).
11. **E-mail content:** a plain-text and a simple HTML part. The subject is an amount-free headline
    in the user's language (the e-mail's own texts, `email_notifications.TEXTS`; `headline()` stays
    English), the preview is a hidden amount-free preheader, and amounts only appear
    further down the body. The footer says where to switch the e-mails off.
12. **No link back to the app:** the server doesn't know its public URL, and a new setting for it
    isn't worth it yet.
13. **Delivery:** the backend (settings, migration, `EmailSender`, templates, address endpoints)
    then the frontend's e-mail card, as two stacked PRs.

## Open questions

None left. Possible follow-ups: prefilling the address from the OIDC `email` claim (Decision 9), a
link back to the app (Decision 12).
