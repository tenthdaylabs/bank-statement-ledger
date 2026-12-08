# Other layouts, 2026-12-08

bankledger 0.1.0. 10 invented statements in each of five layouts drawn by `scripts/other_layouts.py`, not by the sample maker. The layout is found by the rules alone. Run it again with `python scripts/other_layouts.py --n 10`.

| Layout | What it is | Statements | Rows | Rows exactly right | Only a space where a long word was cut | Rows with money wrong | Tie out | Switch right and sure | Not sure | Wrong and sure | Exactly right with the switch set by hand |
|---|---|---|---|---|---|---|---|---|---|---|---|
| banyan | seven columns with a value date, balance headed 'Closing Balance', amounts on the first line | 10 | 467 | 443 | 24 | 0 | 10 of 10 | 10 | 0 | 0 | 443 |
| tamarind | one Amount column with a Dr/Cr column next to it, amounts on the first line | 10 | 528 | 513 | 15 | 0 | 10 of 10 | 10 | 0 | 0 | 513 |
| arjun | amounts on the last line of each row, space between rows, plain wording | 10 | 517 | 517 | 0 | 0 | 10 of 10 | 10 | 0 | 0 | 517 |
| sal | amounts on the last line, no space between rows, plain wording, headings on the first page only | 10 | 455 | 23 | 0 | 0 | 10 of 10 | 0 | 10 | 0 | 455 |
| mahua | amounts on the middle line of each row (description above and below them) | 10 | 542 | 137 | 22 | 0 | 10 of 10 | 0 | 10 | 0 | 137 |

Reading the table:

- **Only a space where a long word was cut.** Banks cut a long narration at the column width, in the middle of a word if need be. The reader joins the two lines with a space, so `.../Payment` cut after `Pay` comes out as `Pay ment`. Nothing on the page says whether a space belongs there. The rest of the row is right.
- **Not sure** means the columns screen says it could not tell which way descriptions wrap and asks the person to check the switch. The last column is what the person gets after setting it.
- **mahua** is not read right and the switch cannot fix it: the reader takes a description from one side of its amounts only, so with the amounts on the middle line parts of descriptions go to the row next to them. The money is right and the proof ties out. The columns screen says so in a note.
