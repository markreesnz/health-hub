## 1.0.26
- Verify Finance 2.0.37. Manual holding descriptions name each term deposit by maturity date.

## 1.0.25
- Verify Finance 2.0.36. Plan totals include the Bucket 1 in-transit placeholder (`cash_bucket_sharesies_in_transit`), counting only what hasn't landed.

## 1.0.24
- New edit operation `set_manual_holding` (preview, apply, receipt, undo): sets one of the app's manual holdings — `gentrack_shares` (whole shares), `b1_td6`, `b1_td12` (dollars) — and stamps `manualUpdatedAt`. Unknown fields, negative or non-numeric values are refused, and so are feed-driven fields (`b1_float`, `b2_balance`, `ks_balance`, `conservative_balance`, `gentrack_price`), which the next sync would overwrite.
- Every applied edit now first writes a full copy of the dataset to `/share/finance_connector/edit-backups` (newest 30 kept); the receipt records the file.

## 1.0.23
- Verify Finance 2.0.35 (Recent activity colouring; no data changes).

## 1.0.22
- Verify Finance 2.0.34 (Forecast reset; no data shape changes).

## 1.0.21
- Verify Finance 2.0.33 (Kids account handling; no data changes).

## 1.0.20
- Verify Finance 2.0.32 (version fix; no data changes).

## 1.0.19
- Verify Finance 2.0.31 (Forecast tab; no change to saved data shape).

## 1.0.18

- Verify Finance 2.0.30 (Family tab redesign; no data or calculation changes).

## 1.0.17

- Verify Finance 2.0.29 (matches the Sharesies Kids account as the family set-aside).

## 1.0.16

- Verify Finance 2.0.28. The family set-aside account is still reported (family_set_aside_account) but no longer included in the plan totals.

## 1.0.15

- Verify Finance 2.0.27. Adds the excluded category Family set-aside and includes the family Sharesies account balance in plan totals (family_set_aside_account).

## 1.0.14

- Verify Finance 2.0.26 (Sharesies Save accounts from the bank feed).

## 1.0.13

- Verify Finance 2.0.25 (Sharesies balances entered by hand; cash float includes the Simplicity Cash Fund).

## 1.0.12

- Verify Finance 2.0.24 (removes a duplicate card; no data or calculation changes).

## 1.0.11

- Verify Finance 2.0.23 (Budget tracker panel and chart animation; no data or calculation changes).

## 1.0.10

- Verify Finance 2.0.22 (the Family commitments card moved to its own tab; no data or calculation changes).

## 1.0.9

- Verify Finance 2.0.21. The app adds the Family commitments card and scheduled budget changes; transactions, spending and save paths are unchanged.

## 1.0.8

- Verify Finance 2.0.20 and treat School fees as a one-off category, outside core spending, matching the app.

## 1.0.7

- Fix the add-on version, which had stayed at 1.0.3 through releases 1.0.4 to 1.0.6, so Home Assistant never offered those updates.
- Verify Finance 2.0.19. The app change only delays background redraws while a dropdown or field is in use; data, spending, sync and save paths are unchanged.

## 1.0.6

- Verify Finance 2.0.18. The app changes only remove the Copy current numbers button and lay out the Spending headroom labels; data, spending, sync and save paths are unchanged.

## 1.0.5

- Verify Finance 2.0.17. The app change is limited to how the Balance history chart is drawn; data, spending, sync and save paths are unchanged.

## 1.0.4

- Verify Finance 2.0.16. The app changes only how a transfer to Simplicity in transit is shown and cleared; spending, budgets, sync and save paths are unchanged.

## 1.0.3

- Verify Finance 2.0.15 (the app's code changed, so summaries and refresh were refusing to run). Reviewed against the app diff: the only behaviour changes are the removed expected-receipt holding and the in-transit transfer; spending groups, pooled discretionary, sync and save paths are unchanged.
- Plan totals no longer include or report an expected-receipt line (removed from the plan totals, the plan total note and the instructions).

## 1.0.2

- Verify Finance 2.0.14 (the app's code changed, so summaries and refresh were refusing to run).
- Everyday discretionary now matches the app's pooled allowance: the categories saved in the app's discretionary group (Eating out, Wine, Books and records, Personal by default) share the sum of their fortnight budgets and are graded together, net of refunds. The fortnight view lists each member's spend without an individual target.

## 1.0.1

- Fix: the Home Assistant proxy could forward only the first chunk of a large request (for example saving a long planning file), causing a parse error. It now reads the whole body.

## 1.0.0

- First release: the Mac-only Finance connector (1.0.1, Finance 2.0.13 contract) running as a Home Assistant add-on, exposed to Claude through the `finance_mcp` integration behind Home Assistant sign-in (admin only).
- Talks to the Finance add-on directly on the Supervisor network; no Home Assistant token needed.
- New tools: `finance_planning_files`, `finance_save_planning_file` (planned payments and other planning JSON, stored on the Green).
