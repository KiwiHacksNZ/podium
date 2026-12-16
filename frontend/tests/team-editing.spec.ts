import { test, expect } from './fixtures/auth';
import { unique } from './utils/data';
import {
	adminAddJudge,
	adminGetAttendees,
	adminPatchEvent,
	judgeScoreProject,
	attendEvent,
	createProject,
	createTestEvent,
	joinProject,
	setEventPhase,
	setRoundOpen,
	voteForProjects
} from './helpers/api';
import { createUserAndGetToken, secondaryUserEmail } from './helpers/users';

test('organisers correct locked teams without changing attendance or votes', async ({
	authedApi,
	authedPage,
	userEmail
}, testInfo) => {
	const event = await createTestEvent(authedApi, { name: unique('Team edits', testInfo) });
	await attendEvent(authedApi, event.id);
	await setEventPhase(authedApi, event.id, 'submission');
	const details = {
		description: '',
		event_id: event.id,
		repo: 'https://github.com/example/demo',
		image_url: '',
		demo: 'https://example.com'
	};
	const project = await createProject(authedApi, { ...details, name: 'Shipped' });
	const draft = await createProject(authedApi, {
		...details,
		name: 'Still building',
		is_draft: true
	});
	await setEventPhase(authedApi, event.id, 'judging');
	const email = secondaryUserEmail('attendee', 'edit-' + Date.now());
	const member = await createUserAndGetToken(email, 'Late Teammate');
	try {
		await attendEvent(member.authedApi, event.id);
		const attendees = await (await adminGetAttendees(authedApi, event.id)).json();
		const id = (email: string) => attendees.find((a: { email: string }) => a.email === email).id;
		const path = `/events/admin/${event.id}/teams`;
		const update = { data: { action: 'add', member_id: id(email) } };
		const url = path + '/' + project.id;
		expect((await member.authedApi.get(path)).status()).toBe(403);
		expect((await member.authedApi.post(url, update)).status()).toBe(403);
		expect((await joinProject(member.authedApi, project.join_code)).status()).toBe(403);
		expect(
			(await authedApi.post(url, { data: { action: 'remove', member_id: id(userEmail) } })).status()
		).toBe(400);
		const other = await createTestEvent(authedApi, { name: unique('Other', testInfo) });
		expect(
			(await authedApi.post(`/events/admin/${other.id}/teams/${project.id}`, update)).status()
		).toBe(404);
		await adminPatchEvent(authedApi, event.id, { max_team_size: 1 });
		expect((await authedApi.post(url, update)).status()).toBe(400);
		await adminPatchEvent(authedApi, event.id, { max_team_size: 2 });

		await authedPage.goto('/events/' + event.slug);
		const editor = authedPage.locator('.card').filter({ hasText: 'Project teams' });
		await editor.getByLabel('Select project').selectOption(project.id);
		await editor.getByLabel('Select attendee').selectOption(id(email));
		await editor.getByRole('button', { name: 'Add teammate' }).click();
		await expect(editor.getByText('This team is full.')).toBeVisible();
		await expect(authedPage.getByText('(2 of 2 people)')).toBeVisible();
		await editor.getByRole('button', { name: 'Remove' }).click();
		await authedPage.getByRole('button', { name: 'Remove teammate', exact: true }).click();
		await expect(authedPage.getByText('(1 of 2 people)')).toBeVisible();
		await editor.getByText('Organiser changes (2)').click();
		await expect(editor.locator('details li').last()).toContainText(
			'added Late Teammate to Shipped'
		);
		await expect(editor.locator('details li').first()).toContainText(
			'removed Late Teammate from Shipped'
		);
		await editor.getByLabel('Select project').selectOption(draft.id);
		expect((await authedApi.post(path + '/' + draft.id, update)).ok()).toBe(true);

		await setEventPhase(authedApi, event.id, 'voting');
		await setRoundOpen(authedApi, event.id, 'voting_open', true);
		expect((await voteForProjects(member.authedApi, event.id, [project.id])).ok()).toBe(true);
		expect((await authedApi.post(url, update)).status()).toBe(409);
		expect((await (await authedApi.get(path)).json()).changes).toHaveLength(3);
	} finally {
		await member.authedApi.dispose();
		await member.api.dispose();
	}
});

test('organisers cannot add non-attendees or judges who scored the project', async ({
	authedApi
}, testInfo) => {
	const event = await createTestEvent(authedApi, { name: unique('Team conflicts', testInfo) });
	await attendEvent(authedApi, event.id);
	const project = await createProject(authedApi, {
		name: 'Scored project',
		description: '',
		event_id: event.id,
		repo: 'https://github.com/example/demo',
		image_url: '',
		demo: 'https://example.com'
	});
	const email = secondaryUserEmail('attendee', 'judge-edit-' + Date.now());
	const judge = await createUserAndGetToken(email, 'Guest Judge');
	try {
		const { id } = await (await adminAddJudge(authedApi, event.id, email)).json();
		const path = `/events/admin/${event.id}/teams`;
		const add = () =>
			authedApi.post(path + '/' + project.id, { data: { action: 'add', member_id: id } });
		expect((await add()).status()).toBe(400);
		await attendEvent(judge.authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'judging');
		await setRoundOpen(authedApi, event.id, 'judging_open', true);
		const score = await judgeScoreProject(judge.authedApi, event.id, project.id, {
			originality: 5,
			technicality: 6,
			theme: 7,
			usability: 8
		});
		expect(score.ok()).toBe(true);
		expect((await add()).status()).toBe(409);
		expect((await (await authedApi.get(path)).json()).changes).toHaveLength(0);
	} finally {
		await judge.authedApi.dispose();
		await judge.api.dispose();
	}
});
