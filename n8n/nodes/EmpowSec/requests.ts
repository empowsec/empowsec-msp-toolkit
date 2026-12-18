import type { IDataObject, IHttpRequestMethods } from 'n8n-workflow';

/** Reads a node parameter of the current item; `fallback` when the parameter is not shown. */
export type ParamGetter = (name: string, fallback?: unknown) => unknown;

export type Api = 'partner' | 'company';

/**
 * How the response becomes output items:
 * - `object`: `data` of the answer, one item
 * - `list`: every element of `data` (with pagination when `paginate` is set), one item each
 * - `message`: `{ success: true, message }` for answers that carry only a message
 * - `split`: every element of `data[splitKey]`, one item each
 */
export type OutputMode = 'object' | 'list' | 'message' | 'split';

export interface RequestPlan {
	/** The operation in the OpenAPI description (https://app.empowsec.com/docs/api/openapi.yaml). */
	operationId: string;
	method: IHttpRequestMethods;
	path: string;
	qs?: IDataObject;
	body?: IDataObject;
	output: OutputMode;
	paginate?: boolean;
	returnAll?: boolean;
	limit?: number;
	splitKey?: string;
	/** A 422 INVITATION_SENT answer is a result (the person gets an invitation), not an error. */
	invitationIsResult?: boolean;
}

const PARTNER = '/api/v1/reseller';
const COMPANY = '/api/v1/company';
const DATE = /^\d{4}-\d{2}-\d{2}/;

export class RequestBuildError extends Error {}

/** Every operation the node offers, with the OpenAPI operation it calls. */
export const OPERATION_IDS: Record<string, string> = {
	'partner:company:getAll': 'partnerListCompanies',
	'partner:company:get': 'partnerGetCompany',
	'partner:company:create': 'partnerCreateCompany',
	'partner:company:update': 'partnerPatchCompany',
	'partner:company:delete': 'partnerDeleteCompany',
	'partner:company:suspend': 'partnerSuspendCompany',
	'partner:company:unsuspend': 'partnerUnsuspendCompany',
	'partner:seat:getSummary': 'partnerGetSeatSummary',
	'partner:seat:get': 'partnerGetCompanySeats',
	'partner:seat:update': 'partnerUpdateCompanySeats',
	'partner:seat:sync': 'partnerSyncCompanySeats',
	'partner:partnerUser:getAll': 'partnerListUsers',
	'partner:partnerUser:get': 'partnerGetUser',
	'partner:partnerUser:create': 'partnerCreateUser',
	'partner:partnerUser:update': 'partnerPatchUser',
	'partner:partnerUser:delete': 'partnerRemoveUser',
	'partner:partnerReport:getUsage': 'partnerUsageReport',
	'partner:partnerReport:getTraining': 'partnerTrainingReport',
	'partner:partnerReport:getPhishing': 'partnerPhishingReport',
	'partner:partnerReport:getSms': 'partnerSmsReport',
	'partner:partnerReport:getVoice': 'partnerVoiceReport',
	'partner:deadAccount:getAll': 'partnerListDeadAccounts',
	'partner:deadAccount:get': 'partnerGetDeadAccount',
	'partner:deadAccount:dismiss': 'partnerDismissDeadAccount',
	'partner:deadAccount:reactivate': 'partnerReactivateDeadAccount',
	'partner:deadAccount:removeNow': 'partnerRemoveDeadAccountNow',
	'company:user:getAll': 'companyListUsers',
	'company:user:get': 'companyGetUser',
	'company:user:create': 'companyCreateUser',
	'company:user:update': 'companyUpdateUser',
	'company:user:delete': 'companyRemoveUser',
	'company:user:getTraining': 'companyGetUserTraining',
	'company:user:getPhishing': 'companyGetUserPhishing',
	'company:report:getTraining': 'companyTrainingReport',
	'company:report:getPhishing': 'companyPhishingReport',
	'company:report:getSms': 'companySmsReport',
	'company:report:getVoice': 'companyVoiceReport',
	'company:report:getRiskScores': 'companyRiskScores',
	'company:report:getGovernance': 'companyGovernanceReport',
	'company:governance:getEvidence': 'companyListGovernanceEvidence',
	'company:governance:getExports': 'companyListEvidenceExports',
	'company:governance:createExport': 'companyCreateEvidenceExport',
	'company:governance:getSiemHealth': 'companySiemHealth',
	'company:governance:getSiemConnectors': 'companyListSiemConnectors',
	'company:governance:getSiemConnector': 'companyGetSiemConnector',
	'company:governance:pauseSiemConnector': 'companyPauseSiemConnector',
	'company:governance:resumeSiemConnector': 'companyResumeSiemConnector',
	'company:governance:testSiemConnector': 'companyTestSiemConnector',
};

function id(get: ParamGetter, name: string): number {
	const value = Number(get(name));
	if (!Number.isInteger(value) || value < 1) {
		throw new RequestBuildError(`"${name}" must be a positive whole number`);
	}
	return value;
}

function text(value: unknown): string | undefined {
	if (value === undefined || value === null) return undefined;
	const result = String(value).trim();
	return result === '' ? undefined : result;
}

/** YYYY-MM-DD from a date or an n8n date-time value. */
export function toDate(value: unknown, name: string): string | undefined {
	const result = text(value);
	if (result === undefined) return undefined;
	if (!DATE.test(result)) {
		throw new RequestBuildError(`"${name}" must be a date (YYYY-MM-DD)`);
	}
	return result.slice(0, 10);
}

/** Copy the given keys, renamed from node parameter names to API field names, leaving out empty values. */
function pick(
	source: IDataObject,
	fields: Record<string, string>,
	options: { keepEmpty?: string[] } = {},
): IDataObject {
	const result: IDataObject = {};
	for (const [parameter, field] of Object.entries(fields)) {
		if (!(parameter in source)) continue;
		const value = source[parameter];
		if (typeof value === 'string' && value.trim() === '') {
			if (options.keepEmpty?.includes(parameter)) result[field] = null;
			continue;
		}
		result[field] = typeof value === 'string' ? value.trim() : value;
	}
	return result;
}

function collection(get: ParamGetter, name: string): IDataObject {
	const value = get(name, {});
	return value && typeof value === 'object' ? (value as IDataObject) : {};
}

function listPlan(
	get: ParamGetter,
	operationId: string,
	path: string,
	qs: IDataObject,
): RequestPlan {
	const returnAll = Boolean(get('returnAll', false));
	const limit = returnAll ? undefined : Number(get('limit', 50));
	return { operationId, method: 'GET', path, qs, output: 'list', paginate: true, returnAll, limit };
}

function dateRange(get: ParamGetter): IDataObject {
	const options = collection(get, 'options');
	const qs: IDataObject = {};
	const start = toDate(options.startDate, 'Start Date');
	const end = toDate(options.endDate, 'End Date');
	if (start) qs.start_date = start;
	if (end) qs.end_date = end;
	if (start && end && end < start) {
		throw new RequestBuildError('"End Date" must be on or after "Start Date"');
	}
	return qs;
}

const COMPANY_FIELDS = {
	name: 'name',
	contactEmail: 'contact_email',
	phone: 'phone',
	website: 'website',
	industry: 'industry',
	seatLimitType: 'seat_limit_type',
	seatLimit: 'seat_limit',
};

const PARTNER_USER_FIELDS = {
	name: 'name',
	email: 'email',
	password: 'password',
	role: 'role',
	jobTitle: 'job_title',
	department: 'department',
	isActive: 'is_active',
};

const COMPANY_USER_FIELDS = { ...PARTNER_USER_FIELDS, officeLocation: 'office_location' };

function seatBody(get: ParamGetter): IDataObject {
	const seatLimitType = String(get('seatLimitType'));
	const body: IDataObject = { seat_limit_type: seatLimitType };
	if (seatLimitType !== 'unlimited') {
		body.seat_limit = Number(get('seatLimit'));
	}
	return body;
}

function partnerReport(
	get: ParamGetter,
	operationId: string,
	path: string,
	splitKey: string,
): RequestPlan {
	const split = Boolean(collection(get, 'options').splitByCompany);
	return {
		operationId,
		method: 'GET',
		path: `${PARTNER}/reports/${path}`,
		qs: splitKey === 'companies' ? {} : dateRange(get),
		output: split ? 'split' : 'object',
		splitKey,
	};
}

function buildPartner(resource: string, operation: string, get: ParamGetter): RequestPlan {
	const key = `partner:${resource}:${operation}`;
	const operationId = OPERATION_IDS[key];
	const companyPath = () => `${PARTNER}/companies/${id(get, 'companyId')}`;
	switch (key) {
		case 'partner:company:getAll':
			return listPlan(
				get,
				operationId,
				`${PARTNER}/companies`,
				pick(collection(get, 'filters'), { search: 'search', status: 'status' }),
			);
		case 'partner:company:get':
			return { operationId, method: 'GET', path: companyPath(), output: 'object' };
		case 'partner:company:create': {
			const body: IDataObject = {
				name: text(get('name')),
				contact_email: text(get('contactEmail')),
				...seatBody(get),
				...pick(collection(get, 'additionalFields'), COMPANY_FIELDS),
			};
			return { operationId, method: 'POST', path: `${PARTNER}/companies`, body, output: 'object' };
		}
		case 'partner:company:update': {
			const body = pick(collection(get, 'updateFields'), COMPANY_FIELDS, {
				keepEmpty: ['phone', 'website', 'industry'],
			});
			if (Object.keys(body).length === 0) {
				throw new RequestBuildError('Add at least one field to update');
			}
			return { operationId, method: 'PATCH', path: companyPath(), body, output: 'object' };
		}
		case 'partner:company:delete':
			return { operationId, method: 'DELETE', path: companyPath(), output: 'message' };
		case 'partner:company:suspend':
			return {
				operationId,
				method: 'POST',
				path: `${companyPath()}/suspend`,
				body: { reason: text(get('reason')) },
				output: 'object',
			};
		case 'partner:company:unsuspend':
			return { operationId, method: 'POST', path: `${companyPath()}/unsuspend`, output: 'object' };
		case 'partner:seat:getSummary':
			return { operationId, method: 'GET', path: `${PARTNER}/seats/summary`, output: 'object' };
		case 'partner:seat:get':
			return { operationId, method: 'GET', path: `${companyPath()}/seats`, output: 'object' };
		case 'partner:seat:update':
			return {
				operationId,
				method: 'PATCH',
				path: `${companyPath()}/seats`,
				body: seatBody(get),
				output: 'object',
			};
		case 'partner:seat:sync':
			return { operationId, method: 'POST', path: `${companyPath()}/seats/sync`, output: 'object' };
		case 'partner:partnerUser:getAll':
			return listPlan(
				get,
				operationId,
				`${companyPath()}/users`,
				pick(collection(get, 'filters'), { search: 'search', role: 'role', active: 'active' }),
			);
		case 'partner:partnerUser:get':
			return {
				operationId,
				method: 'GET',
				path: `${companyPath()}/users/${id(get, 'userId')}`,
				output: 'object',
			};
		case 'partner:partnerUser:create': {
			const body: IDataObject = {
				name: text(get('name')),
				email: text(get('email')),
				password: String(get('password')),
				role: String(get('role')),
				...pick(collection(get, 'additionalFields'), PARTNER_USER_FIELDS),
			};
			return {
				operationId,
				method: 'POST',
				path: `${companyPath()}/users`,
				body,
				output: 'object',
				invitationIsResult: true,
			};
		}
		case 'partner:partnerUser:update': {
			const body = pick(collection(get, 'updateFields'), PARTNER_USER_FIELDS, {
				keepEmpty: ['jobTitle', 'department'],
			});
			if (Object.keys(body).length === 0) {
				throw new RequestBuildError('Add at least one field to update');
			}
			return {
				operationId,
				method: 'PATCH',
				path: `${companyPath()}/users/${id(get, 'userId')}`,
				body,
				output: 'object',
			};
		}
		case 'partner:partnerUser:delete':
			return {
				operationId,
				method: 'DELETE',
				path: `${companyPath()}/users/${id(get, 'userId')}`,
				output: 'message',
			};
		case 'partner:partnerReport:getUsage':
			return partnerReport(get, operationId, 'usage', 'companies');
		case 'partner:partnerReport:getTraining':
			return partnerReport(get, operationId, 'training', 'by_company');
		case 'partner:partnerReport:getPhishing':
			return partnerReport(get, operationId, 'phishing', 'by_company');
		case 'partner:partnerReport:getSms':
			return partnerReport(get, operationId, 'phishing-sms', 'by_company');
		case 'partner:partnerReport:getVoice':
			return partnerReport(get, operationId, 'phishing-voice', 'by_company');
		case 'partner:deadAccount:getAll': {
			const filters = collection(get, 'filters');
			const qs = pick(filters, { status: 'status', email: 'email' });
			if (filters.companyId !== undefined && filters.companyId !== '' && filters.companyId !== 0) {
				qs.company_id = Number(filters.companyId);
			}
			return listPlan(get, operationId, `${PARTNER}/dead-accounts`, qs);
		}
		case 'partner:deadAccount:get':
			return {
				operationId,
				method: 'GET',
				path: `${PARTNER}/dead-accounts/${id(get, 'lifecycleId')}`,
				output: 'object',
			};
		case 'partner:deadAccount:dismiss':
		case 'partner:deadAccount:reactivate':
			return {
				operationId,
				method: 'POST',
				path: `${PARTNER}/dead-accounts/${id(get, 'lifecycleId')}/${operation}`,
				output: 'object',
			};
		case 'partner:deadAccount:removeNow':
			return {
				operationId,
				method: 'DELETE',
				path: `${PARTNER}/dead-accounts/${id(get, 'lifecycleId')}/remove-now`,
				output: 'object',
			};
		default:
			throw new RequestBuildError(`The operation "${operation}" of "${resource}" is not supported`);
	}
}

function governanceQuery(source: IDataObject): IDataObject {
	const qs: IDataObject = pick(source, {
		capability: 'capability',
		eventType: 'event_type',
		severity: 'severity',
		resourceType: 'resource_type',
	});
	const from = toDate(source.from, 'From');
	if (from) qs.from = from;
	const to = text(source.to);
	if (to) qs.to = to;
	return qs;
}

function buildCompany(resource: string, operation: string, get: ParamGetter): RequestPlan {
	const key = `company:${resource}:${operation}`;
	const operationId = OPERATION_IDS[key];
	const userPath = () => `${COMPANY}/users/${id(get, 'userId')}`;
	const connectorPath = () => `${COMPANY}/governance/siem-connectors/${id(get, 'connectorId')}`;
	switch (key) {
		case 'company:user:getAll':
			return listPlan(
				get,
				operationId,
				`${COMPANY}/users`,
				pick(collection(get, 'filters'), {
					search: 'search',
					role: 'role',
					department: 'department',
					active: 'active',
				}),
			);
		case 'company:user:get': {
			const includeSummary = collection(get, 'options').includeSummary;
			const qs: IDataObject = includeSummary === false ? { include_summary: false } : {};
			return { operationId, method: 'GET', path: userPath(), qs, output: 'object' };
		}
		case 'company:user:create': {
			const body: IDataObject = {
				name: text(get('name')),
				email: text(get('email')),
				role: text(get('role')) ?? 'End User',
				...pick(collection(get, 'additionalFields'), {
					...COMPANY_USER_FIELDS,
					sendInvite: 'send_invite',
				}),
			};
			return {
				operationId,
				method: 'POST',
				path: `${COMPANY}/users`,
				body,
				output: 'object',
				invitationIsResult: true,
			};
		}
		case 'company:user:update': {
			const body = pick(collection(get, 'updateFields'), COMPANY_USER_FIELDS, {
				keepEmpty: ['jobTitle', 'department', 'officeLocation'],
			});
			if (Object.keys(body).length === 0) {
				throw new RequestBuildError('Add at least one field to update');
			}
			return { operationId, method: 'PUT', path: userPath(), body, output: 'object' };
		}
		case 'company:user:delete':
			return { operationId, method: 'DELETE', path: userPath(), output: 'message' };
		case 'company:user:getTraining':
			return { operationId, method: 'GET', path: `${userPath()}/training`, output: 'object' };
		case 'company:user:getPhishing':
			return { operationId, method: 'GET', path: `${userPath()}/phishing`, output: 'object' };
		case 'company:report:getTraining':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/training`,
				qs: dateRange(get),
				output: 'object',
			};
		case 'company:report:getPhishing':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/phishing`,
				qs: dateRange(get),
				output: 'object',
			};
		case 'company:report:getSms':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/phishing-sms`,
				qs: dateRange(get),
				output: 'object',
			};
		case 'company:report:getVoice':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/phishing-voice`,
				qs: dateRange(get),
				output: 'object',
			};
		case 'company:report:getRiskScores':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/risk-scores`,
				output: 'object',
			};
		case 'company:report:getGovernance': {
			const options = collection(get, 'governanceOptions');
			const qs: IDataObject = {};
			const from = toDate(options.from, 'From');
			const to = toDate(options.to, 'To');
			if (from) qs.from = from;
			if (to) qs.to = to;
			if (text(options.mode)) qs.mode = text(options.mode);
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/reports/governance`,
				qs,
				output: 'object',
			};
		}
		case 'company:governance:getEvidence': {
			const qs = governanceQuery(collection(get, 'filters'));
			qs.limit = Number(get('limit', 100));
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/governance/evidence`,
				qs,
				output: 'list',
			};
		}
		case 'company:governance:getExports':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/governance/evidence-exports`,
				output: 'list',
			};
		case 'company:governance:createExport': {
			const options = collection(get, 'exportOptions');
			const body: IDataObject = pick(options, {
				capability: 'capability',
				eventType: 'event_type',
			});
			const from = toDate(options.from, 'From');
			const to = toDate(options.to, 'To');
			if (from) body.from = from;
			if (to) body.to = to;
			if (options.packId) body.pack_id = Number(options.packId);
			return {
				operationId,
				method: 'POST',
				path: `${COMPANY}/governance/evidence-exports`,
				body,
				output: 'object',
			};
		}
		case 'company:governance:getSiemHealth':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/governance/siem-connectors/health`,
				output: 'list',
			};
		case 'company:governance:getSiemConnectors':
			return {
				operationId,
				method: 'GET',
				path: `${COMPANY}/governance/siem-connectors`,
				output: 'list',
			};
		case 'company:governance:getSiemConnector':
			return { operationId, method: 'GET', path: connectorPath(), output: 'object' };
		case 'company:governance:pauseSiemConnector':
			return { operationId, method: 'POST', path: `${connectorPath()}/pause`, output: 'object' };
		case 'company:governance:resumeSiemConnector':
			return { operationId, method: 'POST', path: `${connectorPath()}/resume`, output: 'object' };
		case 'company:governance:testSiemConnector':
			return { operationId, method: 'POST', path: `${connectorPath()}/test`, output: 'object' };
		default:
			throw new RequestBuildError(`The operation "${operation}" of "${resource}" is not supported`);
	}
}

/** The request one item needs. Pure: reads parameters only through `get`. */
export function buildRequest(
	api: Api,
	resource: string,
	operation: string,
	get: ParamGetter,
): RequestPlan {
	return api === 'company'
		? buildCompany(resource, operation, get)
		: buildPartner(resource, operation, get);
}
