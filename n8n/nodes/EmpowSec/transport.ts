import {
	NodeApiError,
	NodeOperationError,
	sleep,
	type IDataObject,
	type IExecuteFunctions,
	type IHttpRequestOptions,
	type JsonObject,
} from 'n8n-workflow';

import type { Api, RequestPlan } from './requests';

export const DEFAULT_BASE_URL = 'https://app.empowsec.com';
export const MAX_RETRIES = 2;
export const MAX_RETRY_WAIT_SECONDS = 60;
const PAGE_SIZE = 100;
const IDEMPOTENT = new Set(['GET', 'PUT', 'PATCH', 'DELETE']);
const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]']);

export type CredentialType = 'empowSecApi' | 'empowSecOAuth2Api';

export function credentialTypeOf(authentication: string): CredentialType {
	return authentication === 'oAuth2' ? 'empowSecOAuth2Api' : 'empowSecApi';
}

/** The API origin from the credential: https only (http for localhost), no trailing slash. */
export function baseUrlOf(value: unknown): string {
	const raw = String(value || DEFAULT_BASE_URL)
		.trim()
		.replace(/\/+$/, '');
	const match = /^(https?):\/\/([^/:?#]+|\[[^\]]+\])(:\d+)?$/i.exec(raw);
	if (!match) {
		throw new Error(`The base URL "${raw}" is not a valid origin such as https://app.empowsec.com`);
	}
	if (match[1].toLowerCase() === 'http' && !LOOPBACK.has(match[2].toLowerCase())) {
		throw new Error('The base URL must use https://');
	}
	return raw;
}

/** The API a credential belongs to: from the key prefix, or the OAuth credential's API setting. */
export function credentialApi(
	credentialType: CredentialType,
	credentials: IDataObject,
): Api | undefined {
	if (credentialType === 'empowSecOAuth2Api') {
		return credentials.api === 'company' ? 'company' : 'partner';
	}
	const key = String(credentials.apiKey ?? '').trim();
	if (key.startsWith('rsk_')) return 'partner';
	if (key.startsWith('csk_')) return 'company';
	return undefined;
}

interface ErrorDetails {
	status?: number;
	headers: Record<string, unknown>;
	body?: IDataObject;
}

function asObject(value: unknown): IDataObject | undefined {
	if (value && typeof value === 'object' && !Array.isArray(value)) return value as IDataObject;
	if (typeof value === 'string') {
		try {
			const parsed: unknown = JSON.parse(value);
			return asObject(parsed);
		} catch {
			return undefined;
		}
	}
	return undefined;
}

/** Status, headers and body of a failed request, whichever way the n8n helpers wrapped the error. */
export function errorDetails(error: unknown): ErrorDetails {
	const candidates: IDataObject[] = [];
	let current: unknown = error;
	for (let depth = 0; depth < 3 && current && typeof current === 'object'; depth++) {
		candidates.push(current as IDataObject);
		current = (current as IDataObject).cause;
	}
	let status: number | undefined;
	let headers: Record<string, unknown> = {};
	let body: IDataObject | undefined;
	for (const candidate of candidates) {
		const response = asObject(candidate.response);
		const values = [
			response?.status,
			response?.statusCode,
			candidate.httpCode,
			candidate.statusCode,
		];
		for (const value of values) {
			const number = Number(value);
			if (status === undefined && Number.isInteger(number) && number >= 100) status = number;
		}
		if (response?.headers && Object.keys(headers).length === 0) {
			headers = response.headers as Record<string, unknown>;
		}
		body ??= asObject(response?.data) ?? asObject(response?.body);
	}
	return { status, headers, body };
}

function header(headers: Record<string, unknown>, name: string): string | undefined {
	for (const [key, value] of Object.entries(headers)) {
		if (key.toLowerCase() === name) return Array.isArray(value) ? String(value[0]) : String(value);
	}
	return undefined;
}

/** Seconds to wait before retry `attempt` (0-based): Retry-After, or 0.5 s, 1 s, 2 s ... */
export function retryDelaySeconds(headers: Record<string, unknown>, attempt: number): number {
	const retryAfter = Number(header(headers, 'retry-after'));
	if (Number.isFinite(retryAfter) && retryAfter >= 0) return retryAfter;
	return Math.min(0.5 * 2 ** attempt, 8);
}

function errorCode(body: IDataObject | undefined): string | undefined {
	const error = asObject(body?.error);
	if (error?.code) return String(error.code);
	if (typeof body?.error === 'string') return body.error;
	return undefined;
}

function errorMessage(body: IDataObject | undefined): string | undefined {
	const error = asObject(body?.error);
	return (
		(error?.message as string | undefined) ??
		(body?.message as string | undefined) ??
		(body?.error_description as string | undefined)
	);
}

function hint(
	status: number | undefined,
	code: string | undefined,
	message: string | undefined,
): string {
	if (status === 401) {
		return 'The API key or OAuth client is wrong, revoked or inactive, or belongs to the other API (rsk_ keys: Partner API; csk_ keys: Company API).';
	}
	if (code === 'API_NOT_INCLUDED') return 'API access is not part of the plan.';
	if (status === 403 && message?.includes('scope')) {
		return 'Add the scope named in the message to the API key or OAuth client.';
	}
	if (status === 429)
		return 'More than 60 requests a minute for this credential. Wait and try again.';
	return '';
}

function apiError(
	context: IExecuteFunctions,
	error: unknown,
	details: ErrorDetails,
	itemIndex: number,
): NodeApiError {
	const code = errorCode(details.body);
	const message = errorMessage(details.body);
	const fields = asObject(details.body?.errors) ?? asObject(asObject(details.body?.error)?.details);
	const description = [
		hint(details.status, code, message),
		fields ? `Fields: ${JSON.stringify(fields)}` : '',
		code ? `Error code: ${code}` : '',
	]
		.filter(Boolean)
		.join(' ');
	return new NodeApiError(
		context.getNode(),
		(details.body ?? (error as JsonObject)) as JsonObject,
		{
			message: message ? `empowsec: ${message}` : undefined,
			description: description || undefined,
			httpCode: details.status ? String(details.status) : undefined,
			itemIndex,
		},
	);
}

/** One API request with the node's credential, retried on 429 (and 5xx for idempotent methods). */
export async function empowSecRequest(
	this: IExecuteFunctions,
	plan: Pick<RequestPlan, 'method' | 'path' | 'qs' | 'body' | 'invitationIsResult'>,
	itemIndex: number,
): Promise<IDataObject> {
	const authentication = this.getNodeParameter('authentication', itemIndex, 'apiKey') as string;
	const credentialType = credentialTypeOf(authentication);
	const credentials = await this.getCredentials(credentialType, itemIndex);
	let baseUrl: string;
	try {
		baseUrl = baseUrlOf(credentials.baseUrl);
	} catch (error) {
		throw new NodeOperationError(this.getNode(), (error as Error).message, { itemIndex });
	}
	const options: IHttpRequestOptions = {
		method: plan.method,
		url: `${baseUrl}${plan.path}`,
		headers: { Accept: 'application/json' },
		json: true,
		timeout: 30000,
	};
	if (plan.qs && Object.keys(plan.qs).length > 0) options.qs = plan.qs;
	if (plan.body !== undefined) options.body = plan.body;

	for (let attempt = 0; ; attempt++) {
		try {
			return ((await this.helpers.httpRequestWithAuthentication.call(
				this,
				credentialType,
				options,
			)) ?? {}) as IDataObject;
		} catch (error) {
			const details = errorDetails(error);
			const retryable =
				details.status === 429 ||
				(details.status !== undefined && details.status >= 500 && IDEMPOTENT.has(plan.method));
			if (retryable && attempt < MAX_RETRIES) {
				const wait = retryDelaySeconds(details.headers, attempt);
				if (wait <= MAX_RETRY_WAIT_SECONDS) {
					await sleep(wait * 1000);
					continue;
				}
			}
			if (
				plan.invitationIsResult &&
				details.status === 422 &&
				errorCode(details.body) === 'INVITATION_SENT'
			) {
				return details.body as IDataObject;
			}
			throw apiError(this, error, details, itemIndex);
		}
	}
}

/** Every item of a paginated list, page by page (100 per page), up to `limit` unless `returnAll`. */
export async function empowSecRequestAllItems(
	this: IExecuteFunctions,
	plan: RequestPlan,
	itemIndex: number,
): Promise<IDataObject[]> {
	const items: IDataObject[] = [];
	const limit = plan.returnAll ? Infinity : Math.max(1, plan.limit ?? 50);
	const perPage = Math.min(PAGE_SIZE, limit);
	for (let page = 1; ; page++) {
		const response = await empowSecRequest.call(
			this,
			{ ...plan, qs: { ...(plan.qs ?? {}), page, per_page: perPage } },
			itemIndex,
		);
		const data = Array.isArray(response.data) ? (response.data as IDataObject[]) : [];
		items.push(...data);
		const meta = asObject(response.meta);
		const lastPage = Number(meta?.last_page ?? page);
		if (items.length >= limit || data.length === 0 || page >= lastPage) break;
	}
	return plan.returnAll ? items : items.slice(0, limit);
}
