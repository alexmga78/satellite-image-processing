# Report

One PDF, assembled by B (Alex) from the parts below. Structure, owners and lengths are in docs/PLAN.md, section 12.

| Folder | Holds | Naming |
| --- | --- | --- |
| `essays/` | The four individual essays, 1.5–2 pages each including references | `a_george.docx`, `b_alex.docx`, `c_andrei.docx`, `d_alexa.docx` |
| `sections/` | Abstract (D), Introduction (A), Implementation (B and C), Conclusions (D), Bibliography (B) | `abstract.docx`, `introduction.docx`, `implementation_architecture.docx` (B), `implementation_processing.docx` (C), `conclusions.docx`, `bibliography.docx` |
| `figures/` | Figures exported by the notebooks, as PNG | `e1_speedup.png`, … |

The Implementation page comes as two files, one per owner, so that B and C never edit the same Word file. Each half takes about half a page.

## Format

The Word layout of the brief, for every part: A4, 2 cm margins, Times New Roman 12 pt, line spacing 1.15, title 14 pt bold, subtitle 12 pt bold. References in IEEE style.

Each essay cites 3–5 research papers. Figures, equations and tables take at most 10% of its length.

Start from [template.docx](template.docx). It has the page, the font and the three styles the parts use: Title, Heading 1 for a subtitle, and Normal. Parts that keep those styles merge without rework.

## What is in, and what is missing

The state on 12 December 2026. Tick a line when its file is merged.

- [x] Essay B: `essays/b_alex.docx`. It is a draft that Alex still has to revise.
- [ ] Essay A: `essays/a_george.docx`
- [ ] Essay C: `essays/c_andrei.docx`
- [ ] Essay D: `essays/d_alexa.docx`
- [ ] Title and authors (B). It needs our four full names as the course has them.
- [ ] Abstract (D). It needs the benchmark results.
- [ ] Introduction (A)
- [x] Implementation, architecture half (B): `sections/implementation_architecture.docx`, with `figures/architecture.png`
- [ ] Implementation, processing half (C): `sections/implementation_processing.docx`, without a heading of its own
- [ ] The results figure of the Implementation page (D): one PNG in `figures/`
- [ ] Conclusions (D)
- [ ] Bibliography (B). It is merged from the four essays, so it waits for the other three.
- [ ] The assembled PDF (B). It waits for all of the above.

## How the PDF is assembled

The order is that of the plan, section 12: title and authors, Abstract, Introduction, the four essays (A, B, C, D), Implementation (architecture, processing, the results figure), Conclusions, Bibliography.

Two things are decided only at assembly:

- **References.** Whether each essay keeps its own list or the report has one merged list is question 1 to the teaching assistant (plan, section 15). Until the answer comes, each essay keeps its own list and the Bibliography merges them in IEEE numbering.
- **Numbers.** Figures and tables are numbered within each part. If the report needs one sequence, B renumbers them when the parts are joined.

`figures/architecture.png` is drawn by `figures/architecture.py`; change the script, not the picture.
