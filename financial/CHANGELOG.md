## 2.0.37
- The BNZ term deposit that matured 8 Dec 2026 rolled over on 4 Dec: now 364 days at 4.25%, maturing 3 Dec 2027. Label and maturity date updated; the settlement check no longer counts it as reachable before Nottingham settles.

## 2.0.36
- Bucket 1 can carry money on its way into Sharesies Bucket 1 (`b1_pending`): counted until the feed shows it, shrinking as it lands, with an Arrived button. Seeded once with the Gentrack proceeds: $87,388 (about $170,738 net, less $83,350 for the Kids account), measured against Bucket 1 at $50,115.35 on 10 Dec 2026. The nightly snapshot counts it too.

## 2.0.35
- Recent activity no longer marks scheduled bills red (Family payments, water, rates, power, internet): they land in full in week 1 and were being graded against half the fortnight.

## 2.0.34
- Forecast reset once: spending follows the budget again (old $110k override removed) and the plan runs to age 95.

## 2.0.33
- Kids account connected at $0 no longer reads as the set-aside being held: the Family tab shows $83,350 still to set aside, and the Forecast keeps whatever Kids doesn't yet hold out of capital.

## 2.0.32
- Fix: 2.0.31 left the server's version at 2.0.30, so it refused every save with "Reload Finance to use the current version". A test now checks every version string matches.

## 2.0.31
- New Forecast tab: retirement projection in today's dollars from live balances — 1,000 simulated markets, chance of success, when the money lasts until, safe and average annual spending, money-over-time band, spending vs NZ Super, what-if scenarios and editable assumptions. Spending defaults to the retirement budget (final family payments, Nottingham rates and water dropped).

## 2.0.30

- Redesign the Family tab in the app's own style: a headline card like the Spending card (Kids balance or amount to set aside, with coverage), a Commitments card like the Bucket cards (status label, amount owed, one row per commitment, dot notes and small action buttons), a Coming up panel grouped by month like Recent activity, and a Budget changes panel.

## 2.0.29

- The family set-aside account is the Sharesies "Kids" account (Akahu: "Mark Rees' Kids"). It is matched as the family account, never as Savings; names with "Family" still work. Family tab wording updated.

## 2.0.28

- Keep the family Sharesies account out of net worth entirely: it no longer appears in Composition, the totals, the draw-rate capital or the history snapshots. Because it already sits outside, nothing more is subtracted from drawdown once it exists. The Family tab still tracks its balance, coverage and payments.

## 2.0.27

- Ready for a Sharesies account for family commitments: any Sharesies account with "Family" in its name is picked up from the bank feed. Its balance counts in net worth (Composition shows "Family set-aside"), the set-aside marks itself funded when money lands there, and payments from it are imported under a new excluded category, Family set-aside, so they never count as everyday spending. Only the commitments still owed (capped at the account balance) are kept out of drawdown capital; any surplus counts as ordinary capital.
- Family tab: coverage against the remaining schedule ("all payments covered to …" or "$X short"), the next 90 days of payments, what has actually been paid from the account, and a "change amount" link on the monthly items (for an agreed child support figure). Isobel's fees now draw down by school term rather than evenly.

## 2.0.26

- Sharesies Save accounts now come from the bank feed ("Mark Rees' Bucket 1", "Mark Rees' Savings", "Mark Rees' Accurals"). Their balances refresh on each sync, Savings and Accruals transactions are imported under those sources, and the manual Sharesies fields give way to a note once the feed has all three.
- The server's nightly snapshot computes the cash float the same way as the app (Bucket 1 savings plus the Simplicity Cash Fund), ending the last source of the ~$50k/$15k flip in Balance history.
- "Refresh banks" asks Akahu to refresh every connected institution, so Sharesies is included; the old per-connection list remains as a fallback.

## 2.0.25

- Bucket 1, Savings and Accruals now sit in Sharesies Save, which the bank feed doesn't cover yet. Their balances are entered in "Update manual holdings" (seeded from Mark's Sharesies screen on 1 Dec 2026) and take precedence over the emptied BNZ accounts; transfers out of the old BNZ accounts are not netted against them, and the BNZ free-withdrawal padlock is off for them.
- The cash float is now explicitly Bucket 1 savings plus the Simplicity Cash Fund (refreshed from the feed). Before, the sync overwrote the float with the BNZ Bucket 1 balance alone whenever that changed, which made Bucket 1 and the history flip between about $50k and $15k.

## 2.0.24

- Remove the separate Discretionary card from the top of the Spending tab; the Budget tracker's Discretionary row shows the same pool with its pace marker and trend.

## 2.0.23

- New Budget tracker on the Spending tab. Discretionary (pooled), Groceries, Family payments, Health and Fuel each show this fortnight against budget (with an even-pace marker for day-to-day spending), what's left, the average of the last six fortnights, and six small bars for those fortnights against a dashed budget line. Subscriptions are tracked for the month and Home & garden and Travel for the year to date. Tap a row to see its transactions.
- Charts animate only on their first draw. A page load renders several times (cached data, the server copy, each bank-sync pass), which made the Balance history graph redraw repeatedly.

## 2.0.22

- Move the Family commitments card to its own Family tab, between Plan and Settings.

## 2.0.21

- New Family commitments card on the Plan tab. It shows the $83,350 set aside from the Gentrack sale (Felix's fees, Isobel's Marsden fees, child support to Sarah and the dog contribution) as planned only, with a "Gentrack paid — fund set-aside" button. Once funded, it counts down by schedule, and what is still to pay is kept out of the drawdown capital used for the headroom and draw rate.
- Scheduled budget changes, applied by the app when due: Family payments to $1,150/fn from 30 Dec 2026 (Felix stops), and to $150/fn from 24 Feb 2027, which also waits until the set-aside is funded.

## 2.0.20

- The yearly Spending figure (Plan headroom, draw rate and the run-rate line) now counts each budgeted category at its budget for a year, plus actual pace for unbudgeted categories. It used to take the higher of spending since the 1 May baseline or the full-year budget, which mixed part-year actuals with full-year budgets and kept old overspending in the forward view. The budgets table column is now "Per year".
- Recent activity colours a row only when its category has a fortnightly budget or is in the discretionary pool. Monthly fees and yearly provisions (Banking fees, Home & garden, Travel) no longer turn red just for being paid.
- School fees are a one-off category, paid from Savings and kept out of ordinary spending like Renovation.
- One-time change for the 30 Nov 2026 budget reset: Groceries leaves the discretionary pool (it has its own $700/fn budget). Tick it back in the budgets table to undo.

## 2.0.19

- Fix category dropdowns closing before you can choose. For about 90 seconds after opening, the bank-sync passes and server updates redrew the whole page, removing any open dropdown. Background redraws now wait until the dropdown or text field loses focus.
- Fix a category chosen from Recent activity being lost when a background sync arrived while the dropdown was open.

## 2.0.18

- Remove the Copy current numbers button and the snapshot it built.
- Stop the Spending headroom labels overlapping: when spending sits close to a draw-rate marker (for example between 2.75% and 3.0%), the labels move onto extra rows instead of being drawn on top of each other.

## 2.0.17

- Declutter the Balance history chart: one point per week instead of every daily reading, no point markers, thinner lines and a smaller legend. Bucket 2's history is plotted as part of the Bucket 3 long-term line, since B2 was folded into B3 in Oct 2026, so the zero B2 line and the September switch jumps are gone. Tap the chart for the values on any week.

## 2.0.16

- Clear the $100,000 transfer to Simplicity Balanced as arrived (confirmed 30 Nov 2026). Arrival was inferred from Balanced rising by about $100,000, but its unit price fell while the money landed, so about $41,000 stayed "in transit" and was counted twice in Bucket 3.
- Show money in transit on its own Bucket 3 line with an Arrived button, so a transfer can be cleared when it has landed even if a price move hides the arrival.

## 2.0.15

- Remove the pre-bucket expected-receipt holding everywhere it appeared: the Holdings table row, the plan and net-worth totals, the allocation bar, the Plan snapshots' net-worth extra, the manual-holdings editor and the copied numbers. A one-time migration drops the stored value.
- Track the $100,000 sent to Simplicity Balanced (two $50,000 lots, 18 Nov 2026) as money in transit: counted once in the long-term pool until Balanced rises by about that amount, and weighted as Balanced in the allocation bar while it travels.

## 2.0.14

- Fix the conflict prompt on every load and the "Storage full" warning. The browser kept three full copies of the ledger (an old pre-sync copy plus the sync cache's base and local), which filled the storage Home Assistant's add-ons share. Once full, the sync cache could no longer update, so its stale base turned every server change into a conflict on the next load. The browser now keeps one copy, removes the old pre-sync copies, frees space when full, and drops a cache it cannot update rather than leaving it stale.
- Manage everyday discretionary spending as one pool. Eating out, Wine, Books and records and Personal share one fortnight allowance (the sum of their budgets) with its own card under Spending; activity colouring, Where it's going and the monthly table grade the pool, not each category. Tick "disc." beside a category in the budgets table to add or remove it.

## 2.0.13

- Remove Bucket 2. Everything outside KiwiSaver (Simplicity Balanced, plus any Conservative, Cash or in-transit money) is one long-term pool in Bucket 3, which refills Bucket 1 directly. Bucket 3's target is the old B2 + B3 combined ($5,637,332).
- One hold rule replaces the B2/B3 triggers: when Bucket 3 is more than 15% below its high-water mark, don't sell Balanced to top up B1; live on B1. The B2 high-water mark and the 2.0.12 pool peak are gone from the manual editor.
- Snapshot history keeps its past B2 values; new snapshots record B2 as zero.

## 2.0.12

- Everything outside KiwiSaver now sits in Simplicity Balanced. Bucket 2 (bridge to 65) is filled first from any Conservative/Cash/in-transit money, then topped up to its $1.55M target as a notional slice of Balanced; Bucket 3 is the remainder. Both cards show the slice.
- While B2 and B3 share one fund, both drawdown triggers use a single Balanced pool high-water mark (`pool_peak`, ratcheted automatically and editable with the other manual values), so market falls are no longer loaded entirely onto B3.
- Asset-allocation growth exposure counts the bridge slice at Balanced's weight. Refill messages quote the $1.55M target instead of the old $1M.

## 2.0.11

- Stop bank-fetch bookkeeping timestamps (akahuLastFetch, lastBackgroundRefresh) from being treated as user-data conflicts, which was blocking automated refresh saves. Sync the X-Finance-Client version string in sync.js, previously stuck at 2.0.4.

## 2.0.10

- Detect expired Home Assistant connections before parsing HTML as saved data; provide a Reconnect action preserving local edits.

## 2.0.9

- Restore the original Plan tab and calculations from 2.0.4, before the drawdown display changes. Financial records are unchanged.

## 2.0.8

- Label annualised spending with the history start date.

## 2.0.7

- Show every draw percentage and its annual dollar amount directly below the compact spending bar.

## 2.0.6

- Restore the compact Plan spending bar with corrected capital and draw levels. Label historical annualised pace separately from the planned budget; collapse explanations.

## 2.0.5

- Align Plan drawdown comparisons with daily review capital, including KiwiSaver, expected receipts and planned costs.
- Show recorded spending, annualised pace and funded allowance separately; compare 2–4% draw levels in a compact mobile layout.

# Finance 2.0.4

- Add a phone-friendly **Copy current numbers** action for pasting a dated Finance snapshot into ChatGPT or Codex.
- Keep observed balances and transactions separate from budgets, property estimates and expected receipts in the copied snapshot.
- Exclude credentials, account identifiers and the full historical transaction ledger from clipboard output.

# Finance 2.0.2

- Replace the wide transaction table with tight single-line rows; tap to expand editing controls.
- Fit the complete payee-and-amount row on phone screens without horizontal scrolling.

# Finance 2.0.1

- Compact transaction rows with descriptions expandable on tap.
- Hide routine save and bank-sync status; show small retry notices only on failure.

# Finance 2.0.0

- Simplified Spending, Plan and Settings around the visible daily workflows.
- Added transaction search and an explicit form for updating manual holdings.
- Improved phone forms, touch targets, dialog scrolling and table overflow.
- Replaced backup-based device merging with revision-checked current state and recoverable conflicts.
- Kept immutable daily recovery copies and a pre-migration archive.
- Removed unused AI services, token fields, import prototypes and page-open tracking.
- Release frontend and server together; old open pages must reload before saving.

Validation: 11 Python and 14 JavaScript tests; 320px and 390px browser checks; migration replay preserves all live transactions, learned rules, snapshots and manual balances.

Recovery: current state is in /share/financial/current-state.json. The pre-release state is retained at /share/financial/backups/pre-simplification.json. Export current state before reverting an image so subsequent edits remain recoverable. Restore a compatible state before reverting storage versions; do not blindly replace current state with a historical backup.
