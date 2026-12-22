# Autotask

How to reconcile empowsec seats with Autotask contracts and bring empowsec usage into Autotask
billing with `empowsec-msp`.

**Version 0.1.0 does not call the Autotask API.** It works with CSV files you export from and import
into Autotask. Menu names differ between versions and your configuration.

## 1. Set up the mapping

In Autotask, empowsec is usually billed as a **service** (units) on a recurring service **contract**
of each organization (account). Note for each client:

| Autotask | Mapping file key |
|---|---|
| Organization (account) ID, or your account number | `psa_id` |
| Organization (account) name | `psa_name` (only if it differs from the name in empowsec) |
| Service name or code of empowsec | `product_code` (or `default_product_code`) |
| Contract name | `agreement` |

```yaml
default_product_code: empowsec Security Awareness
quantity: seats_used
companies:
  101:
    psa_id: "29684512"
    psa_name: "Acme Example Limited"
    agreement: "Managed Services 2026"
```

## 2. Export the contracted seats

You need one row per organization (or per contract service) with the organization and the units of
the empowsec service. Common ways:

- a **LiveReport** or report on contract services (units), filtered to the empowsec service, with
  organization ID, organization name, contract name and units, exported as CSV;
- or the services of each contract, exported from the contract, for a small number of clients.

Save the result as `psa-seats.csv`. Column names such as `Account Name`, `Account ID` and `Units` are
detected automatically:

```csv
Account Name,Account ID,Contract,Service,Units
Acme Example Limited,29684512,Managed Services 2026,empowsec Security Awareness,50
```

Other names: name them with `--company-column`, `--psa-id-column` and `--seats-column`. Several
services of the same organization are added up.

## 3. Reconcile

```bash
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml --apply
```

`over_contract = true` means the client uses more seats than the contract covers: adjust the units
of the contract service in Autotask, or lower the use.

## 4. Export usage and bring it into billing

```bash
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
```

| Usage CSV column | Autotask field |
|---|---|
| `psa_id` / `psa_name` | Organization (account) |
| `agreement` | Contract |
| `product_code` | Service (or the product of a charge) |
| `quantity` | Units of the contract service, or quantity of a charge |
| `billing_month` | Effective date of the unit change, or charge description |

Ways to apply it:

- **Contract service units**: adjust the units of the empowsec service on each contract to
  `quantity`, effective from the billing month, before the billing run. Autotask records unit changes
  with an effective date, so earlier periods stay as they were invoiced.
- **Charges**: add a contract or ticket **charge** for overage. If your instance uses the Autotask
  data import for charges, map the columns as in the table above.

Choose the quantity rule per client in the mapping file: `seats_used`, `seat_limit`, `max` (soft
limits with overage) or `active_users`.

## Automation

Run the export from a scheduled task (cron, Windows Task Scheduler or your RMM) on the same day every
month, with the API key in an environment variable or the OS keyring of the account that runs it.
