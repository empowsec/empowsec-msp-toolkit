import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import {
	NodeApiError,
	type IDataObject,
	type IExecuteFunctions,
	type IHttpRequestOptions,
	type INode,
	type JsonObject,
} from 'n8n-workflow';
import { vi } from 'vitest';
import { parse } from 'yaml';

export const SPEC_FILE = join(__dirname, '..', '..', 'spec', 'empowsec-api.yaml');

export interface SpecOperation {
	operationId: string;
	method: string;
	path: string;
	operation: IDataObject;
}

let spec: IDataObject | undefined;

export function loadSpec(): IDataObject {
	spec ??= parse(readFileSync(SPEC_FILE, 'utf8')) as IDataObject;
	return spec;
}

export function resolveRef<T>(value: T): T {
	let current: unknown = value;
	while (current && typeof current === 'object' && '$ref' in current) {
		const ref = String((current as IDataObject).$ref);
		current = ref
			.replace(/^#\//, '')
			.split('/')
			.reduce<unknown>((node, key) => (node as IDataObject)[key], loadSpec());
	}
	return current as T;
}

export function specOperations(): Map<string, SpecOperation> {
	const result = new Map<string, SpecOperation>();
	const paths = loadSpec().paths as Record<string, Record<string, IDataObject>>;
	for (const [path, item] of Object.entries(paths)) {
		for (const [method, operation] of Object.entries(item)) {
			if (!['get', 'post', 'put', 'patch', 'delete'].includes(method)) continue;
			const operationId = String(operation.operationId);
			result.set(operationId, { operationId, method: method.toUpperCase(), path, operation });
		}
	}
	return result;
}

export const NODE: INode = {
	id: 'node-1',
	name: 'EmpowSec',
	type: 'n8n-nodes-empowsec.empowSec',
	typeVersion: 1,
	position: [0, 0],
	parameters: {},
};

export const PARTNER_KEY = {
	apiKey: 'rsk_example_partner_key',
	baseUrl: 'https://app.empowsec.com',
};
export const COMPANY_KEY = {
	apiKey: 'csk_example_company_key',
	baseUrl: 'https://app.empowsec.com',
};

/** An error as n8n's request helper throws it: a NodeApiError around an HTTP client error. */
export function httpError(
	status: number,
	body: IDataObject,
	headers: IDataObject = {},
): NodeApiError {
	const cause = Object.assign(new Error(`Request failed with status code ${status}`), {
		response: { status, headers, data: body },
	});
	return new NodeApiError(NODE, cause as unknown as JsonObject);
}

export interface Call {
	credentialType: string;
	options: IHttpRequestOptions;
}

export interface MockOptions {
	params: IDataObject | IDataObject[];
	credentials?: IDataObject;
	responses?: unknown[];
	continueOnFail?: boolean;
}

/** IExecuteFunctions with the node parameters, a credential and queued answers (an Error is thrown). */
export function mockContext(options: MockOptions) {
	const perItem = Array.isArray(options.params) ? options.params : [options.params];
	const queue = [...(options.responses ?? [])];
	const calls: Call[] = [];
	const credentialTypes: string[] = [];
	const httpRequestWithAuthentication = vi.fn(
		async (credentialType: string, request: IHttpRequestOptions) => {
			calls.push({ credentialType, options: structuredClone(request) });
			if (queue.length === 0)
				throw new Error(`Unexpected request: ${request.method} ${request.url}`);
			const answer = queue.shift();
			if (answer instanceof Error) throw answer;
			return answer;
		},
	);
	const context = {
		getInputData: () => perItem.map(() => ({ json: {} })),
		getNode: () => NODE,
		getNodeParameter: (name: string, itemIndex: number, fallback?: unknown) => {
			const params = perItem[itemIndex] ?? perItem[0];
			if (name in params) return params[name];
			if (fallback !== undefined) return fallback;
			throw new Error(`Missing parameter "${name}"`);
		},
		getCredentials: async (credentialType: string) => {
			credentialTypes.push(credentialType);
			return options.credentials ?? PARTNER_KEY;
		},
		continueOnFail: () => options.continueOnFail ?? false,
		helpers: { httpRequestWithAuthentication },
	};
	return {
		context: context as unknown as IExecuteFunctions,
		calls,
		credentialTypes,
		remaining: () => queue.length,
	};
}
