# Evaluation, 2026-12-08

bank-statement-ledger 0.1.0, Python 3.13.18, Linux-6.18.44-fc-v1362-x86_64-with-glibc2.39.

All statements here are invented by the sample maker in this tool. No real bank statement was used. Layouts are found by the rules alone, with no person checking the columns (in the app a person checks them once per layout).

## The sample set that ships with the tool

| File | Layout | Pages | Rows (known) | Rows read | Rows exactly right | Result | Planted bad row caught | Seconds per page |
|---|---|---|---|---|---|---|---|---|
| peacock_2026-10.pdf | peacock | 3 | 65 | 65 | 65 | ties | none planted | 0.067 |
| peacock_2026-11.pdf | peacock | 3 | 59 | 59 | 59 | ties | none planted | 0.043 |
| monsoon_2026-10_locked.pdf | monsoon | 2 | 47 | 47 | 47 | ties | none planted | 0.046 |
| neem_2026-10.pdf | neem | 2 | 53 | 53 | 53 | fails | yes, row 24 | 0.05 |
| kite_2026-10.pdf | kite | 3 | 51 | 51 | 51 | ties | none planted | 0.05 |

Total: 275 of 275 rows exactly right (date, description, reference, debit, credit, balance). 4 of 5 statements tie out; the one that does not is the one with the planted row. Planted bad rows caught: 1 of 1. Rows flagged that were not planted: 0. 0.052 seconds per page (reading the PDF, finding the layout, rows and the check; pictures of the pages are not included).

Through the app's own steps, which also draw a picture of every page: 0.228 seconds per page (13 pages in 2.96 s).

Locked file: with no password the tool asked for the password; with a wrong one it said the password is wrong.

Scanned copy scanned_peacock_2026-10.pdf: 3 pages, all without text: True. The app says it cannot read scanned PDFs in version 0.1.

## More invented statements

100 more statements (241 pages) from the sample maker with other seeds: other months, 20 to 80 rows, other descriptions and page breaks, and a planted wrong balance in about 30 percent of them.

| Layout | Statements | Rows (known) | Rows exactly right | Result right | Planted caught | Rows flagged that were fine | Seconds per page |
|---|---|---|---|---|---|---|---|
| kite | 25 | 1222 | 1222 | 25 | 9 of 9 | 0 | 0.054 |
| monsoon | 25 | 1422 | 1422 | 25 | 4 of 4 | 0 | 0.047 |
| neem | 25 | 1392 | 1392 | 25 | 10 of 10 | 0 | 0.053 |
| peacock | 25 | 1280 | 1280 | 25 | 4 of 4 | 0 | 0.051 |
| all | 100 | 5316 | 5316 | 100 | 27 of 27 | 0 | 0.051 |

These are made by the same sample maker the reader was built against, so they test the rules on new rows and page breaks, not on layouts the tool has never seen.

## Layouts version 0.1 does not handle

| Layout | What is different | Statements | Rows exactly right | Wrong fields | Result |
|---|---|---|---|---|---|
| heron | column headings printed on the first page only | 6 | 345 of 347 | description 2 | 6 tie out |
| lotus | amounts printed on the last line of a wrapped description, not the first | 6 | 41 of 347 | description 306 | 6 tie out |

Amounts, dates and balances were right on every row in both, so the proof passes. The proof checks money, not descriptions: here the descriptions are wrong and the statements still tie out. For the first kind (amounts on the last line) the app shows a warning that descriptions may sit one row off. For the second kind (headings on the first page only) a description that crosses a page break loses its second part, and there is no warning.
