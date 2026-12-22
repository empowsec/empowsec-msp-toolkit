import type {
	IAuthenticateGeneric,
	Icon,
	ICredentialTestRequest,
	ICredentialType,
	INodeProperties,
} from 'n8n-workflow';

/**
 * An empowsec API key: a Partner API key (rsk_...) or a Company API key (csk_...).
 * The key decides which API the node may call; the scopes of the key decide which operations.
 */
export class EmpowSecApi implements ICredentialType {
	name = 'empowSecApi';

	// eslint-disable-next-line n8n-nodes-base/cred-class-field-display-name-miscased -- the brand is written in lowercase
	displayName = 'empowsec API';

	icon: Icon = { light: 'file:../icons/empowsec.svg', dark: 'file:../icons/empowsec.dark.svg' };

	documentationUrl = 'https://github.com/empowsec/empowsec-msp-toolkit/tree/main/n8n#credentials';

	properties: INodeProperties[] = [
		{
			displayName: 'API Key',
			name: 'apiKey',
			type: 'string',
			typeOptions: { password: true },
			default: '',
			required: true,
			description:
				'A Partner API key (rsk_...) from the partner portal (API Access), or a Company API key (csk_...) from the API page of the company settings',
		},
		{
			displayName: 'Base URL',
			name: 'baseUrl',
			type: 'string',
			default: 'https://app.empowsec.com',
			description: 'The empowsec API origin. Change it only when empowsec support asks you to.',
		},
	];

	authenticate: IAuthenticateGeneric = {
		type: 'generic',
		properties: {
			headers: {
				Authorization: '=Bearer {{$credentials.apiKey}}',
			},
		},
	};

	/**
	 * Lists one company (Partner API key) or one user (Company API key): the test needs the scope
	 * companies:read or users:read.
	 */
	test: ICredentialTestRequest = {
		request: {
			baseURL: '={{$credentials.baseUrl.replace(/\\/+$/, "")}}',
			url: '={{$credentials.apiKey.trim().startsWith("csk_") ? "/api/v1/company/users" : "/api/v1/reseller/companies"}}',
			method: 'GET',
			qs: { per_page: 1 },
			headers: { Accept: 'application/json' },
		},
	};
}
