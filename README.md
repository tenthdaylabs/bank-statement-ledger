# Bank statement ledger

Turn bank statement PDFs into a ledger you can trust, in your browser, on your own computer. Drop in the PDFs the
bank gives you (locked ones too), check once how this bank's columns were read, and get Excel, CSV and a Tally
import file. Every statement comes with a proof: the opening balance plus credits minus debits must equal the
closing balance, and every row's balance must follow from the row before it. When a row does not add up, you see
it with a picture of that part of the page, and the export stops until you decide.

For small businesses, bookkeepers, accountants and CA firms who turn statements into books every month, or a whole
year of them at once for an audit or a loan file. Today that is typing, or a converter that drops or splits rows
without telling you, and nobody finds out until the books do not reconcile.

Everything stays on your computer. The app reads the files you give it and writes its own files in its data
folder. It sends nothing anywhere, has no language model and needs no key. **It never sends, pays, deletes or
changes anything.** The Tally file is written for you to import; the tool never posts into Tally.

**What has been tested:** the reader has been run on invented statements in five made-up layouts, made by the
sample maker in this repository, on 125 more made the same way, on 50 in two harder layouts, and on 50 in five
other layouts drawn by a separate script (numbers below, with what came out wrong). **It has not yet been run on a
real bank's PDF.** Real banks will have layouts I did not make. When a statement does not tie out with the columns
found, the column screen lets you fix them on the page, and the proof tells you whether the fix worked. If your
bank's statement cannot be read, please open an issue with the layout described (no real data).

**Version 0.1 reads PDFs with text in them** (the kind you download from net banking). It does not read scanned
paper statements. A scanned PDF gets a plain message saying so.

Last verified: 2026-12-08

## Start it

You need Python 3.10 or newer ([python.org](https://www.python.org/downloads/); on Windows tick "Add python.exe to
PATH").

**Double-click way (Windows):** download this repository (Code, Download ZIP), unzip it, double-click `run.bat`.
The first start sets itself up (a minute or two), then your browser opens the app. Linux or macOS: `./run.sh`.

**One command:**

```
pipx install git+https://github.com/tenthdaylabs/bank-statement-ledger
bankledger app
```

**Container:** `docker compose up` in the repository folder, or
`docker run --rm -p 127.0.0.1:8766:8766 -v "$PWD/bankledger-data:/data" bankledger` after
`docker build -t bankledger .`, then open http://127.0.0.1:8766. The container has not been built or run yet (see
"Other limits" below).

The app opens at http://127.0.0.1:8766. Keep its window open while you work. Your accounts, layouts and statements
are kept in the folder `bankledger-data` in your home folder (`bankledger app --data <folder>` to use another one,
for example a drive that is backed up).

New to it? Click **Try the sample statements**. It puts invented statements from five invented banks on your
computer (one of them locked with the password `RAVI1507`, one with a planted wrong balance, one scanned) and says
how to try the whole job with them.

## The job, start to finish

**Once per bank account: Add a bank account.** A name you will recognise, the bank, the last 4 digits of the
account number (optional; you are warned if a statement is for another account), and the Tally ledger names: the
bank ledger, and the ledger every entry goes against (Suspense A/c unless you choose another).

**Drop in statements.** One month, or a year of them at once. A locked PDF asks for its password in the page. The
password is used once to open the file and is never saved or written to a log.

**The first statement from a bank: check the columns.** The app shows the real page as the bank printed it, with
each column shaded and named: Date, Description, Reference, Debit, Credit (or one Amount column with Dr/Cr or
brackets), Balance. If a column edge is in the wrong place, drag it. If a column is named wrong, pick the right
name. If two columns were joined, split them; if one was split, join them. The rows read with these columns and
whether they tie out update as you go, so you can see when it is right. Some banks print the date and amounts on
the last line of each row, under the description. The switch **The description starts above the line with the
amounts** is set from the statement itself; flip it if the descriptions in the preview sit one row off. Then save
the layout.

**Next month: nothing to set up.** A statement whose headings match a layout you approved is read straight away.
If the bank changes its design, the app notices the headings are different and asks you to check the columns again.

**The proof.** For each statement:

- opening balance + credits - debits = worked out closing, next to the printed closing balance,
- every row's running balance against the row before it,
- printed totals of debits and credits, where the bank prints them,
- balances carried forward and brought forward at page breaks, where the bank prints them,
- whether this statement's opening balance is last month's closing balance (a missing statement shows here),
- whether the account number on the statement ends in the digits you saved.

The proof checks money, not words. A description joined to the wrong row does not change any balance, so the
proof screen says so in one line: look over the descriptions the first time you use a bank. Rows whose
description needs a look carry a note in the app and in the check status column of every export: a description
that came out empty, and a description that crosses a page break where the next page has no headings (the
continuation is joined, but the tool cannot be sure).

Each statement gets one of three results. **Ties out**: every check agrees. **Does not tie out**: at least one check
fails; the rows that fail are listed with a picture of that part of the page and a plain reason. **Partly checked**:
nothing failed, but the statement does not print an opening or closing balance, so not everything could be proved.

When one row fails, the next row tells you more. If the next row carries on from the balance this row should have
had, the balance printed on this row is wrong (a typing slip, or a misread digit). If the next row carries on from
the printed balance, an amount on this row is wrong or a row just before it is missing.

**Review the rows.** All rows, or only the ones that fail. Click any row to see it on the page.

**Export.** Excel, CSV, a Tally import file and a check report. A statement that does not tie out is not
exported unless you switch on **Export with failures marked**; then every failing row says so in every file.

**Past months.** Each account lists its statements by period, with the result, the opening and closing balance,
and whether each one follows on from the one before. Open any of them to see the proof and export again.

## What you get

| File | What is in it |
|---|---|
| Excel (`..._ledger.xlsx`) | Sheet Ledger: date, description, reference, debit, credit, balance, page, check status. Amounts in lakh format. Sheet Check: the proof and every check |
| CSV (`..._ledger.csv`) | The same columns; dates as 2026-10-31, amounts as 123456.78 |
| Tally import file (`..._tally.xml`) | One Receipt voucher per credit and one Payment voucher per debit, between your bank ledger and the other ledger. Import it in Tally (Gateway of Tally, Import, Vouchers). The ledgers must already exist in Tally |
| Check report (`..._check-report.html`) | The proof, every check, the failing rows with their pictures, and all rows. Opens in any browser and prints |

Where it is kept: `bankledger-data/accounts/<account>/statements/<from>_<to>/`: a copy of the PDF as you gave it
(still locked if it was), what was read from it, pictures of its pages, and the files you exported. Your own files
are never changed.

## How it reads a statement

1. **Words with their positions** are taken out of the PDF (pdfplumber). Nothing is guessed from pictures.
2. **The headings line** is found: a line that names a date, a balance and an amount column. Headings written on
   two lines ("Withdrawal" over "Amt.") are joined. Each heading's meaning comes from a word list (Narration,
   Particulars and Description are all descriptions; Withdrawal and Debit are money out; and so on).
3. **Column edges** are placed in the widest gap between the headings where no number crosses. In a ruled table
   the table's own lines are used.
4. **Rows.** A row is anchored on the line with its money-in or money-out amount. Lines with only description text
   belong to it: the lines under it, or, when the layout says the description starts above the line with the
   amounts, the lines above it. This also works across a page break. On a page with no headings, text at the top
   is joined to the last row of the page before and that row gets a note. Balance brought forward, carried
   forward, opening and closing lines are not rows; they are kept for the check. A row with no date of its own
   takes the date above it, or the date of its merged date cell when the date column is ruled into cells.
5. **Which way descriptions wrap** is decided from the statement: text before the first row or after the last one,
   the space between rows, and the words narrations usually start with (UPI, NEFT, ATM and so on). When these do
   not agree clearly, or the words are the only sign and they are on few of the wrapped rows, the columns screen
   says so and asks you to check the switch. When text sits on both sides of the rows it says that too.
6. **The date format** is the one that reads the most dates in the Date column (31/10/2026, 31-Oct-2026,
   31 Oct 2026, 31-10-26 and others; day first).
7. **The proof** runs on whole paise, so there is no rounding.

Steps 2, 3, 5 and 6 make the first guess at a layout. A person checks it once, and from then on the same statement and
layout always give the same rows.

## What it never does

- It never sends statement text, amounts or passwords anywhere. There is no language model in this version and no
  network use at all.
- It never stores a password. A locked PDF is opened once with the password you type, the words and page pictures
  are taken out, and the password is dropped.
- It never posts into Tally or any accounting system. It writes an import file; you import it.
- It never changes or deletes the files you give it.
- It never says a statement is right when it cannot prove it: no closing balance printed means "Partly checked".

## Privacy

Everything stays on your computer. The app listens on 127.0.0.1 only, answers only requests addressed to
127.0.0.1 or localhost, refuses changes that do not come from its own page, keeps no request log, makes no outside
calls and has no telemetry. Fonts are bundled. In the container it listens on all addresses inside the container so
the port mapping works; the `127.0.0.1:` in the port mapping keeps it reachable from your computer only. Do not
commit your data folder to a public repository; the `.gitignore` leaves out `bankledger-data/` and
`bankledger-out/`.

## Measured, and what still fails

`bankledger evaluate --variants 25` reads the sample set, 125 more invented statements and 50 in two harder layouts,
all with a known answer, with the layout found by the rules alone (no person fixing columns, which is harder than
in the app). On 2026-12-08 ([report](reports/2026-12-08-evaluation-2.md); the first report of the same day, before
the fixes in the changelog, is [here](reports/2026-12-08-evaluation.md)):

| Set | Statements | Pages | Rows known | Rows exactly right | Result right | Planted bad rows caught | Good rows flagged |
|---|---|---|---|---|---|---|---|
| Sample set (5 layouts, 1 locked) | 6 | 15 | 324 | 324 | 6 of 6 | 1 of 1 | 0 |
| More from the sample maker (5 layouts) | 125 | 300 | 6,648 | 6,648 | 125 of 125 | 38 of 38 | 0 |
| Headings on the first page only | 25 | 65 | 1,422 | 1,422 | 25 of 25 | none planted | 0 |
| Amounts on the last line, no space between rows | 25 | 56 | 1,422 | 1,422 | 25 of 25 | none planted | 0 |

"Exactly right" means date, description, reference, debit, credit and balance all equal the known answer.
The fifth sample bank (Lotus Pond) prints the date and amounts on the last line of each row, and its first row fits
on one line, so there is no stray text before the first row to give the layout away. The switch was set right by
itself on all 26 Lotus statements and all 25 of the harder kind. In the first-page-headings layout, 19 rows cross
a page break: all 19 came out right and all 19 carry the note "Check this description, it crosses a page break".
On the statements of the first report, the amounts-on-the-last-line layout went from 41 of 347 descriptions right
to 347 of 347, and the first-page-headings layout from 345 of 347 to 347 of 347.

Reading, finding the layout and checking took 0.06 to 0.08 seconds a page; through the app, which also draws a
picture of every page, about 0.27 seconds a page. The locked sample asks for its password, a wrong password is
refused with a plain message, and the scanned copy gets the "scanned" message.

These numbers are on statements made by the same sample maker the reader was built against. They show the rules
work on new rows, page breaks and planted faults. They do not show it works on your bank. Treat them as what it can
do on known cases, not as a promise.

**A second set, not from the sample maker.** `python scripts/other_layouts.py` draws 50 statements in five other
invented layouts by itself (other headings, column order, fonts and wording) and reads them with the rules alone
([report](reports/2026-12-08-other-layouts.md)):

| Layout | Statements | Rows | Rows exactly right | Only a space where a long word was cut | Rows with money wrong | Tie out | Which way descriptions wrap |
|---|---|---|---|---|---|---|---|
| Seven columns with a value date, balance headed "Closing Balance" | 10 | 467 | 443 | 24 | 0 | 10 of 10 | right and sure, 10 of 10 |
| One Amount column with a Dr/Cr column | 10 | 528 | 513 | 15 | 0 | 10 of 10 | right and sure, 10 of 10 |
| Amounts on the last line, space between rows, plain wording | 10 | 517 | 517 | 0 | 0 | 10 of 10 | right and sure, 10 of 10 |
| Amounts on the last line, no space between rows, plain wording, headings on the first page only | 10 | 455 | 23 by the rules alone, 455 with the switch set by hand | 0 | 0 | 10 of 10 | not sure, 10 of 10 |
| Amounts on the middle line of each row | 10 | 542 | 137 | 22 | 0 | 10 of 10 | not sure, 10 of 10, with a note |

No row had a wrong amount or balance, and all 50 tie out. This set found three faults that the first sets could
not. Two are fixed and have tests (`tests/test_other_layouts.py`); the third is a limit, listed below.

- A balance column headed "Closing Balance" was read as a printed closing balance on every page, so all 10 such
  statements came out "Does not tie out" with every row right. Fixed: 10 of 10 tie out.
- With plain wording and no space between rows, a few continuation lines that happened to start with "bill" were
  enough for the wrap rule to be sure, and wrong, on 5 of 10 statements. Fixed: words alone now count only when
  they are on a good share of the wrapped rows. It is "not sure" on all 10 and the screen asks.
- Amounts on the middle line of a row were read as if the layout were clear. Now the columns screen says the
  text sits on both sides. The descriptions are still not read right (next list).

**What still fails or is not proved, measured:**

- **Which way descriptions wrap, when narrations use other words.** The rule leans partly on the words narrations
  usually start with. With that word list switched off, on the layout with amounts on the last line and no space
  between rows, it was right and sure on 10 of 25 statements and said it was not sure on the other 15 (it then
  guessed wrong; the columns screen asks you to check the switch). It was never wrong while saying it was sure, and
  layouts with space between rows were right on 75 of 75. A real bank with its own wording and tight rows may need
  the switch set by hand once. On the second set that was all 10 statements of the tight layout: 23 of 455 rows
  right before the switch is set, 455 of 455 after.
- **Amounts printed in the middle of each row**, with description lines above and below them, are not read right:
  137 of 542 rows exactly right on the second set. The reader takes a description from one side of its amounts
  only, so parts of descriptions go to the row next to them. The money is right and the proof ties out, and the
  columns screen says what it saw, but no setting fixes this in version 0.1.
- **A long word the bank cut at the column width** comes out with a space in it (`Pay ment`): 39 of 995 rows on
  the two layouts of the second set that had long words. Nothing on the page says whether a space belongs there.
- **A description that crosses into a page with no headings** is joined to the row before, but the tool cannot
  prove it belongs there, so the row is marked to look over. It does not block the export.
- **The proof checks money, not words.** A description joined to the wrong row, or a reference cut short, does not
  change any balance, so the proof cannot see it. The proof screen says so. Look over the descriptions the first
  time you use a new bank.

Other limits:

- Never run on a real bank's PDF yet.
- The automated checks (tests on Python 3.10 and 3.12, Linux and Windows) have not run yet either; they first run
  when the repository is published. The tests were run by hand: all 87 pass on Python 3.12 and 3.13 (Linux), and
  on Python 3.10 (Linux) 85 pass and the 2 browser tests skip because that machine has no headless browser.
- Scanned statements are not read (version 0.2 may add text recognition).
- A statement must have a running balance column. Without one, only the closing balance could be checked, and
  version 0.1 does not read such statements.
- Statements in other languages, other currencies, or with several accounts in one PDF are not handled.
- Dates without a year (31 Oct) are not read.
- The Tally file follows Tally's XML import format for vouchers but has not been imported into a real Tally yet.
  Every entry goes to one other ledger (Suspense A/c by default) for you to sort in Tally.
- The container has not been built or run yet. The automated checks are set up to build the image, start the app
  in it, ask it for its home page and convert a sample statement in it, but that workflow has never run: it first
  runs when this repository is published. `docker compose up` has not been tried either.
- One person at a time. There is no login: anyone who can use the computer can open the page while the app runs.

## Command line (for people who script it)

The app and the command line use the same data folder, layouts and history.

| Command | What it does |
|---|---|
| `bankledger app [--data DIR] [--port N]` | The app in the browser (what run.bat and run.sh start) |
| `bankledger convert FILE.pdf ... [--account NAME] [--out DIR] [--ledger NAME]` | Read, check and export. A new layout is shown and asked about (or `--yes`). Exit code 2 when a statement does not tie out; `--export-with-failures` to export it anyway, marked |
| `bankledger watch FOLDER --account NAME [--out DIR] [--once]` | Read every new PDF that appears in a folder, with layouts already approved. The folder is only read |
| `bankledger layouts` | List the layouts you approved |
| `bankledger samples [--out DIR]` | Write the invented sample statements to a folder |
| `bankledger evaluate [--variants N]` | Measure on invented statements with a known answer; dated report in `reports/` |

Passwords on the command line: it asks for them (hidden) when it runs in a terminal, or reads the environment
variable `BANKLEDGER_PASSWORD`. They are never saved.

Layouts are small YAML files in `bankledger-data/templates/` with column positions and headings only, no statement
text or amounts. See [docs/LAYOUTS.md](docs/LAYOUTS.md) to share one.

Development: `pip install -e .[dev]`, `python -m pytest`. The sample statements are made again with
`python -m bankledger.samples.generate bankledger/samples/files` (needs reportlab); the test suite checks that
the shipped files match what it makes (the same words in the same places). `python scripts/other_layouts.py`
measures the reader on layouts the sample maker did not draw (needs reportlab). Demo clips are recorded with `python scripts/record_demo.py --out
recordings` (needs `python -m playwright install chromium` and ffmpeg).

## Open source

This project is completely open source. Use it, change it, or build on it.

To request a feature or report a statement layout it could not read, open an issue on this repository. Please
describe the layout (the headings, how amounts and dates are printed) and do not attach a real statement. Requests
that make sense for this tool get added.

## Licence

MIT. See `LICENSE`. Copyright (c) 2026 Tenth Day Labs. Fonts in `bankledger/static/fonts/` are under the SIL Open
Font License (files included). The sample statements are invented and free to use.
