import { NodeApiError, NodeOperationError, sleep } from 'n8n-workflow';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { EmpowSec } from '../nodes/EmpowSec/EmpowSec.node';
import { COMPANY_KEY, httpError, mockContext, PARTNER_KEY } from './helpers.mjs';

vi.mock('n8n-workflow', async (importOriginal) => {
	const original = await importOriginal<typeof import('n8n-workflow')>();
	return { ...original, sleep: vi.fn(async () => undefined) };
});

const node = new EmpowSec();
const COMPANY = { id: 101, name: 'Acme Example', status: 'active' };

beforeEach(() => {
	vi.mocked(sleep).mockClear();
});

describe('Partner API', () => {
	it('lists every company page by page', async () => {
		const { context, calls } = mockContext({
			params: {
				authentication: 'apiKey',
				api: 'partner',
				resource: 'company',
				operation: 'getAll',
				returnAll: true,
			},
			responses: [
				{ data: [COMPANY, { id: 102 }], meta: { current_page: 1, last_page: 2 } },
				{ data: [{ id: 103 }], meta: { current_page: 2, last_page: 2 } },
			],
		});
		const [items] = await node.execute.call(context);
		expect(items.map((item) => item.json.id)).toEqual([101, 102, 103]);
		expect(items[0].pairedItem).toEqual({ item: 0 });
		expect(calls).toHaveLength(2);
		expect(calls[0]).toEqual({
			credentialType: 'empowSecApi',
			options: {
				method: 'GET',
				url: 'https://app.empowsec.com/api/v1/reseller/companies',
				headers: { Accept: 'application/json' },
				json: true,
				timeout: 30000,
				qs: { page: 1, per_page: 100 },
			},
		});
		expect(calls[1].options.qs).toEqual({ page: 2, per_page: 100 });
	});

	it('stops at the limit and sends filters', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'company',
				operation: 'getAll',
				returnAll: false,
				limit: 2,
				filters: { search: ' acme ', status: '' },
			},
			responses: [{ data: [{ id: 1 }, { id: 2 }], meta: { last_page: 9 } }],
		});
		const [items] = await node.execute.call(context);
		expect(items).toHaveLength(2);
		expect(calls).toHaveLength(1);
		expect(calls[0].options.qs).toEqual({ search: 'acme', page: 1, per_page: 2 });
	});

	it('creates a company with seats and optional fields', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'company',
				operation: 'create',
				name: 'Acme Example',
				contactEmail: 'it@example.com',
				seatLimitType: 'soft',
				seatLimit: 25,
				additionalFields: { website: 'https://acme.example.com', phone: '' },
			},
			responses: [{ data: COMPANY, message: 'Company created successfully' }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.method).toBe('POST');
		expect(calls[0].options.body).toEqual({
			name: 'Acme Example',
			contact_email: 'it@example.com',
			seat_limit_type: 'soft',
			seat_limit: 25,
			website: 'https://acme.example.com',
		});
		expect(items[0].json).toEqual({ ...COMPANY, message: 'Company created successfully' });
	});

	it('sends no seat limit for unlimited seats', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'seat',
				operation: 'update',
				companyId: 101,
				seatLimitType: 'unlimited',
			},
			responses: [{ data: { company_id: 101 } }],
		});
		await node.execute.call(context);
		expect(calls[0].options.method).toBe('PATCH');
		expect(calls[0].options.url).toBe(
			'https://app.empowsec.com/api/v1/reseller/companies/101/seats',
		);
		expect(calls[0].options.body).toEqual({ seat_limit_type: 'unlimited' });
	});

	it('clears optional company fields with null on update', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'company',
				operation: 'update',
				companyId: 101,
				updateFields: { phone: '', name: 'Acme' },
			},
			responses: [{ data: COMPANY }],
		});
		await node.execute.call(context);
		expect(calls[0].options.body).toEqual({ phone: null, name: 'Acme' });
	});

	it('refuses an update without fields before calling the API', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'company',
				operation: 'update',
				companyId: 101,
				updateFields: {},
			},
		});
		await expect(node.execute.call(context)).rejects.toThrow(NodeOperationError);
		await expect(node.execute.call(context)).rejects.toThrow('Add at least one field to update');
		expect(calls).toHaveLength(0);
	});

	it('refuses an invalid ID', async () => {
		const { context } = mockContext({
			params: { api: 'partner', resource: 'company', operation: 'get', companyId: 0 },
		});
		await expect(node.execute.call(context)).rejects.toThrow(
			'"companyId" must be a positive whole number',
		);
	});

	it('outputs a message for deletes', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'company', operation: 'delete', companyId: 101 },
			responses: [{ message: 'Company deleted successfully' }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.method).toBe('DELETE');
		expect(items[0].json).toEqual({ success: true, message: 'Company deleted successfully' });
	});

	it('splits the usage report by company', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'partnerReport',
				operation: 'getUsage',
				options: { splitByCompany: true },
			},
			responses: [{ data: { seat_pool: {}, companies: [{ id: 101 }, { id: 102 }] } }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.url).toBe('https://app.empowsec.com/api/v1/reseller/reports/usage');
		expect(calls[0].options.qs).toBeUndefined();
		expect(items.map((item) => item.json.id)).toEqual([101, 102]);
	});

	it('splits a training report by company and keeps the date range', async () => {
		const range = { start: '2026-09-01', end: '2026-11-30' };
		const { context, calls } = mockContext({
			params: {
				api: 'partner',
				resource: 'partnerReport',
				operation: 'getTraining',
				options: {
					startDate: '2026-09-01T00:00:00.000+00:00',
					endDate: '2026-11-30',
					splitByCompany: true,
				},
			},
			responses: [{ data: { date_range: range, summary: {}, by_company: [{ company_id: 101 }] } }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.qs).toEqual({ start_date: '2026-09-01', end_date: '2026-11-30' });
		expect(items[0].json).toEqual({ company_id: 101, date_range: range });
	});

	it('refuses an end date before the start date', async () => {
		const { context } = mockContext({
			params: {
				api: 'partner',
				resource: 'partnerReport',
				operation: 'getPhishing',
				options: { startDate: '2026-11-01', endDate: '2026-10-01' },
			},
		});
		await expect(node.execute.call(context)).rejects.toThrow(
			'"End Date" must be on or after "Start Date"',
		);
	});

	it('removes a dead account now', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'deadAccount', operation: 'removeNow', lifecycleId: 5 },
			responses: [{ data: { id: 5, status: 'removed' } }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.method).toBe('DELETE');
		expect(calls[0].options.url).toBe(
			'https://app.empowsec.com/api/v1/reseller/dead-accounts/5/remove-now',
		);
		expect(items[0].json).toEqual({ id: 5, status: 'removed' });
	});

	it('returns the invitation when the address already has an account', async () => {
		const invitation = {
			status: 'invitation_sent',
			message: 'An invitation was sent',
			error: { code: 'INVITATION_SENT', message: 'An invitation was sent' },
			errors: { email: ['An invitation was sent'] },
			invitation: {
				email: 'jane@example.com',
				expires_at: '2026-12-24T10:00:00+00:00',
				mailed: true,
			},
		};
		const { context } = mockContext({
			params: {
				api: 'partner',
				resource: 'partnerUser',
				operation: 'create',
				companyId: 101,
				name: 'Jane Example',
				email: 'jane@example.com',
				password: 'Example-Passw0rd',
				role: 'End User',
			},
			responses: [httpError(422, invitation)],
		});
		const [items] = await node.execute.call(context);
		expect(items[0].json).toEqual({
			status: 'invitation_sent',
			message: 'An invitation was sent',
			invitation: invitation.invitation,
		});
	});
});

describe('Company API', () => {
	it('uses PUT to update a member and the OAuth2 credential', async () => {
		const { context, calls, credentialTypes } = mockContext({
			params: {
				authentication: 'oAuth2',
				api: 'company',
				resource: 'user',
				operation: 'update',
				userId: 7,
				updateFields: { isActive: false, officeLocation: '' },
			},
			credentials: { api: 'company', baseUrl: 'https://app.empowsec.com/' },
			responses: [{ data: { id: 7, is_active: false } }],
		});
		await node.execute.call(context);
		expect(credentialTypes).toContain('empowSecOAuth2Api');
		expect(calls[0].credentialType).toBe('empowSecOAuth2Api');
		expect(calls[0].options.method).toBe('PUT');
		expect(calls[0].options.url).toBe('https://app.empowsec.com/api/v1/company/users/7');
		expect(calls[0].options.body).toEqual({ is_active: false, office_location: null });
	});

	it('creates a member with an invitation', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'user',
				operation: 'create',
				name: 'Jane Example',
				email: 'jane@example.com',
				role: '',
				additionalFields: { sendInvite: true, department: 'Sales' },
			},
			credentials: COMPANY_KEY,
			responses: [{ data: { id: 8 } }],
		});
		await node.execute.call(context);
		expect(calls[0].options.body).toEqual({
			name: 'Jane Example',
			email: 'jane@example.com',
			role: 'End User',
			send_invite: true,
			department: 'Sales',
		});
	});

	it('lists governance evidence with filters and a limit', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'governance',
				operation: 'getEvidence',
				limit: 20,
				filters: {
					capability: 'mail_security',
					from: '2026-11-01T00:00:00.000Z',
					to: '2026-12-01T10:00:00Z',
				},
			},
			credentials: COMPANY_KEY,
			responses: [{ data: [{ id: 'a' }, { id: 'b' }] }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.qs).toEqual({
			capability: 'mail_security',
			from: '2026-11-01',
			to: '2026-12-01T10:00:00Z',
			limit: 20,
		});
		expect(items).toHaveLength(2);
	});

	it('creates an evidence export', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'governance',
				operation: 'createExport',
				exportOptions: {
					from: '2026-11-01',
					to: '2026-11-30',
					capability: 'mail_security',
					packId: 3,
				},
			},
			credentials: COMPANY_KEY,
			responses: [{ data: { id: 16, status: 'ready' } }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.body).toEqual({
			capability: 'mail_security',
			from: '2026-11-01',
			to: '2026-11-30',
			pack_id: 3,
		});
		expect(items[0].json).toEqual({ id: 16, status: 'ready' });
	});

	it('pauses a SIEM connector for a maintenance window and resumes it', async () => {
		const connector = { id: 7, name: 'Splunk production', status: 'paused', enabled: false };
		const { context, calls } = mockContext({
			params: [
				{ api: 'company', resource: 'governance', operation: 'pauseSiemConnector', connectorId: 7 },
				{
					api: 'company',
					resource: 'governance',
					operation: 'resumeSiemConnector',
					connectorId: 7,
				},
			],
			credentials: COMPANY_KEY,
			responses: [{ data: connector }, { data: { ...connector, status: 'active', enabled: true } }],
		});
		const [items] = await node.execute.call(context);
		expect(calls.map((call) => `${call.options.method} ${call.options.url}`)).toEqual([
			'POST https://app.empowsec.com/api/v1/company/governance/siem-connectors/7/pause',
			'POST https://app.empowsec.com/api/v1/company/governance/siem-connectors/7/resume',
		]);
		expect(calls[0].options.body).toBeUndefined();
		expect(items.map((item) => item.json.status)).toEqual(['paused', 'active']);
	});

	it('outputs a failed SIEM connector test as a result, not an error', async () => {
		const result = {
			ok: false,
			status: 403,
			body: '{"text":"Invalid token","code":4}',
			error: 'HTTP 403: {"text":"Invalid token","code":4}',
			error_code: 'HTTP_ERROR',
			event_id: '01JEXAMPLEULID0000000000000',
			event_type: 'governance.siem_test',
			tested_at: '2026-12-18T10:00:00.000000Z',
		};
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'governance',
				operation: 'testSiemConnector',
				connectorId: 7,
			},
			credentials: COMPANY_KEY,
			responses: [{ data: result }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.url).toBe(
			'https://app.empowsec.com/api/v1/company/governance/siem-connectors/7/test',
		);
		expect(items[0].json).toEqual(result);
	});

	it('lists SIEM connectors one item each', async () => {
		const { context, calls } = mockContext({
			params: { api: 'company', resource: 'governance', operation: 'getSiemConnectors' },
			credentials: COMPANY_KEY,
			responses: [{ data: [{ id: 7 }, { id: 8 }] }],
		});
		const [items] = await node.execute.call(context);
		expect(calls[0].options.method).toBe('GET');
		expect(items.map((item) => item.json.id)).toEqual([7, 8]);
	});

	it('refuses a missing SIEM connector ID before calling the API', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'governance',
				operation: 'getSiemConnector',
				connectorId: 0,
			},
			credentials: COMPANY_KEY,
		});
		await expect(node.execute.call(context)).rejects.toThrow(/connectorId/);
		expect(calls).toHaveLength(0);
	});

	it('can leave out the user summaries', async () => {
		const { context, calls } = mockContext({
			params: {
				api: 'company',
				resource: 'user',
				operation: 'get',
				userId: 7,
				options: { includeSummary: false },
			},
			credentials: COMPANY_KEY,
			responses: [{ data: { id: 7 } }],
		});
		await node.execute.call(context);
		expect(calls[0].options.qs).toEqual({ include_summary: false });
	});
});

describe('errors and retries', () => {
	it('waits for Retry-After on 429 and tries again', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			responses: [
				httpError(429, { message: 'Too Many Attempts.' }, { 'Retry-After': '3' }),
				{ data: { total: 1 } },
			],
		});
		const [items] = await node.execute.call(context);
		expect(items[0].json).toEqual({ total: 1 });
		expect(calls).toHaveLength(2);
		expect(sleep).toHaveBeenCalledWith(3000);
	});

	it('gives up after two retries', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			responses: [httpError(503, {}), httpError(503, {}), httpError(503, {})],
		});
		const error = await node.execute.call(context).catch((caught: unknown) => caught);
		expect(error).toBeInstanceOf(NodeApiError);
		expect((error as NodeApiError).httpCode).toBe('503');
		expect(calls).toHaveLength(3);
		expect(vi.mocked(sleep).mock.calls).toEqual([[500], [1000]]);
	});

	it('does not retry a POST after a server error', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'sync', companyId: 101 },
			responses: [httpError(500, { message: 'Server Error' })],
		});
		await expect(node.execute.call(context)).rejects.toThrow(NodeApiError);
		expect(calls).toHaveLength(1);
		expect(sleep).not.toHaveBeenCalled();
	});

	it('does not wait longer than a minute', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			responses: [httpError(429, { message: 'Too Many Attempts.' }, { 'retry-after': '120' })],
		});
		const error = (await node.execute
			.call(context)
			.catch((caught: unknown) => caught)) as NodeApiError;
		expect(calls).toHaveLength(1);
		expect(error.description).toContain('More than 60 requests a minute');
	});

	it('explains a missing scope', async () => {
		const { context } = mockContext({
			params: {
				api: 'partner',
				resource: 'company',
				operation: 'suspend',
				companyId: 101,
				reason: 'Contract ended',
			},
			responses: [
				httpError(403, {
					error: { code: 'FORBIDDEN', message: 'Missing required scope: companies:write' },
				}),
			],
		});
		const error = (await node.execute
			.call(context)
			.catch((caught: unknown) => caught)) as NodeApiError;
		expect(error).toBeInstanceOf(NodeApiError);
		expect(error.message).toBe('empowsec: Missing required scope: companies:write');
		expect(error.description).toContain('Add the scope named in the message');
		expect(error.description).toContain('Error code: FORBIDDEN');
		expect(error.httpCode).toBe('403');
	});

	it('shows the field errors of a 422', async () => {
		const { context } = mockContext({
			params: {
				api: 'company',
				resource: 'user',
				operation: 'update',
				userId: 7,
				updateFields: { name: 'X' },
			},
			credentials: COMPANY_KEY,
			responses: [
				httpError(422, {
					message: 'The given data was invalid.',
					errors: { email: ['The email has already been taken.'] },
				}),
			],
		});
		const error = (await node.execute
			.call(context)
			.catch((caught: unknown) => caught)) as NodeApiError;
		expect(error.message).toBe('empowsec: The given data was invalid.');
		expect(error.description).toContain('The email has already been taken.');
	});

	it('explains a 401', async () => {
		const { context } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			responses: [httpError(401, { error: { code: 'UNAUTHORIZED', message: 'Invalid API key' } })],
		});
		const error = (await node.execute
			.call(context)
			.catch((caught: unknown) => caught)) as NodeApiError;
		expect(error.description).toContain('wrong, revoked or inactive');
	});

	it('refuses a Company API key for the Partner API', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'company', operation: 'getAll', returnAll: true },
			credentials: COMPANY_KEY,
		});
		await expect(node.execute.call(context)).rejects.toThrow(
			'The credential is for the Company API, but the node is set to the Partner API',
		);
		expect(calls).toHaveLength(0);
	});

	it('refuses a Partner OAuth client for the Company API', async () => {
		const { context } = mockContext({
			params: {
				authentication: 'oAuth2',
				api: 'company',
				resource: 'report',
				operation: 'getRiskScores',
			},
			credentials: { api: 'partner', baseUrl: 'https://app.empowsec.com' },
		});
		await expect(node.execute.call(context)).rejects.toThrow(
			'The credential is for the Partner API',
		);
	});

	it('refuses a base URL without https', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			credentials: { ...PARTNER_KEY, baseUrl: 'http://app.empowsec.com' },
		});
		await expect(node.execute.call(context)).rejects.toThrow('The base URL must use https://');
		expect(calls).toHaveLength(0);
	});

	it('allows http for a local test server', async () => {
		const { context, calls } = mockContext({
			params: { api: 'partner', resource: 'seat', operation: 'getSummary' },
			credentials: { ...PARTNER_KEY, baseUrl: 'http://localhost:8080/' },
			responses: [{ data: {} }],
		});
		await node.execute.call(context);
		expect(calls[0].options.url).toBe('http://localhost:8080/api/v1/reseller/seats/summary');
	});

	it('continues with an error item when the node is set to continue on fail', async () => {
		const { context } = mockContext({
			params: [
				{ api: 'partner', resource: 'company', operation: 'get', companyId: 404 },
				{ api: 'partner', resource: 'company', operation: 'get', companyId: 101 },
			],
			responses: [
				httpError(404, { error: { code: 'NOT_FOUND', message: 'Company not found' } }),
				{ data: COMPANY },
			],
			continueOnFail: true,
		});
		const [items] = await node.execute.call(context);
		expect(items).toEqual([
			{ json: { error: 'empowsec: Company not found' }, pairedItem: { item: 0 } },
			{ json: COMPANY, pairedItem: { item: 1 } },
		]);
	});
});
