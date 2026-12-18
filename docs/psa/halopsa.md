# HaloPSA

How to reconcile EmpowSec seats with HaloPSA contracts or recurring invoices and bring EmpowSec usage
into HaloPSA billing with `empowsec-msp`.

**Version 0.1.0 does not call the HaloPSA API.** It works with CSV files you export from and import
into HaloPSA. Menu names differ between versions and your configuration.

## 1. Set up the mapping

In HaloPSA, EmpowSec is usually billed as a line of a **recurring invoice** (or a contract) of each
customer, with an **item** for the EmpowSec service. Note for each client:

| HaloPSA | Mapping file key |
|---|---|
| Customer ID or customer reference | `psa_id` |
| Customer name | `psa_name` (only if it differs from the name in EmpowSec) |
| Item code (or item name) of EmpowSec | `product_code` (or `default_product_code`) |
| Contract reference or recurring invoice name | `agreement` |

```yaml
default_product_code: EMPOWSEC-SAT
quantity: seats_used
companies:
  101:
    psa_id: "1042"
    psa_name: "Acme Example Limited"
    agreement: "Managed Security"
```

## 2. Export the contracted seats

You need one row per customer (or per recurring invoice line) with the customer and the quantity of
the EmpowSec item. Common ways:

- a **report** on recurring invoice lines (or contract lines), filtered to the EmpowSec item, with
  customer ID, customer name, contract and quantity, exported as CSV;
- or the recurring invoice lines exported from the list view, for a small number of clients.

Save the result as `psa-seats.csv`. Column names such as `Customer`, `Customer ID` and `Quantity` are
detected automatically:

```csv
Customer,Customer ID,Contract,Item,Quantity
Acme Example Limited,1042,Managed Security,EMPOWSEC-SAT,50
```

Other names: name them with `--company-column`, `--psa-id-column` and `--seats-column`. Several lines
of the same customer are added up.

## 3. Reconcile

```bash
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml --apply
```

`over_contract = true` means the client uses more seats than the contract covers: raise the quantity
in HaloPSA, or lower the use.

## 4. Export usage and bring it into billing

```bash
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
```

| Usage CSV column | HaloPSA field |
|---|---|
| `psa_id` / `psa_name` | Customer |
| `agreement` | Contract or recurring invoice |
| `product_code` | Item |
| `quantity` | Quantity of the recurring invoice line |
| `billing_month` | Line description |

Ways to apply it:

- **Recurring invoice lines**: set the quantity of the EmpowSec line of each recurring invoice to
  `quantity` before the invoices are generated. If your instance uses HaloPSA's data import for
  recurring invoice lines, map the columns as in the table above; otherwise update the lines by hand
  from the CSV.
- **Overage**: keep the contracted quantity and add an invoice line for the difference.

Choose the quantity rule per client in the mapping file: `seats_used`, `seat_limit`, `max` (soft
limits with overage) or `active_users`.

## Automation

Run the export from a scheduled task (cron, Windows Task Scheduler or your RMM) on the same day every
month, with the API key in an environment variable or the OS keyring of the account that runs it.
