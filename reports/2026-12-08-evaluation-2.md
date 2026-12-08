# Evaluation, 2026-12-08

bank-statement-ledger 0.1.0, Python 3.13.18, Linux-6.18.44-fc-v1362-x86_64-with-glibc2.39.

All statements here are invented by the sample maker in this tool. No real bank statement was used. Layouts are found by the rules alone, with no person checking the columns (in the app a person checks them once per layout).

## The sample set that ships with the tool

| File | Layout | Pages | Rows (known) | Rows read | Rows exactly right | Result | Planted bad row caught | Seconds per page |
|---|---|---|---|---|---|---|---|---|
| peacock_2026-10.pdf | peacock | 3 | 65 | 65 | 65 | ties | none planted | 0.092 |
| peacock_2026-11.pdf | peacock | 3 | 59 | 59 | 59 | ties | none planted | 0.062 |
| monsoon_2026-10_locked.pdf | monsoon | 2 | 47 | 47 | 47 | ties | none planted | 0.069 |
| neem_2026-10.pdf | neem | 2 | 53 | 53 | 53 | fails | yes, row 24 | 0.081 |
| kite_2026-10.pdf | kite | 3 | 51 | 51 | 51 | ties | none planted | 0.086 |
| lotus_2026-10.pdf | lotus | 2 | 49 | 49 | 49 | ties | none planted | 0.065 |

Total: 324 of 324 rows exactly right (date, description, reference, debit, credit, balance). 5 of 6 statements tie out; 1 has a planted wrong balance. Results right: 6 of 6. Planted bad rows caught: 1 of 1. Rows flagged that were not planted: 0. Rows that cross a page break: 4 of 4 exactly right. Rows with a note to look over: 0. 0.077 seconds per page (reading the PDF, finding the layout, rows and the check; pictures of the pages are not included).

The lotus statement prints the date and amounts on the last line of each row. The rules set 'the description starts above the line with the amounts' on by themselves. Its first row fits on one line, so there is no text before the first row to give the layout away.

Through the app's own steps, which also draw a picture of every page: 0.275 seconds per page (15 pages in 4.13 s).

Locked file: with no password the tool asked for the password; with a wrong one it said the password is wrong.

Scanned copy scanned_peacock_2026-10.pdf: 3 pages, all without text: True. The app says it cannot read scanned PDFs in version 0.1.

## More invented statements

125 more statements (300 pages) from the sample maker with other seeds: other months, 20 to 80 rows, other descriptions and page breaks, and a planted wrong balance in about 30 percent of them. For lotus, every second statement has a first row that fits on one line.

| Layout | Statements | Rows (known) | Rows exactly right | Result right | Planted caught | Rows flagged that were fine | Rows across a page break | Rows with a note | Seconds per page |
|---|---|---|---|---|---|---|---|---|---|
| kite | 25 | 1222 | 1222 | 25 | 9 of 9 | 0 | 12 of 12 exactly right | 0 | 0.065 |
| lotus | 25 | 1332 | 1332 | 25 | 11 of 11 | 0 | 19 of 19 exactly right | 0 | 0.071 |
| monsoon | 25 | 1422 | 1422 | 25 | 4 of 4 | 0 | 14 of 14 exactly right | 0 | 0.074 |
| neem | 25 | 1392 | 1392 | 25 | 10 of 10 | 0 | 9 of 9 exactly right | 0 | 0.068 |
| peacock | 25 | 1280 | 1280 | 25 | 4 of 4 | 0 | 20 of 20 exactly right | 0 | 0.074 |
| all | 125 | 6648 | 6648 | 125 | 38 of 38 | 0 | 74 of 74 exactly right | 0 | 0.071 |

These are made by the same sample maker the reader was built against, so they test the rules on new rows and page breaks, not on layouts the tool has never seen.

## Two harder layouts

| Layout | What is different | Statements | Rows exactly right | Wrong fields | Rows across a page break | Rows with a note | Result |
|---|---|---|---|---|---|---|---|
| heron | column headings printed on the first page only | 25 | 1422 of 1422 | none | 19 of 19 exactly right | 19 | 25 of 25 tie out |
| lotus_even | amounts on the last line of a wrapped row, with no extra space between rows | 25 | 1422 of 1422 | none | 20 of 20 exactly right | 0 | 25 of 25 tie out |

On a page with no headings the reader joins the text at the top of the page to the last row of the page before, and marks that row 'Check this description, it crosses a page break', because it cannot be sure. The proof checks money, not descriptions, so a wrong description never changes the result.

## The wrap rule without its word list

The rule that sets 'the description starts above the line with the amounts' looks at three things: text before the first row or after the last one, the space between rows, and the words narrations usually start with (UPI, NEFT, ATM and so on). Another bank's narrations may not start with those words. Here the word list is switched off, every second statement has a first row on one line, and nothing else changes.

| Layout | Should be | Statements | Right, and sure | Right, not sure | Wrong, said not sure | Wrong, and sure |
|---|---|---|---|---|---|---|
| lotus | on | 25 | 25 | 0 | 0 | 0 |
| lotus_even | on | 25 | 10 | 0 | 15 | 0 |
| peacock | off | 25 | 25 | 0 | 0 | 0 |
| heron | off | 25 | 25 | 0 | 0 | 0 |

When the rule is not sure, the columns screen says so and asks the person to check the switch against the page. 'Wrong, and sure' is the case that would go unnoticed until someone reads the descriptions.
