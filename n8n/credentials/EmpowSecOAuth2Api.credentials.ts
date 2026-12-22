import type { Icon, ICredentialType, INodeProperties } from 'n8n-workflow';

/**
 * An empowsec OAuth client (client credentials grant). n8n fetches the access token from
 * /api/v1/reseller/oauth/token (Partner API) or /api/v1/company/oauth/token (Company API) and renews it.
 */
export class EmpowSecOAuth2Api implements ICredentialType {
	name = 'empowSecOAuth2Api';

	extends = ['oAuth2Api'];

	// eslint-disable-next-line n8n-nodes-base/cred-class-field-display-name-miscased -- the brand is written in lowercase
	displayName = 'empowsec OAuth2 API';

	icon: Icon = { light: 'file:../icons/empowsec.svg', dark: 'file:../icons/empowsec.dark.svg' };

	documentationUrl = 'https://github.com/empowsec/empowsec-msp-toolkit/tree/main/n8n#credentials';

	properties: INodeProperties[] = [
		{
			displayName: 'API',
			name: 'api',
			type: 'options',
			options: [
				{
					name: 'Partner API',
					value: 'partner',
					description: 'OAuth client from the partner portal (API Access)',
				},
				{
					name: 'Company API',
					value: 'company',
					description: 'OAuth client from the API page of the company settings',
				},
			],
			default: 'partner',
		},
		{
			displayName: 'Base URL',
			name: 'baseUrl',
			type: 'string',
			default: 'https://app.empowsec.com',
			description: 'The empowsec API origin. Change it only when empowsec support asks you to.',
		},
		{
			displayName: 'Grant Type',
			name: 'grantType',
			type: 'hidden',
			default: 'clientCredentials',
		},
		{
			displayName: 'Access Token URL',
			name: 'accessTokenUrl',
			type: 'hidden',
			default:
				'={{$self["baseUrl"].replace(/\\/+$/, "")}}/api/v1/{{$self["api"] === "company" ? "company" : "reseller"}}/oauth/token',
		},
		{
			displayName: 'Scope',
			name: 'scope',
			type: 'string',
			default: '',
			description:
				'Space-separated scopes to request, for example "companies:read seats:read". Leave empty for every scope of the OAuth client.',
		},
		{
			displayName: 'Auth URI Query Parameters',
			name: 'authQueryParameters',
			type: 'hidden',
			default: '',
		},
		{
			displayName: 'Authentication',
			name: 'authentication',
			type: 'hidden',
			default: 'body',
		},
	];
}
