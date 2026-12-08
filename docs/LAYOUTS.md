# Bank layouts

A layout says where a bank's columns are on the page and what each one holds. The app makes a first guess from the
headings, you check it once on the real page, and it is saved in `bankledger-data/templates/<name>.yaml`.

A layout file holds positions and headings only. It has no statement text, names or amounts, so it can be shared.
Example (the invented Peacock Sample Bank):

```yaml
id: peacock-sample-bank-layout
name: Peacock Sample Bank layout
approved: '2026-12-08'
fingerprint: date|narration|chqrefno|valuedt|withdrawalamt|depositamt|balance
labels: [Date, Narration, Chq./Ref.No., Value Dt, Withdrawal Amt., Deposit Amt., Balance]
label_cx: [44.67, 105.78, 280.0, 350.0, 417.66, 482.33, 540.66]
date_format: '%d/%m/%Y'
date_fill: previous
desc_above: false
wrap_seen: false
columns:
- {role: date, label: Date, x0: 34.0, x1: 82.0}
- {role: description, label: Narration, x0: 82.0, x1: 248.75}
- {role: reference, label: Chq./Ref.No., x0: 248.75, x1: 319.25}
- {role: value_date, label: Value Dt, x0: 319.25, x1: 388.5}
- {role: debit, label: Withdrawal Amt., x0: 388.5, x1: 450.0}
- {role: credit, label: Deposit Amt., x0: 450.0, x1: 505.25}
- {role: balance, label: Balance, x0: 505.25, x1: 558.0}
```

- `fingerprint` is the headings, lower case, letters and digits only. A statement whose headings give the same
  fingerprint is read with this layout without asking.
- `label_cx` is where each heading sits. If a later statement prints the same table a little to one side, the
  columns move with it.
- `x0` and `x1` are in points (1/72 inch) from the left edge of the page.
- `role` is one of: date, value_date (read but not used), description, reference, debit, credit, amount (one
  column, with Dr/Cr after the number or in a dr/cr column, or brackets or a minus for money out), drcr, balance,
  ignore.
- `date_format` uses Python's codes (%d day, %m month number, %b short month name, %Y four-digit year, %y two-digit).
- `date_fill`: `previous` (a row with no date of its own has the date above it) or `cells` (the date column is ruled
  into merged cells and each row takes the date of its cell).
- `desc_above`: `true` when the bank prints a row's description first and the date and amounts on its last line,
  so the description lines above the line with the amounts belong to that row. `false` (the usual case) when the
  lines under it do. This is the switch "The description starts above the line with the amounts" on the columns
  screen.
- `wrap_seen`: what the rules saw on the statement the layout was approved on (`true`, `false`, or empty when it was
  not clear). If a later statement with the same headings clearly wraps the other way, the columns screen comes
  back. Your own choice in `desc_above` is kept either way.

To share a layout: copy the file into the other computer's `bankledger-data/templates/` folder. To use one on the
command line, approve it once with `bankledger convert ... --yes`, or put the file in that folder.
