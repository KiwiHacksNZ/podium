/**
 * Organizer-set submission rules: the pre-submit checklist and the team limit,
 * plus the attendee list that shows who still has to submit.
 */

import { test, expect } from './fixtures/auth';
import { unique } from './utils/data';
import {
	adminGetAttendees,
	adminPatchEvent,
	attendEvent,
	createProject,
	createTestEvent,
	joinProject,
	setEventPhase,
	updateProject
} from './helpers/api';
import { createUserAndGetToken, secondaryUserEmail } from './helpers/users';

const REPO = 'https://github.com/heycastawhat/kiwihacks-podium';
const DEMO = 'https://example.com';

test.describe('Submission rules', () => {
	test('organizer sets a checklist and a team must tick it to ship', async ({
		authedApi,
		authedPage
	}, testInfo) => {
		const event = await createTestEvent(authedApi, { name: unique('Checklist', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		const name = unique('Checklist Draft', testInfo);
		const details = { description: '', event_id: event.id, repo: REPO, image_url: '', demo: DEMO };
		const draft = await createProject(authedApi, { ...details, name, is_draft: true });

		await authedPage.goto(`/events/${event.slug}`);
		const rules = authedPage.locator('.card').filter({ hasText: 'Submission rules' });
		await rules.getByLabel('Checklist').fill('Demo works\nCode is public');
		await rules.getByLabel('Team limit').fill('3');
		await rules.getByRole('button', { name: 'Save' }).click();
		await expect(authedPage.getByText('Submission rules saved')).toBeVisible();
		await authedPage.reload();
		await expect(rules.getByLabel('Checklist')).toHaveValue('Demo works\nCode is public');
		await expect(rules.getByLabel('Team limit')).toHaveValue('3');

		// The API refuses too, for drafts and for new projects
		const ship = await updateProject(authedApi, draft.id, { is_draft: false });
		expect(ship.status()).toBe(422);
		await expect(createProject(authedApi, { ...details, name: 'Nope' })).rejects.toThrow(/422/);

		await authedPage.goto('/projects');
		const card = authedPage.getByRole('article').filter({ hasText: name });
		await card.getByRole('button', { name: /edit|ship/i }).first().click();
		const modal = authedPage.locator('.modal-box').filter({ hasText: 'Before you submit' });
		await modal.getByLabel('Demo works').check();
		await modal.getByRole('button', { name: 'Ship it!' }).click();
		await expect(authedPage.getByText('Tick off the checklist before you submit')).toBeVisible();
		await modal.getByLabel('Code is public').check();
		await modal.getByRole('button', { name: 'Ship it!' }).click();
		await expect(authedPage.getByText('Project shipped!')).toBeVisible();

		// Later edits don't ask again, and clearing both fields removes the rules
		expect((await updateProject(authedApi, draft.id, { description: 'x' })).status()).toBe(200);
		await authedPage.goto(`/events/${event.slug}`);
		await rules.getByLabel('Checklist').fill('');
		await rules.getByLabel('Team limit').fill('');
		await rules.getByRole('button', { name: 'Save' }).click();
		await expect(authedPage.getByText('Submission rules saved')).toBeVisible();
		await createProject(authedApi, { ...details, name: 'No checklist now' });
	});

	test('teams fill up, close at judging, and organizers see who is left', async ({
		authedApi,
		authedPage
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Team Limit', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		expect((await adminPatchEvent(authedApi, event.id, { max_team_size: 0 })).status()).toBe(422);
		expect((await adminPatchEvent(authedApi, event.id, { max_team_size: 2 })).ok()).toBe(true);
		const project = await createProject(authedApi, {
			name: unique('Small Team', testInfo),
			description: '',
			event_id: event.id,
			repo: REPO,
			image_url: '',
			demo: DEMO
		});

		const emails = ['a', 'b'].map((n) => secondaryUserEmail('attendee', `limit-${n}-${tag}`));
		const [first, second] = await Promise.all(
			emails.map((email, i) => createUserAndGetToken(email, `Limit ${i}`))
		);
		try {
			await attendEvent(first.authedApi, event.id);
			await attendEvent(second.authedApi, event.id);

			// Both go for the one place left: exactly one gets it
			const joins = await Promise.all([
				joinProject(first.authedApi, project.join_code),
				joinProject(second.authedApi, project.join_code)
			]);
			expect(joins.map((r) => r.status()).sort()).toEqual([200, 400]);
			const leftOut = joins[0].ok() ? 1 : 0;
			const loser = [first, second][leftOut];

			const attendees = await (await adminGetAttendees(authedApi, event.id)).json();
			const status = (email: string) =>
				attendees.find((a: { email: string }) => a.email === email).project_status;
			expect(status(emails[1 - leftOut])).toBe('submitted');
			expect(status(emails[leftOut])).toBe('none');

			await authedPage.goto(`/events/${event.slug}`);
			const panel = authedPage.locator('.card').filter({ hasText: 'Event Attendees (3)' });
			await expect(panel.getByText('(2 of 3 people)')).toBeVisible();
			await panel.getByLabel(/haven't submitted \(1\)/).check();
			await expect(panel.getByRole('row').filter({ hasText: emails[leftOut] })).toBeVisible();
			await expect(panel.getByRole('row').filter({ hasText: emails[1 - leftOut] })).toHaveCount(0);

			// With room again, judging is what keeps them out
			await adminPatchEvent(authedApi, event.id, { max_team_size: null });
			await setEventPhase(authedApi, event.id, 'judging');
			expect((await joinProject(loser.authedApi, project.join_code)).status()).toBe(403);
			await setEventPhase(authedApi, event.id, 'submission');
			expect((await joinProject(loser.authedApi, project.join_code)).status()).toBe(200);
		} finally {
			for (const user of [first, second]) {
				await user.authedApi.dispose();
				await user.api.dispose();
			}
		}
	});
});
