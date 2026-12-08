# Changelog

## 0.1.0 - 2026-12-08

First version. The fixes in the first list were made after the first evaluation, before anything was published.

Fixes after the first check:

- Banks that print the description first and the date and amounts on the last line of each row are read right.
  The columns screen has a switch, "The description starts above the line with the amounts". It is set from the
  statement, it can be flipped (the rows preview follows), and it is saved in the layout. Such a statement used to
  get 306 of 347 descriptions one row off; on the same statements it now gets 347 of 347.
- Lotus Pond Sample Bank, a fifth invented bank with this layout, is in the sample set. Its first row fits on one
  line, the case where there is no text before the first row to go on.
- Headings printed on the first page only: a description that crosses into a page with no headings is joined to
  its row (it used to lose its second part) and the row carries the note "Check this description, it crosses a page
  break" in the app and in the check status column of every export. The picture of such a row shows both parts.
- A row whose description comes out empty is marked too. The app has a "Descriptions to look over" tab.
- The proof screen, the Check sheet and the check report say in one line that the proof checks money, not
  descriptions.
- A saved layout is used for a later statement only if most of its dates read with the saved date format and, when
  both statements clearly show it, the descriptions wrap the same way. Your own choices in the layout are kept.
- The evaluation covers five layouts, two harder layouts, rows that cross a page break, rows with a note, and how
  the wrap rule does without its word list. A report of the same day no longer overwrites the one before.
- README: the container and the automated checks have not run yet; it now says so.

Fixes after a second check, on 50 statements in five layouts drawn by a separate script
(`scripts/other_layouts.py`, report in `reports/`):

- A balance column headed "Closing Balance" is no longer read as a printed closing balance. Every such statement
  used to come out "Does not tie out" with all rows right: 0 of 10 tied out, now 10 of 10.
- The rule that sets "The description starts above the line with the amounts" no longer trusts a few lines that
  happen to start with a word like "bill". Words alone count only when they are on a good share of the wrapped
  rows. On tight rows with plain wording it used to be sure and wrong on 5 of 10 statements; now it says it is not
  sure on all 10 and the columns screen asks.
- Amounts printed in the middle of each row: the columns screen now says that description text sits on both sides
  of the amounts. These descriptions are still not read right (137 of 542 rows); the money is, and the proof ties.
- README: the second set, a long word cut by the bank coming out with a space in it, and the test count.

What the first version has:

- `bankledger app`: a local page (127.0.0.1 only) for the whole job. Bank accounts with their Tally ledger names;
  one or many statement PDFs dropped in; locked PDFs opened with a password typed in the page and never saved;
  the columns of a new layout shown on the real page, with edges you drag and names you pick, and the rows and
  the proof updating as you change them; the proof, the failing rows with a picture of each, all rows; exports;
  each account's past months.
- Layouts are found by rules from the headings and the gaps between the numbers: separate debit and credit
  columns, one amount column with Dr/Cr or brackets, a Dr/Cr column, two-line headings, ruled tables with merged
  date cells. An approved layout is saved and used for later statements with the same headings.
- The proof: opening + credits - debits = closing, every row's running balance, printed totals, balances carried
  between pages, last month's closing against this month's opening, and the account number.
- Exports: Excel (Ledger and Check sheets), CSV, a Tally import file (Receipt and Payment vouchers between the bank
  ledger and one other ledger), and an HTML check report with pictures of the failing rows. A statement that does
  not tie out is exported only with "export with failures marked".
- Scanned PDFs, files that are not PDFs and PDFs without a statement table get plain messages.
- Command line: convert, watch, layouts, samples, evaluate.
- Sample maker with five invented banks and layouts, a locked file, a planted wrong balance and a scanned copy;
  an evaluation command with a dated report.
