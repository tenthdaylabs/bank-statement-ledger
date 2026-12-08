# Changelog

## 0.1.0 - 2026-12-08

First version.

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
- Sample maker with four invented banks and layouts, a locked file, a planted wrong balance and a scanned copy;
  an evaluation command with a dated report.
