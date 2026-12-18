import type { IDataObject, INodeProperties, INodePropertyOptions } from 'n8n-workflow';
import { describe, expect, it } from 'vitest';

import { EmpowSec } from '../nodes/EmpowSec/EmpowSec.node';
import { buildRequest, OPERATION_IDS, type Api } from '../nodes/EmpowSec/requests';
import { resolveRef, specOperations } from './helpers.mjs';

/** Parameter values that fill every field and every collection option. */
const VALUES: IDataObject = {
	companyId: 101,
	userId: 7,
	lifecycleId: 5,
	connectorId: 7,
	name: 'Jane Example',
	contactEmail: 'it@example.com',
	email: 'jane@example.com',
	password: 'Example-Passw0rd',
	role: 'End User',
	seatLimitType: 'soft',
	seatLimit: 25,
	reason: 'Contract ended',
	returnAll: false,
	limit: 5,
	filters: {
		search: 'acme',
		status: 'active',
		role: 'End User',
		active: true,
		department: 'Sales',
		email: 'example.com',
		companyId: 101,
		capability: 'mail_security',
		eventType: 'mail.quarantine.released',
		severity: 'info',
		resourceType: 'quarantine_item',
		from: '2026-11-01',
		to: '2026-12-01',
	},
	additionalFields: {
		phone: '+1 555 0100',
		website: 'https://acme.example.com',
		industry: 'Retail',
		jobTitle: 'Engineer',
		department: 'IT',
		isActive: true,
		officeLocation: 'Remote',
		password: 'Example-Passw0rd',
		sendInvite: true,
	},
	updateFields: {
		name: 'Acme',
		contactEmail: 'it@example.com',
		phone: '',
		website: '',
		industry: 'Retail',
		seatLimit: 20,
		seatLimitType: 'hard',
		email: 'jane@example.com',
		jobTitle: '',
		department: 'IT',
		isActive: false,
		password: 'Example-Passw0rd',
		role: 'End User',
		officeLocation: '',
	},
	options: {
		startDate: '2026-09-01T00:00:00.000Z',
		endDate: '2026-11-30',
		splitByCompany: false,
		includeSummary: false,
	},
	governanceOptions: { from: '2026-11-01', to: '2026-11-30', mode: 'all' },
	exportOptions: {
		from: '2026-11-01',
		to: '2026-11-30',
		capability: 'mail_security',
		eventType: 'x',
		packId: 3,
	},
};

const get = (name: string, fallback?: unknown) => (name in VALUES ? VALUES[name] : fallback);

/** Partner and Company operations the node leaves out on purpose. */
const LEFT_OUT: Record<string, string> = {
	partnerIssueToken: 'the OAuth2 credential fetches tokens',
	companyIssueToken: 'the OAuth2 credential fetches tokens',
	partnerUpdateCompany: 'Update uses PATCH (partnerPatchCompany)',
	partnerUpdateUser: 'Update uses PATCH (partnerPatchUser)',
	companyBulkCreateUsers: 'n8n creates users item by item',
	companyListCompliancePacks: 'not in 0.1.0',
	companyGetControlEvidence: 'not in 0.1.0',
	companyCreateSiemConnector: 'connector secrets are entered in the EmpowSec app, not in workflows',
	companyUpdateSiemConnector: 'connector secrets are entered in the EmpowSec app, not in workflows',
	companyDeleteSiemConnector: 'not in 0.1.0',
	companyListSiemDeliveries: 'not in 0.1.0',
	companyRetrySiemDeliveries: 'not in 0.1.0',
	companyRetrySiemDelivery: 'not in 0.1.0',
	companyDownloadEvidenceExport: 'a binary file download; not in 0.1.0',
};

function pathPattern(path: string): RegExp {
	return new RegExp(`^${path.replace(/\{[^}]+\}/g, '[^/]+')}$`);
}

function queryNames(operation: IDataObject): Set<string> {
	const parameters = (operation.parameters ?? []) as IDataObject[];
	return new Set(
		parameters
			.map((parameter) => resolveRef(parameter))
			.filter((parameter) => parameter.in === 'query')
			.map((parameter) => String(parameter.name)),
	);
}

function schemaProperties(schema: IDataObject | undefined): Set<string> {
	const names = new Set<string>();
	const visit = (node: IDataObject | undefined) => {
		const resolved = node ? resolveRef(node) : undefined;
		if (!resolved) return;
		for (const key of Object.keys((resolved.properties ?? {}) as IDataObject)) names.add(key);
		for (const combined of ['allOf', 'anyOf', 'oneOf']) {
			for (const part of (resolved[combined] ?? []) as IDataObject[]) visit(part);
		}
	};
	visit(schema);
	return names;
}

function bodyNames(operation: IDataObject): Set<string> {
	const requestBody = resolveRef((operation.requestBody ?? {}) as IDataObject);
	const content = (requestBody.content ?? {}) as Record<string, IDataObject>;
	return schemaProperties(content['application/json']?.schema as IDataObject | undefined);
}

describe('spec parity', () => {
	const operations = specOperations();

	it.each(Object.entries(OPERATION_IDS))(
		'%s calls %s as the spec describes',
		(key, operationId) => {
			const [api, resource, operation] = key.split(':');
			const spec = operations.get(operationId);
			expect(spec, `${operationId} is not in the spec`).toBeDefined();
			const plan = buildRequest(api as Api, resource, operation, get);
			expect(plan.operationId).toBe(operationId);
			expect(plan.method).toBe(spec!.method);
			expect(plan.path).toMatch(pathPattern(spec!.path));

			const allowedQuery = queryNames(spec!.operation);
			const sentQuery = Object.keys(plan.qs ?? {});
			if (plan.paginate) sentQuery.push('page', 'per_page');
			for (const name of sentQuery) {
				expect(allowedQuery, `${operationId} has no query parameter "${name}"`).toContain(name);
			}

			const allowedBody = bodyNames(spec!.operation);
			for (const name of Object.keys(plan.body ?? {})) {
				expect(allowedBody, `${operationId} has no body field "${name}"`).toContain(name);
			}
			if (plan.body === undefined) {
				expect(['GET', 'DELETE', 'POST']).toContain(plan.method);
			}
		},
	);

	it('uses every Partner and Company operation of the spec, or says why not', () => {
		const used = new Set(Object.values(OPERATION_IDS));
		for (const operationId of operations.keys()) {
			if (!/^(partner|company)/.test(operationId)) continue;
			expect(
				used.has(operationId) || operationId in LEFT_OUT,
				`${operationId} is neither used nor left out`,
			).toBe(true);
		}
		for (const operationId of Object.keys(LEFT_OUT)) {
			expect(operations.has(operationId), `${operationId} is not in the spec`).toBe(true);
			expect(used.has(operationId), `${operationId} is used and left out`).toBe(false);
		}
	});

	it('offers exactly the operations of the operation table in the node UI', () => {
		const properties = new EmpowSec().description.properties;
		const offered = new Set<string>();
		const resources = properties.filter((property) => property.name === 'resource');
		const operationFields = properties.filter((property) => property.name === 'operation');
		for (const resourceField of resources) {
			const api = (resourceField.displayOptions?.show?.api as string[])[0];
			for (const resource of resourceField.options as INodePropertyOptions[]) {
				const field = operationFields.find((candidate: INodeProperties) =>
					(candidate.displayOptions?.show?.resource as string[]).includes(String(resource.value)),
				);
				expect(field, `no operations for ${String(resource.value)}`).toBeDefined();
				for (const operation of field!.options as INodePropertyOptions[]) {
					offered.add(`${api}:${String(resource.value)}:${String(operation.value)}`);
				}
			}
		}
		expect([...offered].sort()).toEqual(Object.keys(OPERATION_IDS).sort());
	});

	it('keeps resource values unique across both APIs', () => {
		const properties = new EmpowSec().description.properties;
		const values = properties
			.filter((property) => property.name === 'resource')
			.flatMap((property) =>
				(property.options as INodePropertyOptions[]).map((option) => option.value),
			);
		expect(new Set(values).size).toBe(values.length);
	});
});
