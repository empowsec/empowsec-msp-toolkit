# PSA guides

These guides show how to use `empowsec-msp` with a PSA (professional services automation) tool:

- [ConnectWise PSA](connectwise-psa.md)
- [Autotask](autotask.md)
- [HaloPSA](halopsa.md)

The same two file-based workflows work with any PSA that can export and import CSV files:

1. **Seat reconciliation**: export the contracted seats per client from the PSA as CSV, then
   `empowsec-msp seats reconcile --from seats.csv` compares them with the empowsec seat allocations
   and, with `--apply`, sets empowsec to the PSA figures.
2. **Usage billing**: `empowsec-msp usage export` writes one line per client with the billable
   quantity and your PSA product code; you import that file in the PSA as billable lines or update
   the recurring quantities from it.

**Version 0.1.0 does not call any PSA API.** It reads and writes CSV files only; you export and import
them in the PSA yourself. Your PSA credentials never reach this tool.

Menu names and import features differ between PSA versions, editions and your own configuration. The
guides name the usual places; your PSA administrator knows where they are in your instance.

## The mapping file

All guides use one mapping file that links empowsec company IDs to the client IDs and names in the
PSA, the product code to bill, and the quantity rule. See
[The mapping file](../../cli/README.md#the-mapping-file) and the
[example](../../cli/examples/mapping.yaml). Find the empowsec company IDs with:

```bash
empowsec-msp companies list
```

## A monthly routine

```bash
# 1. Contract changes: make empowsec match the PSA (review first, then apply)
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml --apply

# 2. Billing: the usage of every client, with PSA codes
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
```

The usage report is a snapshot of the moment you run it; it has no date range. Run the export at the
same time every month (for example on the 1st for the previous month) and keep the files.
