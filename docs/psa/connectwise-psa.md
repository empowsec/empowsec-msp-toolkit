# ConnectWise PSA

How to reconcile empowsec seats with ConnectWise PSA agreements and bring empowsec usage into
ConnectWise PSA billing with `empowsec-msp`.

**Version 0.1.0 does not call the ConnectWise PSA API.** It works with CSV files you export from and
import into ConnectWise PSA. Menu names differ between versions and your configuration.

## 1. Set up the mapping

In ConnectWise PSA, empowsec is usually billed as a product **addition** on a recurring
**agreement** of each company. Note for each client:

| ConnectWise PSA | Mapping file key |
|---|---|
| Company ID (the short identifier of the company) | `psa_id` |
| Company name | `psa_name` (only if it differs from the name in empowsec) |
| Product ID of the empowsec addition | `product_code` (or `default_product_code`) |
| Agreement name | `agreement` |

```yaml
default_product_code: EMPOWSEC-SAT
quantity: seats_used
companies:
  101:
    psa_id: "AcmeExample"
    psa_name: "Acme Example Limited"
    agreement: "Managed Security"
```

## 2. Export the contracted seats

You need one row per company (or per addition) with the company and the quantity of the empowsec
addition. Common ways:

- a **report** (Report Writer or a custom report) on agreement additions, filtered to the empowsec
  product, with the columns company ID, company name, agreement name and quantity, exported as CSV;
- or the agreement additions of each agreement, exported from the list view, for a small number of
  clients.

Save the result as `psa-seats.csv`. `Company` and `Quantity` are detected automatically; name the
company ID column with `--psa-id-column "Company ID"`:

```csv
Company,Company ID,Agreement,Product,Quantity
Acme Example Limited,AcmeExample,Managed Security,EMPOWSEC-SAT,50.00
```

Other names: name them with `--company-column`, `--psa-id-column` and `--seats-column`. Several
additions of the same company are added up; `50.00` is read as 50.

## 3. Reconcile

```bash
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml --psa-id-column "Company ID"
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml --psa-id-column "Company ID" --apply
```

`over_contract = true` means the client uses more seats than the agreement covers: raise the
addition quantity in ConnectWise PSA, or lower the use.

## 4. Export usage and bring it into billing

```bash
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
```

| Usage CSV column | ConnectWise PSA field |
|---|---|
| `psa_id` / `psa_name` | Company |
| `agreement` | Agreement |
| `product_code` | Product ID of the addition |
| `quantity` | Quantity of the addition (or of a one-off product line for overage) |
| `billing_month` | Description or effective date of the change |

Ways to apply it:

- **Agreement additions**: set the quantity of the empowsec addition on each agreement to `quantity`
  before the agreement invoices are generated. With few clients this is quick to do by hand from the
  CSV; with many, use whatever import or automation your PSA administrator already uses for
  agreement additions.
- **Overage only**: keep the agreement quantity at the contracted seats and add a product line for
  the difference (`quantity` with `--quantity seats_used` minus the contracted seats) to the
  invoice or a billable ticket.

Choose the quantity rule per client in the mapping file: `seats_used` (pay per use), `seat_limit`
(pay per allocation), `max` (soft limits with overage) or `active_users`.

## Automation

Run the export from a scheduled task (cron, Windows Task Scheduler or your RMM) on the same day every
month, with the API key in an environment variable or the OS keyring of the account that runs it.
