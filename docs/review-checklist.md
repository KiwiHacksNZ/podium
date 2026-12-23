# Review Checklist

Flows to verify after major changes. **Most core flows are covered by e2e tests** (see `frontend/tests/journey.spec.ts`).

## Core Flow (✅ E2E tested)
- [ ] Register for a new account
- [ ] Login using magic link
- [ ] Select an official event from the list ✅
- [ ] Create a project via the wizard ✅
- [ ] View project validation result ✅
- [ ] Edit project if validation fails ✅

## Judging
- [ ] Generate an event judge code, redeem it at `/judge`, land on the judging page
- [ ] Rotating the code invalidates the old one
- [ ] Add a judge by email from the admin panel's Judges card, and remove them
- [ ] A judge for one event gets no access to another event
- [ ] Open the judging round with the admin panel's Rounds switch
- [ ] Print judge cards from the Judges card; each carries a different code
- [ ] A card's code works once — a second redeem is refused
- [ ] "New card" reissues for one judge; redeeming with the same email keeps their scores
- [ ] Score a project on all four criteria; reload and confirm it persisted
- [ ] Tapping Next saves the current score without pressing Save
- [ ] Once every project is scored the grading UI is replaced by the thank-you
- [ ] Non-judge is refused the judging page
- [ ] Assign expo stations; teams see their number and each judge is sent to a different start
- [ ] A team can open its station full-screen as a table sign
- [ ] Projector mode fits every team on one screen without scrolling
- [ ] Table signs print two to a page with nothing else on the sheet
- [ ] Organizer sees judge standings and locks in the top 5 finalists

- [ ] Once judging starts, a team can't edit or delete a submitted project, but a latecomer can still submit

## Submission Rules
- [ ] Set a checklist and team limit; teams can't submit until every item is ticked
- [ ] A full team refuses new members, and so does a submitted team once judging starts
- [ ] The Attendees card lists who hasn't submitted and copies their emails

## Voting (✅ E2E tested)
- [ ] Judging and attendee voting can be open at the same time, and either alone
- [ ] Navigate to event ranking page ✅
- [ ] Only finalists appear on the ballot
- [ ] Picks show 1st / 2nd / 3rd choice labels in order
- [ ] Vote for projects ✅
- [ ] View leaderboard — order reflects weighted 3/2/1 points ✅

## Project Management (✅ E2E tested)
- [ ] Update own project ✅
- [ ] Delete own project ✅

## Collaboration
- [ ] Join existing project via join code
- [ ] Verify collaborator appears on project
- [ ] Start a team with a name only; copy the invite link; a second user joins from it
- [ ] Open an invite link signed out; after signing in (email link and SSO) the join completes
- [ ] A mistyped or private repo on a draft shows a warning on the card; no repo shows nothing
- [ ] Organiser's Project teams card lists teams with no repo
- [ ] `GET /api/v1/events/{id}/projects` needs `PODIUM_RURU_TOKEN` and returns only id, name and repo_url

## Organizer Admin (✅ E2E tested)
- [ ] View admin panel for event ✅
- [ ] Set event phase (draft → submission → judging → voting → closed) ✅
- [ ] View attendees list ✅
- [ ] Remove attendee ✅
