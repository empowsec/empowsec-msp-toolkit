import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { EmpowSecApi } from '../credentials/EmpowSecApi.credentials';
import { EmpowSecOAuth2Api } from '../credentials/EmpowSecOAuth2Api.credentials';
import { EmpowSec } from '../nodes/EmpowSec/EmpowSec.node';
import { baseUrlOf, credentialApi, retryDelaySeconds } from '../nodes/EmpowSec/transport';

const ROOT = join(__dirname, '..');
interface PackageJson {
	name: string;
	license: string;
	author: Record<string, string>;
	repository: { url: string };
	keywords: string[];
	dependencies?: Record<string, string>;
	n8n: { credentials: string[]; nodes: string[] };
}

const pkg = JSON.parse(readFileSync(join(ROOT, 'package.json'), 'utf8')) as PackageJson;

describe('package', () => {
	it('names the company as author and the public repository', () => {
		expect(pkg.name).toBe('n8n-nodes-empowsec');
		expect(pkg.license).toBe('MIT');
		expect(pkg.author).toEqual({
			name: 'EmpowSec Corporation',
			email: 'support@empowsec.com',
			url: 'https://empowsec.com',
		});
		expect(pkg.repository.url).toBe('git+https://github.com/empowsec/empowsec-msp-toolkit.git');
		expect(pkg.keywords).toContain('n8n-community-node-package');
	});

	it('has no runtime dependencies', () => {
		expect(pkg.dependencies ?? {}).toEqual({});
	});

	it('registers sources for every credential and node', () => {
		const entries = [...pkg.n8n.credentials, ...pkg.n8n.nodes] as string[];
		for (const entry of entries) {
			const source = entry.replace(/^dist\//, '').replace(/\.js$/, '.ts');
			expect(existsSync(join(ROOT, source)), source).toBe(true);
		}
	});

	it('ships the icons and the codex file', () => {
		expect(existsSync(join(ROOT, 'icons', 'empowsec.svg'))).toBe(true);
		expect(existsSync(join(ROOT, 'icons', 'empowsec.dark.svg'))).toBe(true);
		const codex = JSON.parse(
			readFileSync(join(ROOT, 'nodes', 'EmpowSec', 'EmpowSec.node.json'), 'utf8'),
		);
		expect(codex.node).toBe('n8n-nodes-empowsec.empowSec');
	});
});

describe('credentials', () => {
	it('sends the API key as a bearer token', () => {
		const credential = new EmpowSecApi();
		expect(credential.name).toBe('empowSecApi');
		expect(credential.authenticate).toEqual({
			type: 'generic',
			properties: { headers: { Authorization: '=Bearer {{$credentials.apiKey}}' } },
		});
		const apiKey = credential.properties.find((property) => property.name === 'apiKey');
		expect(apiKey?.typeOptions?.password).toBe(true);
		expect(credential.test.request.url).toContain('/api/v1/company/users');
		expect(credential.test.request.url).toContain('/api/v1/reseller/companies');
	});

	it('uses the client credentials grant for OAuth2', () => {
		const credential = new EmpowSecOAuth2Api();
		expect(credential.name).toBe('empowSecOAuth2Api');
		expect(credential.extends).toEqual(['oAuth2Api']);
		const defaults = Object.fromEntries(
			credential.properties.map((property) => [property.name, property.default]),
		);
		expect(defaults.grantType).toBe('clientCredentials');
		expect(defaults.authentication).toBe('body');
		expect(String(defaults.accessTokenUrl)).toContain('/oauth/token');
	});

	it('are the credentials of the node', () => {
		const names = (new EmpowSec().description.credentials ?? []).map(
			(credential) => credential.name,
		);
		expect(names).toEqual(['empowSecApi', 'empowSecOAuth2Api']);
	});
});

describe('transport helpers', () => {
	it('normalizes the base URL', () => {
		expect(baseUrlOf(undefined)).toBe('https://app.empowsec.com');
		expect(baseUrlOf(' https://app.empowsec.com// ')).toBe('https://app.empowsec.com');
		expect(baseUrlOf('http://127.0.0.1:9000')).toBe('http://127.0.0.1:9000');
		expect(() => baseUrlOf('https://app.empowsec.com/api')).toThrow('not a valid origin');
		expect(() => baseUrlOf('ftp://example.com')).toThrow('not a valid origin');
	});

	it('tells the API from the credential', () => {
		expect(credentialApi('empowSecApi', { apiKey: 'rsk_x' })).toBe('partner');
		expect(credentialApi('empowSecApi', { apiKey: ' csk_x' })).toBe('company');
		expect(credentialApi('empowSecApi', { apiKey: 'other' })).toBeUndefined();
		expect(credentialApi('empowSecOAuth2Api', {})).toBe('partner');
	});

	it('honours Retry-After and backs off without it', () => {
		expect(retryDelaySeconds({ 'Retry-After': '7' }, 0)).toBe(7);
		expect(retryDelaySeconds({ 'retry-after': ['2'] }, 0)).toBe(2);
		expect(retryDelaySeconds({}, 0)).toBe(0.5);
		expect(retryDelaySeconds({}, 1)).toBe(1);
		expect(retryDelaySeconds({ 'retry-after': 'soon' }, 10)).toBe(8);
	});
});
