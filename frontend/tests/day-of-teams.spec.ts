/**
 * Day-of teams: invite links that work, a quick "Start a team" screen, repo checks
 * on drafts, the private feed Ruru reads, and organisers seeing who has no repo.
 */

import { request as apiRequest } from '@playwright/test';
import type { APIRequestContext } from '@playwright/test';
import { test, expect } from './fixtures/auth';
import { unique } from './utils/data';
import {
	adminGetAttendees,
	adminPatchEvent,
	attendEvent,
	createProject,
	createTestEvent,
	joinProject,
	setEventPhase
} from './helpers/api';
import {
	createAuthenticatedPage,
	createUserAndGetToken,
	getMagicLinkToken,
	secondaryUserEmail
} from './helpers/users';

const API_URL = process.env.PUBLIC_API_URL || 'http://127.0.0.1:8000';
const RURU_TOKEN = 'test-ruru-token';
// Names an owner but no repository, so the backend rejects it without a network call
const NOT_A_REPO = 'https://github.com/only-owner';
// Hosts we cannot check are accepted as they are, so this needs no network
const SELF_HOSTED = 'https://git.example.com/owner/repo';
const REPO = 'https://github.com/heycastawhat/kiwihacks-podium';

const draftDetails = (eventId: string) => ({
	description: '',
	event_id: eventId,
	image_url: '',
	demo: '',
	is_draft: true
});

async function attendees(api: APIRequestContext, eventId: string) {
	return (await (await adminGetAttendees(api, eventId)).json()) as { email: string }[];
}

async function validationOf(api: APIRequestContext, projectId: string) {
	for (let i = 0; i < 20; i++) {
		const mine = await (await api.get(`${API_URL}/projects/mine`)).json();
		const project = mine.find((p: { id: string }) => p.id === projectId);
		if (project.validation_status !== 'pending') return project;
		await new Promise((r) => setTimeout(r, 500));
	}
	throw new Error('validation never left pending');
}

test.describe('Joining a team by code', () => {
	test('also joins the event, but only inside the active series and with room', async ({
		authedApi
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Invite', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		const team = await createProject(authedApi, {
			...draftDetails(event.id),
			name: 'Team Kea',
			repo: ''
		});
		const emails = ['in', 'out', 'full'].map((n) => secondaryUserEmail('attendee', `${n}-${tag}`));
		const [joiner, outsider, late] = await Promise.all(
			emails.map((email, i) => createUserAndGetToken(email, `Invitee ${i}`))
		);
		try {
			// Never pressed "Join this event", the code is enough
			expect((await joinProject(joiner.authedApi, team.join_code)).ok()).toBe(true);
			expect((await attendees(authedApi, event.id)).map((a) => a.email)).toContain(emails[0]);

			// Outside the active series the old rule stands
			await adminPatchEvent(authedApi, event.id, { feature_flags_csv: 'some-other-series' });
			expect((await joinProject(outsider.authedApi, team.join_code)).status()).toBe(403);
			await adminPatchEvent(authedApi, event.id, { feature_flags_csv: '' });
			expect((await joinProject(outsider.authedApi, team.join_code)).status()).toBe(403);
			expect((await attendees(authedApi, event.id)).map((a) => a.email)).not.toContain(emails[1]);
		} finally {
			for (const user of [joiner, outsider, late]) {
				await user.authedApi.dispose();
				await user.api.dispose();
			}
		}
	});

	test('a full team leaves the person out of the event too', async ({ authedApi }, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Full', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		await adminPatchEvent(authedApi, event.id, { max_team_size: 1 });
		const team = await createProject(authedApi, {
			...draftDetails(event.id),
			name: 'Solo',
			repo: ''
		});
		const email = secondaryUserEmail('attendee', `late-${tag}`);
		const late = await createUserAndGetToken(email, 'Too Late');
		try {
			expect((await joinProject(late.authedApi, team.join_code)).status()).toBe(400);
			expect((await attendees(authedApi, event.id)).map((a) => a.email)).not.toContain(email);
		} finally {
			await late.authedApi.dispose();
			await late.api.dispose();
		}
	});

	test('an invite opened signed out survives sign-in by email link and by SSO', async ({
		authedApi,
		browser,
		baseURL
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Signed out', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		const team = await createProject(authedApi, {
			...draftDetails(event.id),
			name: 'Team Tui',
			repo: ''
		});
		const invite = `/projects/join?join_code=${team.join_code}`;

		for (const route of ['email', 'sso'] as const) {
			const email = secondaryUserEmail('attendee', `${route}-${tag}`);
			const user = await createUserAndGetToken(email, `Signed Out ${route}`);
			const context = await browser.newContext({ baseURL });
			try {
				const page = await context.newPage();
				await page.goto(invite);
				await expect(page).toHaveURL(/\/login\?redirect=/);
				expect(new URL(page.url()).searchParams.get('redirect')).toBe(invite);

				const token = await getMagicLinkToken(user.api, email);
				// The emailed link carries the redirect; the SSO callback only carries the token
				await page.goto(
					route === 'email'
						? `/login#token=${token}&redirect=${encodeURIComponent(invite)}`
						: `/login#token=${token}`
				);
				await expect(page).toHaveURL(/\/projects$/, { timeout: 20000 });
				await expect(page.getByRole('heading', { name: 'Team Tui' })).toBeVisible();
				expect((await attendees(authedApi, event.id)).map((a) => a.email)).toContain(email);
			} finally {
				await context.close();
				await user.authedApi.dispose();
				await user.api.dispose();
			}
		}
	});

	test('a redirect to another site is ignored after sign-in', async ({ browser, baseURL }, testInfo) => {
		const email = secondaryUserEmail('attendee', `open-${Date.now()}-w${testInfo.workerIndex}`);
		const user = await createUserAndGetToken(email, 'Open Redirect');
		const context = await browser.newContext({ baseURL });
		try {
			const page = await context.newPage();
			const token = await getMagicLinkToken(user.api, email);
			await page.goto(`/login#token=${token}&redirect=${encodeURIComponent('//evil.example/x')}`);
			await expect(page).toHaveURL(new RegExp(`^${baseURL}/?$`), { timeout: 20000 });
		} finally {
			await context.close();
			await user.authedApi.dispose();
			await user.api.dispose();
		}
	});
});

test.describe('Start a team', () => {
	test('a team starts with a name only, and a teammate joins from the invite link', async ({
		authedApi,
		browser,
		baseURL
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Start team', testInfo) });
		await setEventPhase(authedApi, event.id, 'submission');
		const leadEmail = secondaryUserEmail('attendee', `lead-${tag}`);
		const mateEmail = secondaryUserEmail('attendee', `mate-${tag}`);
		const lead = await createUserAndGetToken(leadEmail, 'Team Lead');
		const mate = await createUserAndGetToken(mateEmail, 'Team Mate');
		await attendEvent(lead.authedApi, event.id);
		const page = await createAuthenticatedPage(browser, lead.token, baseURL!);
		const matePage = await createAuthenticatedPage(browser, mate.token, baseURL!);
		try {
			// A phone-sized screen is what people have on the day
			await page.setViewportSize({ width: 390, height: 844 });
			await page.goto('/#team');
			await page.getByLabel('Team name').fill('Team Kea');
			await page.getByRole('button', { name: 'Start team' }).click();
			await expect(page.getByRole('heading', { name: 'Team Kea' })).toBeVisible({ timeout: 15000 });
			await expect(page.getByRole('button', { name: 'Copy invite link' })).toBeVisible();
			await expect(page.getByText('No repo linked yet.')).toBeVisible();
			await expect(page.getByRole('button', { name: 'Add repo' })).toBeVisible();
			await expect(page.getByRole('button', { name: 'Finish & ship' })).toBeVisible();

			const mine = await (await lead.authedApi.get(`${API_URL}/projects/mine`)).json();
			const team = mine.find((p: { name: string }) => p.name === 'Team Kea');
			expect(team.is_draft).toBe(true);
			expect(team.team_name).toBe('Team Kea');
			expect(team.repo).toBe('');
			// Nothing to check yet, so nothing to warn about
			expect(team.validation_status).toBe('valid');

			await matePage.goto(`/projects/join?join_code=${team.join_code}`);
			await expect(matePage).toHaveURL(/\/projects$/, { timeout: 20000 });
			await expect(matePage.getByRole('heading', { name: 'Team Kea' })).toBeVisible();
			await page.goto('/projects');
			await expect(page.getByText('Team Mate', { exact: true })).toBeVisible();
			expect((await attendees(authedApi, event.id)).map((a) => a.email)).toContain(mateEmail);
		} finally {
			await page.context().close();
			await matePage.context().close();
			for (const user of [lead, mate]) {
				await user.authedApi.dispose();
				await user.api.dispose();
			}
		}
	});

	test('a mistyped repo is flagged on the draft, and no repo stays quiet', async ({
		authedApi,
		browser,
		baseURL
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Draft repo', testInfo) });
		await setEventPhase(authedApi, event.id, 'submission');
		// Test events switch validation off; turn the checks on. The itch rule would
		// complain about these drafts if demos were checked, and they must not be.
		await adminPatchEvent(authedApi, event.id, {
			repo_validation: 'github',
			demo_validation: 'itch'
		});
		const owner = await createUserAndGetToken(secondaryUserEmail('attendee', `own-${tag}`), 'Repo Owner');
		await attendEvent(owner.authedApi, event.id);
		const page = await createAuthenticatedPage(browser, owner.token, baseURL!);
		try {
			const quiet = await createProject(owner.authedApi, {
				...draftDetails(event.id),
				name: 'No repo yet',
				repo: '',
				demo: 'not a demo link'
			});
			expect((await validationOf(owner.authedApi, quiet.id)).validation_message).toBe('');

			const bad = await createProject(owner.authedApi, {
				...draftDetails(event.id),
				name: 'Bad link',
				repo: NOT_A_REPO
			});
			const checked = await validationOf(owner.authedApi, bad.id);
			expect(checked.validation_status).toBe('warning');
			expect(checked.validation_message).toContain("doesn't point at a repository");
			expect(checked.validation_message).not.toMatch(/itch/i);

			await page.goto('/projects');
			const card = page.locator('article').filter({ hasText: 'Bad link' });
			await expect(card.getByTestId('draft-repo-warning')).toBeVisible();
			await expect(
				page.locator('article').filter({ hasText: 'No repo yet' }).getByTestId('draft-repo-warning')
			).toHaveCount(0);

			// Fixing the link clears it
			const fixed = await owner.authedApi.put(`${API_URL}/projects/${bad.id}`, {
				data: { repo: SELF_HOSTED }
			});
			expect(fixed.ok()).toBe(true);
			expect((await validationOf(owner.authedApi, bad.id)).validation_status).toBe('valid');
		} finally {
			await page.context().close();
			await owner.authedApi.dispose();
			await owner.api.dispose();
		}
	});
});

test.describe('Repo feed for Ruru', () => {
	test('is private, includes drafts, and carries nothing personal', async ({
		authedApi
	}, testInfo) => {
		const event = await createTestEvent(authedApi, { name: unique('Feed', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		const draft = await createProject(authedApi, {
			...draftDetails(event.id),
			name: 'Draft Team',
			repo: ''
		});
		const shipped = await createProject(authedApi, {
			description: '',
			event_id: event.id,
			image_url: '',
			demo: 'https://example.com',
			name: 'Shipped Team',
			repo: REPO
		});

		const anon = await apiRequest.newContext({ baseURL: API_URL });
		const path = (id: string) => `/api/v1/events/${id}/projects`;
		const bearer = (token: string) => ({ headers: { Authorization: `Bearer ${token}` } });
		try {
			expect((await anon.get(path(event.id))).status()).toBe(401);
			expect((await anon.get(path(event.id), bearer('wrong'))).status()).toBe(401);
			expect((await anon.get(path('does-not-exist'), bearer(RURU_TOKEN))).status()).toBe(404);
			expect((await anon.get(path(BAD_ID), bearer(RURU_TOKEN))).status()).toBe(404);

			for (const key of [event.id, event.slug]) {
				const response = await anon.get(path(key), bearer(RURU_TOKEN));
				expect(response.status()).toBe(200);
				const body = await response.json();
				expect(Object.keys(body).sort()).toEqual(['projects', 'synced_at']);
				expect(Number.isNaN(Date.parse(body.synced_at))).toBe(false);
				// Exact keys, so nobody adds names, emails or join codes by accident
				for (const project of body.projects) {
					expect(Object.keys(project).sort()).toEqual(['id', 'name', 'repo_url']);
				}
				const byName = Object.fromEntries(body.projects.map((p: { name: string }) => [p.name, p]));
				expect(byName['Draft Team']).toEqual({ id: draft.id, name: 'Draft Team', repo_url: null });
				expect(byName['Shipped Team']).toEqual({
					id: shipped.id,
					name: 'Shipped Team',
					repo_url: REPO
				});
			}
		} finally {
			await anon.dispose();
		}
	});
});

const BAD_ID = '00000000-0000-0000-0000-000000000000';

test.describe('Organiser view of teams without a repo', () => {
	test('lists the teams that have not linked one', async ({ authedApi, authedPage }, testInfo) => {
		const event = await createTestEvent(authedApi, { name: unique('No repo', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		await createProject(authedApi, { ...draftDetails(event.id), name: 'Has a repo', repo: REPO });
		await createProject(authedApi, { ...draftDetails(event.id), name: 'Empty handed', repo: '' });
		await createProject(authedApi, { ...draftDetails(event.id), name: 'Also empty', repo: '' });

		await authedPage.goto('/events/' + event.slug);
		const editor = authedPage.locator('.card').filter({ hasText: 'Project teams' });
		const notice = editor.getByTestId('teams-without-repo');
		await expect(notice).toContainText('2 of 3 teams have no repo');
		await expect(notice).toContainText('Also empty, Empty handed');
		await expect(notice).not.toContainText('Has a repo');
	});
});
