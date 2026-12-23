# Architecture

Podium is a judging platform for Kiwihacks hackathons. Attendees select an official event and submit projects; judges score every project, and attendees rank the finalists.

## Stack

- **Frontend:** SvelteKit (Svelte 5), Tailwind, DaisyUI
- **Backend:** FastAPI, SQLModel (async PostgreSQL)
- **Auth:** Magic link email via Loops API
- **Cache:** Redis (optional — leaderboards cached 30s, repo existence checks 10m, plus shared rate-limit counters; app works without it, with limits falling back to per-worker)
- **CAPTCHA:** Cloudflare Turnstile on unauthenticated endpoints
- **Monitoring:** Sentry

## Data Model

Core entities:

- **User** — email, display_name, first_name, is_superadmin, is_admin
- **Event** — name, slug, theme, phase, judging_open, voting_open, judge_code, feature_flags_csv, repo_validation, demo_validation, require_address, checklist, max_team_size
- **Project** — name, repo, image_url, demo, owner_id, event_id, points, is_finalist, is_draft, station, validation_status, validation_message
- **Vote** — voter_id, project_id, event_id, rank (unique on voter+project, and on voter+event+rank)
- **JudgeScore** — judge_id, project_id, event_id, originality/technicality/theme/usability (unique on judge+project)
- **JudgeCode** — event_id, code (unique), redeemed_at, redeemed_by_id, issued_for_id — single-use codes for printed cards

M2M relationships via junction tables:
- `event_attendees` — User ↔ Event
- `event_judges` — User ↔ Event (judging access, per event; carries `judge_email` for code-only judges, and the judge's expo route)
- `project_collaborators` — User ↔ Project

## Event Lifecycle

Events move through phases in order: `draft` → `submission` → `judging` → `voting` → `closed`. `hidden` sits outside that run and can be set at any point.

| Phase | What's allowed |
|---|---|
| `hidden` | Kept out of `/events/official`; a direct link still resolves |
| `draft` | Listed publicly, but not yet accepting submissions |
| `submission` | Users can join and submit projects |
| `judging` | Submitted projects locked, latecomers still allowed; judges are scoring |
| `voting` | Finalists picked; attendees are ranking |
| `closed` | Leaderboard visible |

The phase controls visibility and the leaderboard, and tells everyone where the event is up to. It does **not** gate the two rounds — those are separate booleans on the event, `judging_open` and `voting_open`, flipped independently from the admin panel's Rounds switches (`PATCH /events/admin/{id}`). Judges can still be scoring while attendees vote, or either round can run on its own.

The phase is changed by the event owner via the admin panel UI or `PATCH /events/admin/{id}`.

Once judging starts (the phase reaches `judging`, or `judging_open` is on), submitted projects are locked: owners can't edit or delete them. Latecomers can still create a project or ship a draft, which then locks too. To let a team fix something, close the judging round and move the event back to `submission`.

## Project Drafts

A project saved as a draft only needs a name. It gets a join code straight away so the team can form, but stays out of the showcase, judging, voting, finalists and ballot sizing until the owner ships it (`PUT /projects/{id}` with `is_draft: false`). Shipping is one-way, and is when the demo requirement kicks in. The home screen's "Start a team" makes a draft from just a team name and an optional repo. A draft's repo, if it has one, is checked in the background like a shipped one (private or mistyped links show as a warning on the card), but demos are never checked on a draft.

Joining a team by code also joins the event, under the same active-series rule as `POST /events/{id}/attend` (`attendance_blocker` in `podium/teams.py`), after the team-full and lock checks pass. An invite opened while signed out goes to `/login?redirect=...`; the redirect is kept in `sessionStorage` across SSO, and only paths on this site are accepted.

**Ruru feed.** `GET /api/v1/events/{id or slug}/projects` returns every team (drafts too) as `id`, `name` and `repo_url`, with `Authorization: Bearer` compared to `PODIUM_RURU_TOKEN` in constant time. No names, emails or join codes, and no AI results: those stay in Ruru. Unset token means 404.

## Event Series

Events are grouped into a **series** — a flagship event plus its satellites (e.g., "Scrapyard 2025"). Superadmins create series and pick the current one on `/superadmin` (the `event_series` table); until one is made current, `ACTIVE_EVENT_SERIES` in backend config is the fallback. Events join a series by carrying its slug in `feature_flags_csv`, and events in the current series appear in the event selector.

Key rules:
- **One event per user per series** — backend enforces; selecting a new event auto-switches
- **Events are admin-created** — users select from a list, never create events
- **All official events are equal** — no UI distinction between flagship and satellites
- **Past series are read-only** — users can view but not edit old projects
- **Past events** — organisers flip "Past event" in the admin panel to move an event off the main lists and onto `/past-events`, grouped by series

## Submission Rules

Organisers can set two optional rules from the admin panel's Submission rules card. `checklist` (one item per line) must be ticked off before a project is submitted or a draft is shipped; the API only checks `checklist_confirmed`, and doesn't store it. `max_team_size` caps a team, owner included, when someone uses a join code. Nobody can join a submitted team once judging starts.

The Attendees card shows how many people are on a team that has submitted, and who still needs chasing.

## AI Declaration

Events can require an AI declaration (`require_ai_declaration`). Every project must then say how AI was used and whether AI wrote less than 30% of its code (`AI_CODE_LIMIT_PERCENT`). Projects over the limit are still accepted, but flagged to judges and organisers.

## Validation System

Validation has two independent layers:

**1. Frontend (instant, non-blocking warnings)** — `frontend/src/lib/validation.ts`
Shows a warning as the user types. Only implemented for `github`, `git` and `itch`; setting either field to `none` or `custom` shows no frontend warning at all. There is no frontend equivalent for custom validators.

**2. Backend (background, async)** — `backend/podium/validators/`
Runs after every project create/update; never blocks submission. Results appear as badges (`pending → valid | warning`).

Validation strategy is configured per-event via `repo_validation` and `demo_validation`:

| Setting | Frontend warning | Backend check |
|---|---|---|
| `github` | Warns only if the URL isn't shaped like a repo at all | Existence check against GitHub, GitLab, Codeberg or Bitbucket; any other host is accepted unchecked |
| `git` | Host must be a known forge or contain `git`, path must look like a repo | Shape check only, no network call |
| `itch` | Regex check for valid itch.io URL | Scrapes itch.io for `.game_frame` (browser-playable) |
| `custom` | None | Calls the named module from `validators/custom/REGISTRY` |
| `none` | None | Skipped |

**Adding a custom backend validator:**
1. Create `backend/podium/validators/custom/<name>.py` implementing `validate_repo(url)` and/or `validate_demo(url)`, each returning `ValidationResult`.
2. Register it in `validators/custom/__init__.py`: `REGISTRY["<name>"] = <module>`.
3. Set the event's `custom_validator` field to `"<name>"` and set `repo_validation` and/or `demo_validation` to `"custom"`.

Events can also set `require_address: true` to enforce that users have a shipping address on file before submitting — this is a hard block at the API level.

## Project Images

Thumbnails are uploaded to `POST /projects/image-upload` and served by the backend
from `PODIUM_UPLOADS_DIR` — there is no CDN, so every showcase view pulls them off
the VPS. Uploads are capped at 8MB, then downscaled to 1200px on the long edge and
re-encoded, keeping the original only if the re-encode came out larger. EXIF
rotation is applied to stills before resizing (and the tag dropped with it, so
phone GPS data is not published); animated GIFs keep every frame.

## User Flow

```
Sign in → Select event → (Address check) → Submit project → Validation → Vote
```

1. User signs in via magic link
2. Selects from available official events (`GET /events/official`)
3. If `require_address` is set, must provide shipping address first
4. Creates or joins a project (join codes allow collaborators)
5. Background validation runs; badge appears on project card
6. Can vote on other projects

## Judging and Voting

Results come out of two rounds.

**Judges.** Judging access is scoped to one event, held in the `event_judges` link table — judging one event grants nothing on another. Two ways in: the organizer adds someone by email from the admin panel's Judges card (`POST /events/admin/{id}/add-judge`), or they hand out a 6-digit code which the judge redeems at `/judge` (`POST /judging/redeem`) along with their name and email.

Two kinds of code exist. The event's own `judge_code` (`POST /events/admin/{id}/judge-code`) is shared and unlimited. Printed cards instead carry single-use codes from the `judge_codes` table (`POST /events/admin/{id}/judge-cards` to mint, `/events/{slug}/judge-codes` to print), each burned by the first judge to redeem it so a card maps to one judge; `POST /events/admin/{id}/judges/{user_id}/card` issues a replacement for someone locked out.

A code-only judge's login identity is a hash of their email in the unroutable `@judge.invalid` namespace, never the address itself — otherwise a 6-digit code would mint a session for any real account whose email someone could guess. The address they gave is kept on `event_judges.judge_email` for the organizer. Because identity comes from the email rather than the card, a replacement card returns them to their existing scores. Superadmins bypass the check, as everywhere else. A user's judged events come back on `/users/current` as `judge_event_ids`.

**Round 1 — judges.** While `judging_open` is on, that event's judges score every project 1-10 on four criteria: originality, technicality, theme, and usability (max 40). One score row per judge per project; re-scoring replaces it. Judges can't score a project they own or collaborate on. Standings are the mean judge total, ranked at `GET /judging/{event_id}/results`.

**Expo stations.** Optional. The organizer's Expo stations card numbers every submitted project (`POST /events/admin/{id}/stations`); moving one onto a taken number swaps the two. Teams see their number on `/projects` and can open it full-screen as a table sign, since venues often have no printer. `/events/{slug}/stations` lists them all and can print signs; adding `?projector` shows every team on one full screen. `GET /judging/{event_id}/projects` then returns projects in the order that judge should walk: every station, looping round from their own start. Starts are spread evenly by default. A route is just a start and a direction on `event_judges`, so judges going round together (same `route_group`) are kept on the same one but still score separately. Projects shipped late take the next number, and judges who join late start in the widest gap. The route logic is in `podium/stations.py`.

**Locking finalists.** The organizer calls `POST /events/admin/{event_id}/finalists`, which marks the top `FINALIST_COUNT` (5) projects by mean judge score as finalists, ties broken by how many judges scored them. Re-running it recomputes the whole set, but it is refused once the first vote is cast — otherwise votes could be left on projects that are no longer finalists.

**Round 2 — attendees.** While `voting_open` is on, attendees rank the finalists: the ballot is an ordered list, so `projects[0]` is their first choice. A first choice is worth 3 points, a second 2, a third 1 (`RANK_POINTS`). Attendees get `min(3, finalist_count)` picks once finalists exist; before that, ballot size still scales with project count (1 under 4 projects, 2 under 20, else 3). Users can't vote for their own or collaborated projects, and non-finalists are rejected.

A project's `points` is the weighted sum of the ballots it appears on — judge scores decide who reaches the ballot, not the final order.

## Key Directories

Backend (`backend/podium/`):
- `main.py` — FastAPI app, lifespan (Redis init/close)
- `config.py` — Dynaconf settings (all env vars with `PODIUM_` prefix)
- `constants.py` — Shared types: `EventPhase`, `RepoValidation`, `DemoValidation`, `BAD_AUTH`, etc.
- `limiter.py` — slowapi rate limiter (user-email based)
- `db/postgres/` — SQLModel models and database session helpers
- `routers/` — API endpoints (`auth`, `users`, `events`, `projects`, `admin`, `superadmin`)
- `validators/` — Project URL validation: `github.py`, `itch.py`, `custom/` (event-specific); input validation: `email.py`, `turnstile.py`
- `cache/` — Redis helpers (`cache_get`, `cache_set`, `cache_delete`) with graceful no-op fallback

Frontend (`frontend/src/`):
- `hooks.client.ts` — Client init, auth validation
- `lib/client/` — Generated OpenAPI client (run `bun run openapi-ts` to regenerate)
- `lib/forms/` — Reusable form components (Button, Input, Label, Textarea, FileDropZone)
- `lib/logos/` — Event logo components (CampfireFlagship, CampfireSat)
- `lib/user.svelte.ts` — User state
- `lib/validation.ts` — Project validation
- `routes/` — SvelteKit pages

## Admin Tools

- `backend/scripts/manage.py` — TUI: create events, manage attendees, toggle superadmin, delete users/events
- `/superadmin` — Web UI (requires `is_superadmin`): list/create/delete events, edit owner and validation settings, list users
- `PATCH /events/admin/{id}` — API: update any event field (owners and superadmins)
- NocoDB — spreadsheet UI for the database (see nocodb.md)

Superadmin status (`is_superadmin`) is toggled via the TUI Users tab — there is no API for it.
