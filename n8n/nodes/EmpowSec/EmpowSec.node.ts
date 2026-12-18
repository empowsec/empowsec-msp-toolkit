import {
	NodeApiError,
	NodeConnectionTypes,
	NodeOperationError,
	type IDataObject,
	type IExecuteFunctions,
	type INode,
	type INodeExecutionData,
	type INodeType,
	type INodeTypeDescription,
} from 'n8n-workflow';

import { companyFields, companyOperations, companyResource } from './descriptions/company';
import { partnerFields, partnerOperations, partnerResource } from './descriptions/partner';
import { buildRequest, RequestBuildError, type Api, type RequestPlan } from './requests';
import {
	credentialApi,
	credentialTypeOf,
	empowSecRequest,
	empowSecRequestAllItems,
} from './transport';

/** The error as n8n shows it: API errors as they are, everything else as an operation error of the item. */
export function toNodeError(
	node: INode,
	error: unknown,
	itemIndex: number,
): NodeApiError | NodeOperationError {
	if (error instanceof NodeApiError || error instanceof NodeOperationError) return error;
	if (error instanceof RequestBuildError)
		return new NodeOperationError(node, error.message, { itemIndex });
	return new NodeOperationError(node, error as Error, { itemIndex });
}

/** Output items of one answer, as the plan says. */
export function toItems(plan: RequestPlan, response: IDataObject): IDataObject[] {
	switch (plan.output) {
		case 'message':
			return [{ success: true, message: response.message ?? null }];
		case 'list':
			return Array.isArray(response.data) ? (response.data as IDataObject[]) : [];
		case 'split': {
			const data = (response.data ?? {}) as IDataObject;
			const rows = Array.isArray(data[plan.splitKey ?? ''])
				? (data[plan.splitKey ?? ''] as IDataObject[])
				: [];
			const range = data.date_range as IDataObject | undefined;
			return rows.map((row) => (range ? { ...row, date_range: range } : row));
		}
		default: {
			if (response.status === 'invitation_sent') {
				return [
					{ status: response.status, message: response.message, invitation: response.invitation },
				];
			}
			const data = response.data;
			const item =
				data && typeof data === 'object' && !Array.isArray(data) ? (data as IDataObject) : response;
			return [
				response.message && item !== response ? { ...item, message: response.message } : item,
			];
		}
	}
}

export class EmpowSec implements INodeType {
	description: INodeTypeDescription = {
		displayName: 'EmpowSec',
		name: 'empowSec',
		icon: { light: 'file:../../icons/empowsec.svg', dark: 'file:../../icons/empowsec.dark.svg' },
		group: ['transform'],
		version: 1,
		subtitle: '={{$parameter["operation"] + ": " + $parameter["resource"]}}',
		description:
			'Manage client companies, seats and users, and read training, phishing and governance data in EmpowSec',
		defaults: {
			name: 'EmpowSec',
		},
		usableAsTool: true,
		inputs: [NodeConnectionTypes.Main],
		outputs: [NodeConnectionTypes.Main],
		credentials: [
			{
				name: 'empowSecApi',
				required: true,
				displayOptions: { show: { authentication: ['apiKey'] } },
			},
			{
				name: 'empowSecOAuth2Api',
				required: true,
				displayOptions: { show: { authentication: ['oAuth2'] } },
			},
		],
		properties: [
			{
				displayName: 'Authentication',
				name: 'authentication',
				type: 'options',
				options: [
					{ name: 'API Key', value: 'apiKey' },
					{ name: 'OAuth2', value: 'oAuth2' },
				],
				default: 'apiKey',
			},
			{
				displayName: 'API',
				name: 'api',
				type: 'options',
				noDataExpression: true,
				required: true,
				options: [
					{
						name: 'Company API',
						value: 'company',
						description:
							'One organization: users, training, phishing and governance data (csk_ keys)',
					},
					{
						name: 'Partner API',
						value: 'partner',
						description:
							'MSPs and resellers: client companies, seats, users and reports (rsk_ keys)',
					},
				],
				default: 'partner',
			},
			partnerResource,
			companyResource,
			...partnerOperations,
			...companyOperations,
			...partnerFields,
			...companyFields,
		],
	};

	async execute(this: IExecuteFunctions): Promise<INodeExecutionData[][]> {
		const items = this.getInputData();
		const returnData: INodeExecutionData[] = [];
		const api = this.getNodeParameter('api', 0) as Api;
		const authentication = this.getNodeParameter('authentication', 0, 'apiKey') as string;
		const credentialType = credentialTypeOf(authentication);
		const credentials = await this.getCredentials(credentialType);
		const credentialFor = credentialApi(credentialType, credentials);
		if (credentialFor !== undefined && credentialFor !== api) {
			const names = { partner: 'Partner API', company: 'Company API' };
			throw new NodeOperationError(
				this.getNode(),
				`The credential is for the ${names[credentialFor]}, but the node is set to the ${names[api]}`,
				{
					description:
						'Partner API keys start with rsk_, Company API keys with csk_. Choose the matching API in the node, or another credential.',
				},
			);
		}

		for (let itemIndex = 0; itemIndex < items.length; itemIndex++) {
			try {
				const resource = this.getNodeParameter('resource', itemIndex) as string;
				const operation = this.getNodeParameter('operation', itemIndex) as string;
				const plan = buildRequest(api, resource, operation, (name, fallback) =>
					this.getNodeParameter(name, itemIndex, fallback),
				);
				const results = plan.paginate
					? await empowSecRequestAllItems.call(this, plan, itemIndex)
					: toItems(plan, await empowSecRequest.call(this, plan, itemIndex));
				for (const json of results) {
					returnData.push({ json, pairedItem: { item: itemIndex } });
				}
			} catch (error) {
				const nodeError = toNodeError(this.getNode(), error, itemIndex);
				if (this.continueOnFail()) {
					returnData.push({
						json: { error: nodeError.message },
						pairedItem: { item: itemIndex },
					});
					continue;
				}
				throw nodeError;
			}
		}
		return [returnData];
	}
}
