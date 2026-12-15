/**
 * Submitted projects are locked once judging starts, so every judge scores the
 * same thing. Latecomers can still get a project in.
 */

import { test, expect } from './fixtures/auth';
import { unique } from './utils/data';
import {
	attendEvent,
	createProject,
	createTestEvent,
	deleteProject,
	setEventPhase,
	setRoundOpen,
	updateProject
} from './helpers/api';

const REPO = 'https://github.com/heycastawhat/kiwihacks-podium';

test.describe('Locking projects during judging', () => {
	test('a submitted project locks, and unlocks if judging is undone', async ({
		authedApi,
		authedPage
	}, testInfo) => {
		const event = await createTestEvent(authedApi, { name: unique('Lock', testInfo) });
		await attendEvent(authedApi, event.id);
		await setEventPhase(authedApi, event.id, 'submission');
		const name = unique('Locked Project', testInfo);
		const project = await createProject(authedApi, {
			name,
			description: 'before judging',
			event_id: event.id,
			repo: REPO,
			image_url: ''
		});
		const edit = () => updateProject(authedApi, project.id, { description: 'changed' });
		expect((await edit()).status()).toBe(200);

		// Either signal locks: the stage alone, or the round alone
		await setEventPhase(authedApi, event.id, 'judging');
		expect((await edit()).status()).toBe(403);
		expect((await deleteProject(authedApi, project.id)).status()).toBe(403);
		await setEventPhase(authedApi, event.id, 'submission');
		await setRoundOpen(authedApi, event.id, 'judging_open', true);
		expect((await edit()).status()).toBe(403);

		await authedPage.goto('/projects');
		const card = authedPage.getByRole('article').filter({ hasText: name });
		await expect(card.getByRole('button', { name: 'Locked' })).toBeDisabled();
		await expect(card.getByText("submitted projects can't be changed")).toBeVisible();

		await setRoundOpen(authedApi, event.id, 'judging_open', false);
		expect((await edit()).status()).toBe(200);
		await authedPage.reload();
		await expect(card.getByRole('button', { name: 'Edit' })).toBeEnabled();
	});

	test('latecomers can still create a project or ship a draft', async ({
		authedApi
	}, testInfo) => {
		const event = await createTestEvent(authedApi, { name: unique('Lock Late', testInfo) });
		await attendEvent(authedApi, event.id);
		const details = { description: '', event_id: event.id, repo: REPO, image_url: '' };
		const draft = await createProject(authedApi, { ...details, name: 'Draft', is_draft: true });
		await setEventPhase(authedApi, event.id, 'judging');
		await setRoundOpen(authedApi, event.id, 'judging_open', true);

		const late = await createProject(authedApi, { ...details, name: 'Late' });
		expect((await updateProject(authedApi, late.id, { name: 'Nope' })).status()).toBe(403);

		// The draft stays editable until it's shipped, then locks like the rest
		expect((await updateProject(authedApi, draft.id, { name: 'Better' })).status()).toBe(200);
		const ship = { is_draft: false, demo: 'https://example.com' };
		expect((await updateProject(authedApi, draft.id, ship)).status()).toBe(200);
		expect((await updateProject(authedApi, draft.id, { name: 'Nope' })).status()).toBe(403);
	});
});
