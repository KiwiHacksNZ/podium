import { request as apiRequest } from '@playwright/test';
import type { APIRequestContext, Browser, Page } from '@playwright/test';
const API_BASE_URL = process.env.PUBLIC_API_URL || 'http://127.0.0.1:8000';

/**
 * Ask the backend for a real single-use magic-link token. Magic links are
 * DB-backed, so tests can't mint their own — this uses the test-only endpoint
 * (POST /auth/test/magic-link, gated on enable_test_endpoints).
 */
export async function getMagicLinkToken(api: APIRequestContext, email: string): Promise<string> {
	const resp = await api.post('/auth/test/magic-link', {
		headers: { 'Content-Type': 'application/json' },
		data: { email }
	});
	if (!resp.ok()) {
		throw new Error(`Failed to issue magic link for ${email}: ${resp.status()}`);
	}
	const { token } = await resp.json();
	return token;
}

const DEFAULT_ADDRESS = {
	phone: '5551234567',
	street_1: '123 Test St',
	street_2: '',
	city: 'Testville',
	state: 'CA',
	zip_code: '12345',
	country: 'US',
	dob: '2000-01-01'
};

/**
 * Browser storage state for a signed-in page. The app authenticates browser
 * sessions with the HttpOnly cookie the backend sets on /verify, so seeding a
 * localStorage token does nothing. Cookies ignore ports, so one host entry
 * covers both the dev server and the API.
 */
export function authedStorageState(token: string, baseURL: string) {
	return {
		cookies: [
			{
				name: 'podium_access_token',
				value: token,
				domain: new URL(baseURL).hostname,
				path: '/',
				expires: -1,
				httpOnly: true,
				secure: false,
				sameSite: 'Lax' as const
			}
		],
		origins: []
	};
}

/**
 * Create a user via the public signup endpoint and exchange a signed magic-link
 * token for an access JWT. Returns both the token and an authenticated API
 * request context bound to the backend.
 *
 * Email pattern should start with `test+pw`, `organizer+`, `attendee+`, or
 * `admin+` so the /events/test/cleanup endpoint can reap them.
 */
export async function createUserAndGetToken(
	email: string,
	displayName: string
): Promise<{ token: string; api: APIRequestContext; authedApi: APIRequestContext }> {
	const api = await apiRequest.newContext({ baseURL: API_BASE_URL });

	const [firstName, ...rest] = displayName.split(' ');
	const lastName = rest.join(' ') || 'User';

	const signupResp = await api.post('/users/', {
		headers: { 'Content-Type': 'application/json' },
		data: {
			email,
			first_name: firstName,
			last_name: lastName,
			display_name: displayName,
			...DEFAULT_ADDRESS
		}
	});

	// 400 means "user already exists" — fine, we can still log in.
	if (!signupResp.ok() && signupResp.status() !== 400) {
		throw new Error(
			`Failed to create user ${email}: ${signupResp.status()} ${await signupResp.text()}`
		);
	}

	const magicToken = await getMagicLinkToken(api, email);
	const verifyResp = await api.get(`/verify?token=${encodeURIComponent(magicToken)}`);
	if (!verifyResp.ok()) {
		throw new Error(`Failed to verify token for ${email}: ${verifyResp.status()}`);
	}
	const { access_token } = await verifyResp.json();

	const authedApi = await apiRequest.newContext({
		baseURL: API_BASE_URL,
		extraHTTPHeaders: { Authorization: `Bearer ${access_token}` }
	});

	return { token: access_token, api, authedApi };
}

/**
 * Build a unique email for a secondary test user. Uses a prefix that matches
 * the cleanup endpoint's LIKE patterns.
 */
export function secondaryUserEmail(prefix: 'organizer' | 'attendee' | 'admin', tag: string): string {
	return `${prefix}+${tag}@test.local`;
}

/**
 * Create a user who judges one specific event, using the test-only grant
 * endpoint (POST /judging/test/{event_id}/grant-judge, gated on
 * enable_test_endpoints). Judging access is always per event — in production a
 * judge either redeems the event's 6-digit code or the organizer adds them.
 */
export async function createJudgeAndGetToken(
	email: string,
	displayName: string,
	eventId: string
): Promise<{ token: string; api: APIRequestContext; authedApi: APIRequestContext }> {
	const judge = await createUserAndGetToken(email, displayName);
	const resp = await judge.authedApi.post(`${API_BASE_URL}/judging/test/${eventId}/grant-judge`);
	if (!resp.ok()) {
		throw new Error(`Failed to grant judge access: ${resp.status()} ${await resp.text()}`);
	}
	return judge;
}

/** Browser context for a user who isn't the worker fixture user. */
export async function createAuthenticatedPage(
	browser: Browser,
	token: string,
	baseURL: string
): Promise<Page> {
	const context = await browser.newContext({
		baseURL,
		storageState: authedStorageState(token, baseURL)
	});
	const page = await context.newPage();
	await page.goto('/');
	await page
		.waitForResponse(
			(r) => r.url().includes('/users/current') && r.request().method() === 'GET' && r.ok(),
			{ timeout: 30000 }
		)
		.catch(() => {});
	return page;
}
