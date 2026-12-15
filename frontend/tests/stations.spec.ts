/**
 * Expo stations: the organizer numbers the tables, teams see where to stand, and
 * each judge is walked round every station from their own starting point.
 */

import { test, expect } from './fixtures/auth';
import type { APIRequestContext } from '@playwright/test';
import { unique } from './utils/data';
import {
	adminAssignStations,
	adminClearStations,
	adminGetStations,
	adminLayOutRoutes,
	adminMoveStation,
	adminSetJudgeRoute,
	attendEvent,
	createProject,
	createTestEvent,
	judgeGetProjects,
	judgeScoreProject,
	setEventPhase,
	setRoundOpen
} from './helpers/api';
import {
	createAuthenticatedPage,
	createJudgeAndGetToken,
	createUserAndGetToken,
	secondaryUserEmail
} from './helpers/users';

const REPO = 'https://github.com/heycastawhat/kiwihacks-podium';
const SCORES = { originality: 5, technicality: 5, theme: 5, usability: 5 };

type Overview = {
	projects: { id: string; name: string; station: number | null }[];
	judges: {
		judge_id: string;
		name: string;
		group: string | null;
		start_station: number | null;
		reverse: boolean;
	}[];
};

/** Submit `count` projects named so that they're numbered in order. */
async function submitProjects(api: APIRequestContext, eventId: string, count: number) {
	const ids: string[] = [];
	for (let i = 1; i <= count; i++) {
		const { id } = await createProject(api, {
			name: `Project ${String(i).padStart(2, '0')}`,
			description: 'at the expo',
			event_id: eventId,
			repo: REPO,
			image_url: ''
		});
		ids.push(id);
	}
	return ids;
}

/** The order a judge is sent round in, as station numbers. */
async function routeOf(api: APIRequestContext, eventId: string): Promise<(number | null)[]> {
	const { projects } = await (await judgeGetProjects(api, eventId)).json();
	return projects.map((p: { station: number | null }) => p.station);
}

test.describe('Expo stations', () => {
	test('organizer assigns stations, teams and judges are told where to go', async ({
		browser,
		authedApi,
		authedPage
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const baseURL = String(testInfo.project.use.baseURL || 'http://127.0.0.1:4174');
		const event = await createTestEvent(authedApi, { name: unique('Expo', testInfo) });
		await attendEvent(authedApi, event.id);

		const team = await createUserAndGetToken(
			secondaryUserEmail('attendee', `expo-${tag}`),
			'Expo Team'
		);
		const judge = await createJudgeAndGetToken(
			secondaryUserEmail('admin', `expo-judge-${tag}`),
			'Expo Judge',
			event.id
		);
		try {
			await attendEvent(team.authedApi, event.id);
			await submitProjects(team.authedApi, event.id, 4);
			await setEventPhase(authedApi, event.id, 'judging');
			await setRoundOpen(authedApi, event.id, 'judging_open', true);

			// Organizer numbers the tables, then swaps two of them
			await authedPage.goto(`/events/${event.slug}`);
			await expect(authedPage.getByText('label your tables 1 to 4')).toBeVisible();
			await authedPage.getByRole('button', { name: 'Assign stations' }).click();
			const first = authedPage.getByLabel('Station for Project 01');
			await expect(first).toHaveValue('1');
			await first.fill('3');
			await first.blur();
			await expect(first).toHaveValue('3');
			await expect(authedPage.getByLabel('Station for Project 03')).toHaveValue('1');

			// Start the judge at 3: they should be walked 3, 4, 1, 2
			await authedPage.getByLabel('Starting station for Expo Judge').selectOption('3');
			await expect
				.poll(() => routeOf(judge.authedApi, event.id))
				.toEqual([3, 4, 1, 2]);

			// The team sees its number, and everyone can look one up
			const teamPage = await createAuthenticatedPage(browser, team.token, baseURL);
			await teamPage.goto('/projects');
			const myStation = teamPage.getByRole('link', { name: /You're at station 3/ });
			await expect(myStation).toBeVisible();
			await teamPage.clock.install();
			await myStation.click();
			const sign = teamPage.getByTestId('sign-number');
			await expect(sign).toHaveText('3');

			// The sign outlives a wifi dropout, then follows the team when it's moved
			await teamPage.context().setOffline(true);
			const dropped = teamPage.waitForEvent('requestfailed', (r) => r.url().includes('/projects/'));
			await teamPage.clock.runFor(31_000);
			await dropped;
			await expect(sign).toHaveText('3');
			await teamPage.context().setOffline(false);
			const ids = ((await (await adminGetStations(authedApi, event.id)).json()) as Overview)
				.projects;
			const mine = ids.find((p) => p.station === 3)!.id;
			await adminMoveStation(authedApi, event.id, mine, 9);
			await teamPage.clock.runFor(31_000);
			await expect(sign).toHaveText('9');
			await adminMoveStation(authedApi, event.id, mine, 3);
			await teamPage.goto(`/events/${event.slug}/stations`);
			await expect(teamPage.getByTestId('station').first()).toContainText('Project 03');
			await expect(teamPage.getByRole('button', { name: 'Print table signs' })).toHaveCount(0);

			// Projector mode lists by name, so a swapped team is still easy to find
			await teamPage.getByRole('link', { name: 'Projector mode' }).click();
			const entries = teamPage.getByTestId('projector-entry');
			await expect(entries).toHaveCount(4);
			await expect(entries.first()).toHaveText(/3\s*Project 01/);
			for (const entry of await entries.all()) await expect(entry).toBeInViewport({ ratio: 1 });
			await teamPage.getByRole('link', { name: 'Close' }).click();
			await expect(teamPage.getByTestId('projector')).toHaveCount(0);
			await teamPage.context().close();

			// The judge is sent to their start, then on to the next table
			const judgePage = await createAuthenticatedPage(browser, judge.token, baseURL);
			await judgePage.goto(`/events/${event.slug}/judge`);
			const current = judgePage.getByTestId('current-station');
			await expect(current).toHaveText(/Go to station\s*3/);
			await judgePage.getByRole('button', { name: 'Next: station 4' }).click();
			await expect(current).toHaveText(/Go to station\s*4/);

			// Reopening the page picks up at the next unscored station on the route
			const { projects } = (await (
				await adminGetStations(authedApi, event.id)
			).json()) as Overview;
			const at = (n: number) => projects.find((p) => p.station === n)!.id;
			await judgeScoreProject(judge.authedApi, event.id, at(3), SCORES);
			await judgeScoreProject(judge.authedApi, event.id, at(4), SCORES);
			await judgePage.reload();
			await expect(current).toHaveText(/Go to station\s*1/);
			await judgePage.context().close();
		} finally {
			await team.authedApi.dispose();
			await team.api.dispose();
			await judge.authedApi.dispose();
			await judge.api.dispose();
		}
	});

	test('late projects and judges slot in without moving anyone', async ({
		authedApi
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Expo Late', testInfo) });
		await attendEvent(authedApi, event.id);
		await submitProjects(authedApi, event.id, 4);
		const draft = await createProject(authedApi, {
			name: 'Still building',
			description: '',
			event_id: event.id,
			repo: '',
			image_url: '',
			is_draft: true
		});
		await setRoundOpen(authedApi, event.id, 'judging_open', true);

		const early = await createJudgeAndGetToken(
			secondaryUserEmail('admin', `early-${tag}`),
			'Early Judge',
			event.id
		);
		const assigned = (await (await adminAssignStations(authedApi, event.id)).json()) as Overview;
		expect(assigned.projects.map((p) => p.station)).toEqual([1, 2, 3, 4]);

		const late = await createJudgeAndGetToken(
			secondaryUserEmail('admin', `late-${tag}`),
			'Late Judge',
			event.id
		);
		try {
			expect(await routeOf(early.authedApi, event.id)).toEqual([1, 2, 3, 4]);
			expect(await routeOf(late.authedApi, event.id)).toEqual([3, 4, 1, 2]);

			// Shipping the draft takes the next number; a brand new project the one after
			const API_URL = process.env.PUBLIC_API_URL || 'http://127.0.0.1:8000';
			const ship = await authedApi.put(`${API_URL}/projects/${draft.id}`, {
				data: { is_draft: false, repo: REPO, demo: 'https://example.com' }
			});
			expect(ship.ok()).toBeTruthy();
			expect((await ship.json()).station).toBe(5);
			await submitProjects(authedApi, event.id, 1);
			expect(await routeOf(early.authedApi, event.id)).toEqual([1, 2, 3, 4, 5, 6]);
		} finally {
			await early.authedApi.dispose();
			await early.api.dispose();
			await late.authedApi.dispose();
			await late.api.dispose();
		}
	});

	test('grouped judges share a route and layouts treat them as one', async ({
		authedApi
	}, testInfo) => {
		const tag = `${Date.now()}-w${testInfo.workerIndex}`;
		const event = await createTestEvent(authedApi, { name: unique('Expo Groups', testInfo) });
		await attendEvent(authedApi, event.id);
		const ids = await submitProjects(authedApi, event.id, 6);
		await setRoundOpen(authedApi, event.id, 'judging_open', true);
		const judges = [];
		for (const name of ['Judge A', 'Judge B', 'Judge C']) {
			judges.push(
				await createJudgeAndGetToken(
					secondaryUserEmail('admin', `${name.replace(' ', '')}-${tag}`),
					name,
					event.id
				)
			);
		}
		try {
			const overview = async (r: { json(): Promise<unknown> }) => (await r.json()) as Overview;
			let o = await overview(await adminAssignStations(authedApi, event.id));
			expect(o.judges.map((j) => j.start_station)).toEqual([1, 3, 5]);
			const [a, b] = o.judges;

			// B joins A's group and takes on A's route
			const solo = { start_station: 1, reverse: false };
			await adminSetJudgeRoute(authedApi, event.id, a.judge_id, { group: 'A', ...solo });
			o = await overview(
				await adminSetJudgeRoute(authedApi, event.id, b.judge_id, {
					group: 'A',
					start_station: 3,
					reverse: false
				})
			);
			expect(o.judges.map((j) => j.start_station)).toEqual([1, 1, 5]);

			// Moving one member moves the group
			o = await overview(
				await adminSetJudgeRoute(authedApi, event.id, b.judge_id, {
					group: 'A',
					start_station: 4,
					reverse: true
				})
			);
			expect(o.judges.map((j) => [j.start_station, j.reverse])).toEqual([
				[4, true],
				[4, true],
				[5, false]
			]);
			expect(await routeOf(judges[0].authedApi, event.id)).toEqual([4, 3, 2, 1, 6, 5]);

			o = await overview(await adminLayOutRoutes(authedApi, event.id, 'spread'));
			expect(o.judges.map((j) => j.start_station)).toEqual([1, 1, 4]);
			o = await overview(await adminLayOutRoutes(authedApi, event.id, 'ends'));
			expect(o.judges.map((j) => [j.start_station, j.reverse])).toEqual([
				[1, false],
				[1, false],
				[6, true]
			]);

			// A judge can't run any of this, and bad input is refused
			expect((await adminAssignStations(judges[0].authedApi, event.id)).status()).toBe(403);
			expect((await adminMoveStation(authedApi, event.id, ids[0], 0)).status()).toBe(422);
			expect(
				(
					await adminSetJudgeRoute(authedApi, event.id, a.judge_id, {
						group: null,
						start_station: 99,
						reverse: false
					})
				).status()
			).toBe(400);

			o = await overview(await adminClearStations(authedApi, event.id));
			expect(o.projects.every((p) => p.station === null)).toBe(true);
		} finally {
			for (const j of judges) {
				await j.authedApi.dispose();
				await j.api.dispose();
			}
		}
	});
});
