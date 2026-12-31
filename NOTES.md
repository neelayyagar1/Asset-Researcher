# Asset Researcher — everything, in one place

This is the only document written for you. It carries every choice made
and why, the vocabulary you will need to defend in a room, and the
evidence behind each claim the project makes.

It replaces thirteen separate files. If something here needs more
explaining than it gets, that is a signal the thing itself needs
rebuilding, not that this page needs another appendix.

---

# 1. What it is, in one paragraph

A ticker goes in. About seven minutes later a sourced research note
comes out: the filed financial record, the narrative management wrapped
around it, and the places where the two do not agree. Every figure is
read from the company's XBRL submissions to the SEC. Every narrative
claim carries a citation resolved against stored source text. It issues
no buy, sell or hold.

The decisive audience is not the daily user. It is the person reading
it to decide whether you are worth hiring.

---

# 2. Running it

**The live site.** One link, one passphrase, both set in Streamlit Cloud
under Settings → Secrets: `DEMO_PASSPHRASE` and `SAMPLES_KEY`. The
samples key is a different value from the passphrase on purpose: the
sealed archive is committed to a public repository, so sharing one
secret between them would turn that blob into an offline guessing
oracle for the secret guarding the API keys.

**Locally.**

    .venv/bin/python -m pytest -q              # the whole suite, no network
    .venv/bin/python scripts/check-credentials.py
    .venv/bin/streamlit run app.py

**Rebuilding the sample notes.** Each costs a real API call.

    .venv/bin/python scripts/publish-sample.py --ticker ADP
    SAMPLES_KEY='<from .env>' .venv/bin/python scripts/pack-samples.py

---

# 3. Vocabulary you need to defend

Every reader-facing term was checked against documents a buy-side
professional would accept: SEC filings, CFA Institute standards, FDIC
and World Bank definitions, Nareit, and named practitioner frameworks.
A term that was only *plausible* was replaced.

Learn the first group. They are the ones someone will ask about.

## The five that matter most

**Price-implied expectations.** The tool's best idea, and the number
the note now leads with. Instead of forecasting a value and comparing
it to the price, it starts from the price and solves backwards for the
growth the price requires. Mauboussin & Rappaport, *Expectations
Investing* (Columbia, rev. 2021): the method "starts with what we know,
the stock price, and asks whether the expectations for the company's
financial performance implied by the stock price are justified."

If asked why you lead with it: because it does not depend on a discount
rate you chose. A target does.

**Variant perception.** Where this analysis departs from consensus.
Traceable to Michael Steinhardt; CFA Institute's *Enterprising
Investor* (Rimkus, 2015) uses it verbatim — "our ability to distinguish
our perceptions from the market's." The earlier label, "variant view",
returned no professional usage at all.

**Located, not verified.** The single most important sentence in the
product. Locating a quote establishes that the quoted text sits where
the citation says it does. It establishes nothing about whether it
supports the claim built on it. Those fail independently, and almost
every tool built on filings conflates them.

If asked whether this is hedging: it is the opposite. Hedging reduces
your exposure. This increases it, by naming the surface you did not
check.

**Mandate, strategy, style.** CFA Standard III(C) puts the three words
in sequence — "managing a portfolio to a specific mandate, strategy, or
style" — so the tool is free to use the loosest. A mandate is a
document agreed between an asset owner and a manager. It is not
something typed into a textarea in ninety seconds. The form therefore
says **Strategy** and **How you invest**; "mandate" survives only where
the structured profile genuinely carries horizon, constraints and
concentration.

**Reconciliation — the word is already taken.** Under Reg G and Item
10(e) of Reg S-K, "reconciliation" means non-GAAP to GAAP. A PM opening
a section called *Reconciliation* expects an adjustments bridge. The
section is therefore **Management vs. filed figures**.

## How long a report actually takes

**About five minutes, not one.** Measured tonight against the real
APIs: eighteen sample notes across three full rebuilds at five to
seven minutes each, and two reports driven through the interface
itself at about seven, timed from the click to the file landing on
disk.

The interface said "about a minute" until that was measured, and the
progress bar filled in seventy-five seconds. A reader who presses the
button on a one-minute promise and is still waiting six minutes later
concludes it has hung — which is the exact impression the bar exists
to prevent. Both now say five, and the bar creeps for a further five
rather than freezing near-full.

The cost is about $1.20 a report, which was roughly right already.

## "Report" in the app, "research note" in the document

Deliberate, and worth having the answer ready because it is the kind
of thing a reader notices.

The interface says **report** everywhere a reader acts — Start a
report, Generate report, Reports. It is the plain word for the thing
the button produces, and the screen that asked someone to "build a
note" was asking them to do something they had no name for.

The artifact says **research note**, which is the industry term for a
single-issuer piece of sell-side or buy-side writing, and it is what
the downloaded file is called. Calling the document a report would
make it sound like a filing or a compliance output, which is the
opposite of what it is.

So: the app produces reports; what you get is a research note. If
someone asks, that is the answer.

## The design words, and what they actually mean

You are not a designer any more than you are a finance person, and
these five come up every time the shell is discussed. Each one is a
real decision in the current build, so each is defensible in a room.

**Display rank.** The size a page reserves for its single most
important line, far enough above body text that no one has to be told
which it is. The old shell had none: every heading was 15px semibold
sans, so a section head and a paragraph were the same voice at two
sizes. Having a display rank is the difference between a page that is
composed and one that is merely tidy.

**Processing fluency.** The finding that information which is easier
to process is judged more *true*, not just more pleasant, and that the
effect works below conscious awareness. It is why a stray typeface or
a colour that is nearly-but-not-quite a system colour costs more than
it looks like it should: the reader cannot name what is off, and
attributes the unease to the content. On a document arguing from
filings, that is expensive.

**Token role.** A colour is not just a value, it is a job. `#1b3a8f`
is "the divergence count and links", not "blue". The moment the same
blue also fills a button or tints a panel, it stops being a signal and
becomes decoration, and the signal is gone. Most design systems rot
this way rather than by picking bad colours.

**Optical centre.** An object centred by arithmetic looks slightly low,
because the eye reads the centre as higher than it is. The gate sits a
little above true centre for this reason. It is the kind of thing
nobody notices when it is right and everybody feels when it is wrong.

**Safe centring.** A CSS detail worth knowing because it bit this
build. Centring content vertically splits any overflow evenly above
and below — and the half above the top of a scrolling box cannot be
reached, because scroll position does not go negative. On a short
window the gate's own product mark was cut off with no way to scroll
to it. `safe` centring falls back to top-aligned at exactly the point
where centring would start hiding something.

## Renamed, and what each replaced

| Now reads | Was | Why |
|---|---|---|
| Bear case | Counter-case | No usage in any filing, CFA document or published note. CFA's own heading is "Investment Risks" |
| Price-implied expectations | Implied expectations | The canonical form buys a named framework for one adjective |
| Current valuation | Market pricing | CFA puts multiples under "Valuation" |
| Management vs. filed figures | Reconciliation | See above |
| Distress and manipulation screens | Health | The contents are Altman, Piotroski and Beneish — named screens are the credibility; "Health" hid it |
| Questions for management | Questions | One word, and it becomes something a PM recognises |
| Business description | Note | The whole document is the note |
| Investment summary | Summary | CFA's heading, and it says which kind of summary |
| Nonperforming loans / total assets | Nonperforming Loan Ratio | **A factual mislabel.** The World Bank series (FB.AST.NPER.ZS) divides by gross loans. Ours divides by total assets, giving a number roughly half what a bank analyst expects |

## Terms kept, and the defence for each

- **Net debt, net cash, Net debt / EBITDA** — formula matches filings
  exactly (Vulcan Materials 10-K FY2025 non-GAAP reconciliation).
- **Efficiency ratio** — matches the FDIC *Quarterly Banking Profile*
  definition exactly.
- **FFO before gains on disposal** — Nareit's 1991 white paper, restated
  2018. The label deliberately does not claim Nareit FFO when the
  gain-on-sale deduction is unavailable.
- **Net interest income / total assets** — *not* called NIM, because NIM
  uses average earning assets and we cannot build that denominator.
  This restraint is worth pointing at in a demo: it is what a PM checks
  for.
- **Proved reserves** — "proved", not "proven", is the SEC's spelling in
  Reg S-K Subpart 1200.
- **Catalysts** — CFA requires the question: "what will prompt the market
  to re-price the security?"

---

# 4. The choices, and why

## Why the shell looks like this — The Broadsheet

The shell before this one executed the category standard at a high
craft bar: the restraint register of Linear and Stripe. You graded it
**6/10** and named the fault exactly — "still feels lacking instead of
tastefully minimal."

That was the right read, and the diagnosis is worth keeping because it
is not obvious. The old shell was not badly made. It was *neutral*. It
committed to no idea at all, and the mechanical proof of that is that
every heading on every screen was set in the same sans at 15px weight
600. There was no display rank anywhere in the product. A section head
and a line of body copy were two sizes of one voice, so nothing on the
page could be the most important thing on it.

**The idea it commits to now.** Every competitor in this category
shouts in bold sans. The shell whispers: a high-contrast serif held at
weight **300** carries every display line, a functional sans carries
every working surface, and colour is withheld from the entire page
except the one figure that encodes a judgement. The register is a
financial broadsheet, which is also the register of the thing the
product makes.

If someone asks why a serif: because the product is a *publication*.
It produces a research note, which is a document in a publishing
tradition, and a serif at display size is what that tradition looks
like. If they ask why so light: because weight is volume, and the one
thing a credibility artifact cannot afford is to sound like it is
selling. Restraint is the argument.

**Where it came from.** Nine Refero style references were read in
full, and the two closest were Public (monochrome editorial, the serif
held light, one accent reserved for links) and Wealthsimple (editorial
display serif over a functional sans, hairline rules instead of card
chrome). Neither palette nor typeface was reused. What was carried is
the convention inversion and the hairline-over-chrome discipline. The
result must not be mistakable for either site, and is not.

**Why the shell and the note now stand on ONE ground.** They used to
be two. The shell was a cold marble `#f4f6f9` and the note kept a warm
paper `#faf8f3`, deliberately, so that the moment a note opened a
reader could feel they had moved from the chrome into the document.

The intent was right and the result was wrong. On screen it is an
eggshell rectangle sitting inside a grey page: two neutrals a few
points apart in value and clearly not the same colour, which is the
one relationship between two near-whites that always reads as a
mistake rather than as a decision. The distinction it bought was real
and small; the cost was on every screen that shows a note.

So there is one ground, `#f4f6f9`, and the note's neutrals are cooled
to sit on it — ink 16.70, soft 9.59, muted 5.08, which is the warm
muted tone's ratio exactly, so no rank moved. What carries the move
from chrome into document is what should have been carrying it all
along: the serif, the measure, the 9rem rail, the hairlines, and the
two ink bands that bound the shell and never appear inside a note.

The shell is still the frame and the note is still the object. They
are no longer two colours of white.

**One accent, `#1b3a8f`, and almost nowhere.** It is on the divergence
count and on links, and on nothing else. An accent that appears twice
is decoration; appearing once, it reads as switched on. On the home
screen it does not appear at all — there is no divergence count there
— so that screen is entirely monochrome, which is correct rather than
a miss.

**The thing that was in the code and should not have been.** The focus
ring on every control in the product was `#4f46e5`. That is Tailwind
indigo-600 to the digit, and indigo is the single most recognisable
fingerprint of a machine-generated interface. It sat on a product
whose whole argument is that a person built it carefully. It was also
measurably broken: the comment beside it claimed 4.4:1 on the bypass
link's near-black pill, and the real figure was **2.88:1**, which
fails the 3:1 that WCAG 2.2 requires of a focus indicator. The number
that justified the colour had never been true. It is `#2563eb` now, at
4.77:1, 5.17:1 and 3.50:1 on the three grounds it lands on.

**Cards came off two things.** The Get started steps and the Reports
index were both boxed. Both failed the same test: take away the
border, the fill and the radius, and nothing becomes harder to read or
to act on, because the hairlines between the columns and between the
rows already do the grouping. A container that groups what the content
already groups is decoration. It also made instructions read as a
widget dropped onto the page rather than part of it. Every research
index worth copying — OpenAI, Anthropic, Runway, Cartesia — renders
rows on the page with one hairline between them, and that is what this
does now.

**What the index says about a report.** Six rows that each said the
same thing is what showed the fault. The Company column carried the
note's own opening paragraph, which is a template — *"At N times free
cash flow the price requires X% annual growth"* — so a column of six
read as one statement repeated, and the question an index of already-
read reports exists to answer, *which of these was the one about the
deleveraging*, was the one it could not answer. It carries the variant
perception now: the sentence a note writes about this company and no
other, lifted verbatim rather than summarised, because a sentence
written in the index would be a second account of what the report
says.

Beside it, a column headed **Headline** — a word that names a
position on a page rather than anything in it — carried the
price-implied growth rate on its own. On its own it cannot be judged:
18.7% is alarming or unremarkable entirely according to what the
company has actually done. It is **Priced for** now and shows the
pair, *18.7% against 11.8% filed*. Solving a discounted cash flow
backwards is the note's stated primary output and a standard way to
read a multiple without asserting a target; against the compound the
filings themselves record, it is a judgement a reader makes in one
glance. Both figures are filed. Neither is an opinion.

**Eighty pixels of nothing.** The gap between the top bar and the
first word on the page looked like a spacing decision and was an
accounting error. Streamlit's vertical block is a flex column with a
16px gap between every child, and a child that paints nothing is still
a child: the stylesheet, two zero-height bridge frames, the bypass
link and the fixed bar are five of them, so the opening line started
at 170px for a page whose padding said 112. The count differs per
screen, which is why no single padding figure ever fixed it. Each kind
cancels its own gap now, and the bar-to-text distance is the same 58px
on home and on the generate screen.

**A link that loaded the whole site into the report.** A note shown in
the app is the `srcdoc` of an iframe, and a `srcdoc` document inherits
its base URL from the parent page — so `#s-provenance` resolves
against the *application's* URL. That was known and fixed once, for
the section bar; the fix was scoped to `nav.ar-nav` and every other
fragment link in the document still carried it. Clicking **Filed Aug
5, 2026** in the masthead navigated the frame to the app, which
rendered the entire site, top bar and all, inside the box where the
note belongs. The handler takes every fragment link now.

And a jump says where it landed. Thirty thousand pixels in one frame
leaves a reader with no sense of travel and no way to tell whether the
heading they asked for is above them or below, so the destination
washes the accent across itself for two seconds and then stops —
`:target` cannot do it, because preventing the navigation means the
fragment never changes. And the tabs above the report are not the note's own index. The note's
is sealed inside a full-height frame, so it can stick to nothing; the
shell copies it out and scrolls the page by hand. Setting `scrollTop`
directly means `scroll-margin-top` never applies — the browser is not
doing the scrolling — so the clearance has to be repeated there, and it
was 12px against a fixed 56px bar. Every section a reader reached from
those tabs landed with its heading hidden under the bar and its body
text where the heading should have been. That is the inch. Both paths
clear 113 now, and both mark where they landed.

Sections also clear 113px now rather than 53:
the note is a full-height frame inside a page whose 56px bar is fixed,
and the document it is scrolling knows nothing about that bar.

**The rule everything rests on:** one column, declared once, inherited
by everything. No descendant sets its own width, and no width is
expressed in `ch`, because a `ch` resolves against a proportional face
and lands on a fraction. The shell this replaced carried 394.017px,
528.62px and 630.59px — three container edges no two blocks could ever
share, which is what produced three competing centre axes.

One exception, stated: a paragraph of running prose may carry a reading
measure, because line length is a property of text rather than layout,
and it keeps the column's left edge so it creates no competing axis.

## Why there is one palette and no dark mode

There was a dark mode. It is gone, and the honest version of why is
worth more than the design argument that used to sit here.

It shipped half-done. The dark scheme answered every shell token and no
document token, on the assumption that a note always renders in its own
frame and keeps its paper world. That is true of the reading screen and
false of the report screen, which writes the document straight into the
page — so on the longest screen in the product the title was near-black
on near-black at 1.06:1 and the prose about 1.4:1. A page of readable
tables with invisible headings between them.

Asked which way to commit, you said to delete it: it was the last thing
you cared about and the design work mattered more. So it was deleted
rather than half-kept — thirteen tests retired with it, and
`_scheme_block("dark")` now raises deliberately with the message "no
dark scheme: this product has one palette", so nobody half-reintroduces
it by accident.

What this buys: one committed light palette, measured once, on one set
of grounds. A half-written second scheme does not fail by being ugly.
It fails by letting a light token survive on a dark ground, which is
invisible to whoever wrote it and the only thing the reader sees.

## Why the note keeps its own look

The research note was left unrestyled in that pass: its own serif
face, a 9rem left rail, square corners. It is a document, and a
document wants a second axis to scan down. The shell is chrome around
it. The two are stated as different surfaces in `DESIGN.md` rather than
smoothed into one.

## Why it refuses things

- **No discounted cash flow for a bank or a REIT.** The model discounts
  unlevered cash flow to an enterprise value and bridges to equity
  across net debt. For a deposit-funded balance sheet that bridge is
  meaningless; for a REIT valued on FFO against asset value it
  describes nothing. Realty Income's target cell reads **Declined**,
  with the reason in place.
- **No model on a stale input.** If a load-bearing line stops more than
  one filed period behind the filer's newest, the model refuses rather
  than building on a figure the company no longer reports.
- **No negative value per share.** Equity is an option with a zero
  floor. A negative residual describes leverage, not mispricing, so it
  prints NM.
- **The model may not write a number.** Every figure in prose is
  inserted by the code from filed data, and a verifier flags any that
  are not.

Declining to answer is a feature. A tool that always produces a number
produces one for the companies where it should not.

## Why these six companies

Realty Income, Costco, Lumen, ADP, Cintas, Fastenal.

Ford and Truist were dropped. Ford paired good reasoning with a +564%
headline, a blank FY2025 revenue, and a variant perception its own
table contradicted. Truist was a null note that missed a thesis sitting
in a three-day-old filing.

Cintas and Fastenal replaced them, chosen because every load-bearing
line resolves current — verified for nothing, before any money was
spent, by assembling their data and checking the tags.

**Know this before you present:** Cintas has a pending UniFirst merger
with an FTC timing agreement. Its standalone valuation therefore reads
as overvalued, because the price embeds deal completion. The note says
so and names the binary. That is correct behaviour, and someone will
ask.

---

# 5. Validation — the evidence for each claim

## The suite

1414 tests, no network, about two minutes. Every fix below was
written as a failing test first, and the failure was watched before the
fix was written.

## What the design scores, measured in the live DOM

| Layer | Before | After |
|---|---|---|
| First impression (50ms) | 41 | 74 |
| Processing fluency | 34 | 86 |
| Perception bias | 55 | 80 |

| Measure | Before | After |
|---|---|---|
| Container widths on home | 4 | 1 |
| Competing centre axes | 3 | 0 |
| Muted text contrast | 3.19:1, fails AA | 4.91:1 |
| Field boundary contrast | 1.27:1, fails | 3.27:1 |
| Type families rendering | 3 | 2 plus a monospace |

The mechanical design detector went from 22 findings to 2: one is a
mask stop that is an alpha value wearing a colour's notation, the other
a deliberate 3px severity rule in the note.

## The defects that mattered, and how each was found

**A valuation input pointing at a dead tag.** Four of six filers had a
debt or capital-expenditure mapping resolving to an XBRL concept the
company had abandoned — ADP's total debt last filed FY2011 at $37m
against real debt near $5bn. The series looked complete, so nothing
objected, and the note bridged enterprise value to equity across $4.4bn
of net cash the company does not have.

*Cause:* the resolver received about 500 bare tag names with no way to
tell a live tag from a dead one. Each concept now carries the last year
the filer reported it.

*Effect, in the output:* ADP's equity value fell from $134.2B to
$129.2B and its target from $357.68 to $345.10. Lumen stopped declining
and now leads with a real implied growth rate, because its capital
expenditure resolves to FY2025 instead of FY2013.

*Found by* checking candidate filers before paying to build notes on
them.

**Browser Back did nothing.** The listener was a JavaScript
SyntaxError: `\n` escapes were consumed by a non-raw Python string, so
the browser received a string literal split across two lines and the
script never parsed. The in-app Back buttons kept working because they
are server-side widgets — which is why the fault presented as "only
your buttons work."

*Found by* reading what the browser was actually served, not the code.

**Three tests were matching the stylesheet.** `at.markdown` returns
every markdown block, and the first is 60KB of CSS carrying every
selector and comment as text. Two tests "proved" a component rendered
while the line emitting it was deleted. A third reported that eleven
hostile passphrases **opened the gate**. They did not — "Get started"
appears in a CSS comment about phone layout.

A false positive on an authentication property is the dangerous
direction. Fixed once in a shared helper that reads the page the way a
reader sees it.

**The honest sentence was dead code.** The function carrying "locating
a quote is not establishing that it supports the claim" had no callers,
while the screen said "every claim is traced back to the document it
came from." The qualification now renders and the dead block is gone.

**Implementation vocabulary reached the reader.** Two notes carried
"the renderer will populate" inside cited sentences. Our own prompts
taught the model that word. The prompts now forbid it and a test fails
on any note that shows it.

**The first keyboard stop had an invisible focus ring** — `#faf8f3` on
`#fcfcfd`, 1.04:1, a leftover from the replaced design.

**The gate's backoff was a dead end** — field and button both removed,
frozen countdown, no instruction to reload, on the first screen.

**A note rendered through a letterbox** — 40,000px of document in a
2,000px frame. The frame is same-origin, so the note now sizes it to
its own content and the page scrolls once.

**One reviewer's reports were on every other reviewer's first
screen.** Reports a visitor generates are written to disk, so that
clicking a row on the index cannot destroy one. The store was a single
directory in a single container, and every visitor to the deployment
shares that container — so a reviewer who generated a report on a name
they were considering put that ticker at the top of the index for
everyone else holding the link, with the document one click away. On a
tool shown to portfolio managers the ticker someone chose to research
is itself the sensitive thing, and this demo goes to more than one
person. Each visitor now has a scope of their own, carried in the URL
beside the unlock token.

*Found by* reading the diff. Nothing about the running app looks
wrong, and the module's own docstring asserted the opposite.

**Dark mode stopped at the shell, and the report screen is not the
shell.** The dark scheme answered every shell token and no document
token, on the stated assumption that a note renders in its own iframe
and keeps its paper world. True of the reading screen; false of the
report screen, which writes the document's markup straight into the
page. So on the longest screen in the product the title was near-black
on near-black at 1.06:1, the prose about 1.4:1, and only the tables
survived because they paint their own white — a page of readable
tables with invisible headings between them. The run-status panel and
the progress bar went the same way.

**A chart whose caption described a different series from its bars.**
ADP's Financials row reads FY2026 5,245; the chart above it said
$5.4B. The bars were right — the `describe=` beside them read raw
operating cash flow, so the caption and the spoken description printed
operating cash flow under a label saying capital expenditure had been
taken off. $5,444m is exactly that note's operating cash flow,
recovered from its own ratios. The chart was also computing its own
free cash flow with an untagged year defaulting to zero capex, which
is verbatim the defect the valuation module documents having fixed —
surviving in a second copy because the fix was applied to one. There
is one implementation now.

**Summary statistics that contradicted their own caption.** "Excluding
the subject and extreme multiples" sat under a table whose screen
covered two of its six ratios. Realty Income shipped with a peer at a
3,473% net margin — a revenue denominator filed two orders of
magnitude out — and the printed peer mean margin read 462.8%. It now
reads 32.8%. The outlier's own row still shows its real figures:
suppressing them would be editing the data.

**A sentence that drew a conclusion it had not checked.** "The price
therefore rests on expectations not present in the filed cash flow
history" printed on every note. It follows only when the price implies
more growth than the record delivered, and on two of four it was
backwards — telling a reader to interrogate optimism in a price that
embeds caution. It compares now, and says so when there is no model to
compare against.

**The lead figure described a deduction it does not make.** Realty
Income's masthead read "Price / FFO — funds from operations, before
gains on disposal". Gains on disposal are in net income, which is the
first term of the formula. The note's own body said so four sections
down. It reads "Price / FFO proxy" now, and says it keeps those gains
in.

**A 35,000px document with no navigation past the first screen.** The
note's frame is sized to its own content so the page scrolls once
instead of through a nested scrollbar. The cost, unnoticed until it
was measured, is that the note's document never scrolls — so its
sticky section index sat at viewport-top 773 at the top and −19,227
twenty thousand pixels down. The index now lives in the shell, which
is the thing that scrolls.

**Prose outside a comment, which CSS fails silently on.** An edit left
two sentences and a dangling `*/` in the stylesheet. The browser
discarded everything to the next closing brace, the phone table rule
stopped applying, and the home table went back to overflowing a 375px
screen — the exact defect that rule exists to prevent. The suite was
green throughout, because every test about it asked whether the text
was in the stylesheet, and it was, inside the wreckage.

**The closing band, 151px off centre on one screen.** The band reaches
the window's edges by margins measured in `50%` of its parent against
`50vw`, which lands centred only when its parent is the page column.
The form screen caps its fields to a 760px measure, and the cap was
written on the block that also holds the band — so on that one screen
the arithmetic resolved against 760 instead of 1120 and the band ran
from −151 to 1289 in a 1440 window: off the left edge, short of the
right, with the page's own ground showing under it. Measured in the
running app rather than inferred. The measure is applied per child
now, and the child carrying the band is excluded.

**The arrival wash was the accent's own tint.** A jump marks its
destination for two and a half seconds, the way a desktop search marks
a result it has just scrolled to. It did that in the accent's wash —
and the accent means "the subject" everywhere else in the document, so
a pale slate band read as a surface the section was sitting on rather
than as something that had just happened to it. It is yellow now,
which belongs to no other role here and is what every find-on-page
uses to say *here*. Ink measures 14.6:1 on it, so the words the reader
came for stay readable for the whole of the wash. Scoped to the wash
alone: a peer table's subject row and a hovered link are states rather
than events and keep the accent.

**Browser Back worked on every screen but one.** The app gives each
screen its own history entry so Back means what a reader expects, and a
listener turns that into a reload, because a history change never
reaches the Streamlit server. The listener was bound to the top window
— correct on a directly served app, wrong on Streamlit Cloud, where the
app runs in an iframe. A history entry belongs to the window that
pushed it, so the entries this app writes are the *iframe's* and
popstate fires there. The screens reached by a real link kept working,
because a link is a top-level navigation the browser handles by itself,
which is exactly why it read as "only the generate screen is broken".
It listens on both windows now, one flag each so a single Back cannot
reload twice.

**The band floated in the middle of a short window.** The generate form
is the one screen whose content is shorter than the window, and the
band sat wherever the form happened to stop with a field of marble
below it — which does not read as an ending, it reads as a mistake. The
column is at least as tall as the window now and the band is pushed to
the foot of it, which costs nothing on a long screen because the
minimum stops applying. Two things were also hanging 16px below it: the
band's own negative bottom margin, a subtraction that had to match a
padding declared elsewhere and did not, and Streamlit's markdown
wrapper, which carries `margin-bottom: -1rem` of its own. Sixteen
pixels is the difference between a page that fits the window and a page
with a scrollbar on it.

**The first screen was explaining itself.** Under the opening line sat
Get started: four numbered steps, a third of the screen, telling a
reader to press the button directly beneath them, naming the two fields
the form already labels, and repeating the run length. Three of the
four were the interface describing itself to someone who could see it.
The opening line was no better — "Read a report, or generate a new
one" named the two controls under it and said nothing about what is on
the other side of them. The display line now makes the claim (research
notes from the filings, every figure sourced) and one sentence under it
carries the three facts the steps were actually for: what you supply,
where the figures are read from, and how long a run takes. The steps,
their component and their stylesheet rules are deleted rather than
hidden. The run-length claim is still checked against the measured run,
on the sentence that now carries it.

That line first went out saying *notes* and *the note*, while every
control, the bar and the index said *report*. It was flagged here as a
judgement call and left alone; the owner read it on the deployed site
and said plainly that the product generates reports. He is right, and
the flag was the wrong call — a reader meets the document twice before
touching it and is told it is two things. The word is swept now:
the opening line, the form's two captions, the download filenames and
help text, the samples screen, the empty index and the spending-cap
message. The one *note* left on any screen is "a broker note", which
is somebody else's document and is meant to read as one. Both halves
are tested — what the screen calls the document and what the controls
call it — because the fault was the gap between them.

**The form sat 151px left of where a reader looks.** The generate
screen's fields are capped to a 760px measure inside a 1120px column,
and nothing said where in that column the form goes — so it sat at the
column's left edge with 180px of marble on the right and none on the
left, and the whole screen read as having slipped sideways. It is
centred on the column, which is centred on the window, which is the
only axis anyone can see. Measured at 1512 and at 2000: form centre and
window centre to the pixel, band edge to edge, no horizontal overflow.

**A rule that stacked the columns on a phone did the opposite.** Found
while checking the new opening line at 375px: home scrolled 652px
sideways. The rule that stacks Streamlit's columns was written years of
commits ago and computed exactly as written — direction `column`, each
child 318px — and the three children still sat at x29, x369 and x709.
Streamlit's row ships `flex-wrap: wrap`, and a *wrapping* flex column
does not stack: it fills the height and starts a second column beside
the first. The stylesheet was correct, the computed styles were
correct, and the layout was the one the rule exists to prevent, which
is the whole argument for measuring in a phone viewport instead of
asserting from the sheet.

**The opening line broke in the middle of a sentence.** The display
line carried a 720px cap, written for a shorter line and for a sound
reason — no display line should run the column's full 1120px. The line
it holds now measures 892px at 42px in Newsreader 300, so the cap put
"Research reports from the" on one row and "filings. Every figure
sourced." on the next: the break fell between the subject and its verb,
and the first screen opened on half a thought. The column is the cap
instead, at 1064px of content, which is still inside the limit the
720px was reaching for, with 172px to spare and nothing set smaller to
fit. One row at 1512, 1280, 1024 and 768; three rows at 375, where
wrapping is what the phone layout wants; no horizontal overflow at any
of them.

### Examined and deliberately not changed

Three findings from reviews did not survive checking, and saying so is
part of the record:

- **Cintas reporting identical total debt in two years** was called a
  stale tag. Short-term debt rises from nil over the same period with
  total debt flat, which is what a maturing tranche reclassifying looks
  like, and the note's question to management about the intended
  permanent capital structure is the right question to ask about it.
- **The terminal-share figure taken from the baseline run** was called
  a defect. It sits beside the model value at default assumptions and
  both describe the same run; taking it from the solved run would make
  two halves of one sentence describe two different runs. What was
  wrong is that it did not say which run it meant, and now it does.
- **The gate's password field having no accessible name** was
  reported because its label is hidden with `display: none`. The
  running app's accessibility tree reads `textbox "Passphrase"`:
  Streamlit's collapsed-label mode sets `aria-label` on the input from
  the same text, so the name never depended on the label element. The
  visually-hidden replacement written for it was worse than nothing —
  it never set `display`, so it could not take effect and left a rule
  in the sheet that did nothing. Reverted.
- **Pointing the document's focus ring at the shell's focus token**
  was recommended for consistency. That rule travels with the exported
  file, which carries no shell tokens, and an undefined custom property
  invalidates the declaration — the change would have removed the focus
  outline from every downloaded note, in the name of accessibility.

## What the review panels said

A portfolio manager read four notes cold and said yes to a second
meeting. What earned it, in their words: the ADP note argues that for
that issuer the quality screen and the valuation input are the same
contaminated number — because gross profit and operating income do not
map, so the only margin series available is net margin, which carries
the client-funds spread through the largest rate move in decades — and
then refuses to resolve it from data it does not have.

They also broke the project's flagship claim. An earlier version of the
written guide said Realty Income's per-share FFO, operating cash flow
and net income "all fell across FY2022 to FY2024". The window ended at
the trough, FY2025 was higher in the same table, and the note's own
Limitations section said the finding might be wrong. The claim is now
the one the note can carry: on a net-income-plus-depreciation proxy per
diluted share, the metric fell from FY2022 to FY2024 and recovered only
partially in FY2025, still short of FY2022, while the share count more
than doubled and interest expense outgrew revenue.

**Do not say "the spread narrowed" in a room.** A reviewer checked that
sentence against the note and it does not hold: the note states the
spread is not quantifiable from the disclosure, and revenue measured
against the gross real estate balance improved in every year. The
corrected claim above is what the filings support.

Two of their findings did not hold — they were reading notes that had
already been rebuilt. Both were checked before anything changed.

---

# 6. What it does not do

Stated here rather than discovered.

- **One discount rate, 8.5%, for every filer.** A company with no net
  debt and one with negative book equity get the same number. Calling
  it a convention is honest and is not the same as having a view.
  Everything downstream inherits it, the implied figures included.

  **The implied growth is solved AT 8.5%.** The solver varies growth
  while holding everything else fixed, so the headline figure moves
  when the rate moves. An earlier draft of this page said the opposite,
  and a reviewer checked it against the code. The note leads with the
  implied requirement because it frames the price as a question rather
  than asserting a value, not because it escapes the assumption. The
  implied discount rate printed beside it is the same solve run the
  other way: each is the other's complement, each holding the other at
  a convention, and the page does not yet say so.
- **Consensus is a recommendation count, not an estimate.** The note
  publishes how many analysts rate the name a buy, a hold or a sell. It
  does not say what they expect it to earn; that data is behind a paid
  tier.
- **No segment revenue.** The SEC's `companyfacts` API is undimensioned.
- **Multiples are trailing, on the last reported fiscal year**, not
  twelve months.
- **The peer set is a vendor list**, pinnable by hand, labelled as a
  starting point.
- **Semantic citation support is unchecked.** Provenance is verified;
  inference is not.
- **An acquisition sets the growth record.** Filed revenue does not
  separate organic growth from a deal.
- **Fiscal labels follow the first-week rule**, so for some retailers
  the columns sit a year off their own 10-K cover.
- **Non-USD filers get an incomplete note, deliberately.** Monetary
  facts in another currency are refused rather than converted.
- **A report you generate outlives your reloads and not the
  container.** The rendered document is written to disk the moment it
  exists, so it joins the index on the first screen and clicking a row
  cannot destroy it. The deployment's filesystem is ephemeral, which is
  the right lifetime for a demo and the wrong one for anything you want
  to keep — download it. Each visitor sees only their own, through a
  scope carried in the URL; anyone you send that URL to sees them too.
  The browser's Back is silent unless the save actually failed, which
  is the one case where leaving loses something.
- **The samples carry the figures they were built with.** They are
  artifacts: real runs against real filings on the date shown on each
  note.
- **No active-section indicator while scrolling.**
- **A note still wants a route of its own** rather than a frame. The
  frame is sized to the note's full height so the page scrolls once,
  and the consequence is that nothing inside the note can be sticky —
  its section index is rebuilt in the shell to work around exactly
  that, and the table headers inside it cannot be recovered the same
  way. A per-note route would end both.

---

# 7. Operations

**Spend.** Each note costs about $1.10 to build. The six samples cost
roughly $13 across the rebuilds, including two that were thrown away
and rebuilt after defects were found in the output.

**Secrets.** `.env` locally, Streamlit Secrets in production. Never in
a commit — a commit guard refused two drafts of this project's own
documentation for carrying the passphrase, which is the guard working.

**The archive.** Six notes, sealed, committed as a blob. Without the
key it is bytes.

---

# 8. Asset Screener — the second product

Built 22 December 2026, from the PM's brief after he read Asset
Researcher: every openly available criterion in one place, an investor
picks the ones they care about and weights them, and every company is
ranked on exactly that. His words were "take things you care about,
quantify it, each stock has a ranking." Yours were a grocery store:
everyone is offered the same ingredients and everyone leaves with
something different.

It lives in this repository as its own package (`asset_screener/`) and
its own app (`screener_app.py`), on Asset Researcher's SEC engine, with
its own look. Since 30 December 2026 it ships inside the live site: see
"One site, two products" below.

## What it is, in one paragraph

Five hundred companies, a hundred and eleven criteria, and a screen.
The reader chooses criteria, gives each a weight and a direction, and
optionally filters; every company is scored on that screen and ranked,
against the whole universe or against its own sector. They can open any
company to see where it stands on everything, paste in a portfolio to
read it against the same screen, and add a criterion of their own by
describing it, writing a formula, or uploading their own data. Ranking
calls no model and costs nothing. The one place a model is used is
"Draft a formula", which turns a sentence into a formula for the reader
to check; the numbers are still plain arithmetic on the filings.

("Recipe" was the working name. The app says "screen" everywhere now;
the code still says `Recipe`.)

## How it is laid out

Three places in the top bar, a company search, and a Data link.

- **Screens.** Where it opens. The examples, your saved screens, and
  New screen.
- **A screen** (opened from Screens, not a tab). One page that fills
  the window. Left: who is compared (everyone or own sector), the
  criteria with a weight slider and direction each, and how they
  combine. Right, three tabs: Ranked, Analysis, Not ranked. The ranking
  re-ranks as you drag, and rows slide to their new place. Cells are
  tinted green or red by standing. Click a row for what drives its
  score; from there, the full company page.
- **Analysis** (a tab of the screen). A black band of four figures,
  then three chapters: does it hold up, what is already in the price,
  where to look next. Each section answers one question with named
  companies and filed figures, and every company opens when clicked.
  It redraws as you drag a weight. See "The third pass" below.
- **A company** (opened from a ranking, the search, or a holding). Its
  rank on the open screen, eight group scores, five strongest and five
  weakest, then every criterion and the filed financials. Each
  criterion shows the share of all companies it beats, with an arrow
  for which way is better, and a plain bar for the share of its own
  sector. "Compare with" sets up to three companies beside it.
- **Portfolio.** Laid out like a screen: on the left, the screen to
  read the holdings on and the holdings themselves; on the right, the
  result. Click a holding to open the company.
- **Criteria.** The library, with formulas and coverage. New criterion
  is a button here: describe it, write a formula, or upload a column.
- **Data.** Sources and dates. The audit and the limits are folded.

"Home", "Library" and "Your criteria" are gone as names. Home was a
page about the app; the first page is now the thing you do.

## The look, and its rules

The Screener no longer wears Asset Researcher's shell. It is white,
black and one blue, set in Inter with Space Grotesk for titles.

I went through Refero for this. The base is the Clutch reference you
picked ("Gallery"). Control sizes and the number style follow Quartr,
the motion timings and the one floating shadow follow Vercel, and the
blue rule on the selected row follows Attio. Dark mode and the Ledger
variant are removed, as you asked.

The rules, which `tests/test_screener_ui.py` enforces:

- Five text sizes: 11, 13, 16, 24, 40. Nothing between.
- Two type families. Figures are tabular with a slashed zero.
- Every colour is declared once. Blue marks what is selected or can be
  followed; it is never a button. The main button is black.
- Green and red mean better and worse than the group, nothing else.
- Lines separate things. No cards. A shadow only under a menu.
- Corners are 6px on buttons, 4px on fields.
- Colour and fill may animate. Layout does not move, except rows
  changing rank.

How the ranking page works: it is a small web component
(`asset_screener/ui/workspace/`) that scores in the browser, so a
slider does not wait on the server. `score.js` is a line-for-line copy
of `scoring.py`, and a test runs both on 40 made-up screens and fails
if any rank, score or exclusion differs. I also ran both on the real
500 companies: 16 screens, 5,378 rows, identical.

It is a desktop tool. On a phone it stacks and works, but nobody
should judge it there.

## The second design pass (23 December 2026)

What you asked for after the first review, and what changed.

- **Analysis was plopped under the table.** It is now a tab of the
  screen. The figures are worked out in `analysis.js`; the drawing is
  in `analysis-view.js`. A test recomputes every figure in Python.
- **"What moves the ranking"** is new and the most useful part. It
  shows the weight you set against the share of the score spread each
  criterion accounts for. On Quality compounder, five-year ROIC is
  weighted 25% and carries 44%.
- **Both standing columns were coloured.** The sector column is now a
  bar out from the middle, never coloured, so above and below the
  sector reads at a glance.
- **Compare with other companies** is on the company page. "Nearest in
  its sector" picks the three closest by market value.
- **Portfolio** picks its own screen, defaulting to the one open, and a
  holding opens by clicking its row. The dropdown under the table is
  gone.
- **Screen files.** The Screens page now says what a `.screen.json`
  holds, shows a five-line example, and has an example to download.
  The Criteria page prints each criterion's short name, which is what
  a file or a formula calls it.
- **Empty space and resizing.** The example cards wrap to the window.
  The screen and the portfolio fill the window. Every other page keeps
  its last line at the foot. That last line had never shown: the rule
  that hides the host's footer was hiding ours too.
- Checked at 375, 1068 and 1512 pixels wide. Nothing scrolls sideways.

## The third pass: an Analysis tab that says something (23 December 2026)

You said the first Analysis tab was "trust me": charts that restated
the screen. It was rebuilt around one rule. Every section must end in
named companies or a number that could have come out the other way.

**What it shows now**

- **Has it worked?** The screen is run again on what had been filed a
  year ago, at that day's prices, and each company's price followed to
  today. Four quarters of the old ranking, the list, and every company
  as a dot. On Quality compounder the top quarter made +6.8% and the
  list +10.9%. The page says so.
- **Who has moved on it?** Rank a year ago against rank now. A name
  that climbed while its price lagged the typical company is marked.
- **Which names survive a change of weights?** Every weight is moved at
  random between half and double, 300 times. 11 of Quality compounder's
  top 25 stay in every time. Your equal-weights comparison sits here.
- **What does the price expect of them?** The growth the price needs
  (the reverse discounted cash flow the Researcher uses) against the
  growth delivered, for the top names.
- **Same sector, same score, different price.** Pairs the screen cannot
  tell apart and the market can.
- **Who is betting against the top names?** Short sellers, insiders,
  the share price and the accounts, each read off a library criterion
  at a stated threshold. Also: bottom-quarter names insiders are buying.
- **Who is one criterion away?** Names outside the top 25 that would be
  in it without their single weakest criterion.
- **What the research notes found.** Where Asset Researcher has a note
  on a ranked company, the note's own finding is quoted beside the
  rank. Five of the six sample notes are companies in the screen.
- **Who is left out**, as before.

Gone: the score histogram, "what moves the ranking", the sector mix,
the top-quarter profile and the criteria matrix.

**What the year-ago test is not.** One year is one draw. The companies
are today's 500, so one that was bought or dropped is not counted
against the screen (survivorship). Price change only, no dividends.
Momentum, 12-month return, short interest and insider criteria have no
figure a year ago, because prices start in December 2024 and short
interest has no history; a screen using them is run without them and
the page names which. Your own formula criteria have none either.

**How the past is kept honest** (`asset_screener/history.py`):

- Only facts filed by the day are read, and only insider trades
  reported by it.
- A stored price is already divided for later splits; the share count
  filed back then is not. The split is undone in the price. Without
  this KLA, Netflix and ServiceNow were a tenth or a fifth of their
  size a year ago. Eleven companies needed it.
- Seventeen companies have a filed share count known to miss a share
  class (Visa, Berkshire). Today the provider's market value stands in.
  A year ago there is none, so their valuation figures are left blank.
- The year-ago panel takes 23 seconds to build. It is kept on disk
  beside the data and rebuilt only when the data or the formulas change.

**The two bugs you reported**

- "Add a criterion" did not reopen after the first add. Adding leaves
  the box focused, so a second click was not a focus. A click opens it
  now.
- "27" and "47" on the company page are the share of companies it
  beats. They now read "27%", the columns are titled "Share of all
  companies it beats" and "Share of its sector it beats", each
  criterion carries an arrow for which way is better, and the key says
  why some are plain: green is the top third, red the bottom third.

**Moderna's one-day rise, checked.** Its price goes from $62.96 to
$174.38 on 19 August 2026 in the price provider's data, on 199 million
shares against a usual 4 to 8 million, and trades between $133 and $175
in the days after. The second provider's quote on 22 December is
$245.46 against the first's close of $245.66 the day before, so two
independent sources agree on where it is. The move is in the data
twice, and the year-ago test now leads with the typical company, so one
stock cannot carry a quarter either way.

Research behind the choice of sections: FactSet Alpha Testing and
Portfolio123 (quantile returns, rank correlation), AQR's "Quality Minus
Junk" (the price of quality), Mauboussin (expectations in the price),
Sloan and Beneish (accruals), Cohen, Malloy and Pomorski (insiders).

## One site, two products (30 December 2026)

The Screener had nowhere to run online, so it now ships inside the
Researcher's site. One link, one passphrase.

- **The front door.** After the passphrase the screen is split in two:
  Asset Researcher on the left, Asset Screener on the right. Each half
  is one link with a blurred picture of the product behind it, and it
  reacts when the pointer is over it. On a phone the halves stack.
  (`asset_researcher/ui/door/`.)
- **Each product has an address**: `?app=researcher` and
  `?app=screener`. A link sent before there were two products, into a
  report, still opens the Researcher. The Screener's name in its top
  bar leads back to the door; from the Researcher, use the browser's
  Back.
- **How it is wired.** `app.py` is still the file the host runs. Before
  it sets the page up as the Researcher it checks which product the
  address names, and for the Screener it runs `screener_app.py` and
  stops. Nothing else about either product changed.
- **The data.** The Screener's store is 170 MB and is built from four
  providers over two hours, which the host cannot do. It travels in the
  repository sealed under `SAMPLES_KEY`, the same way the research
  notes do (`asset_screener/sealed/screener.enc`, 48 MB), with the
  year-ago and quarterly panels beside it. A reader of the public
  repository sees a blob. The host opens it on its first visit after a
  restart. After a data refresh, run
  `python scripts/pack-screener-data.py` and commit the file. Each
  commit of it adds 48 MB to the repository's history for good.
- **The sign-in screen** says "Please sign in" and names neither
  product. The browser tab says "Asset Projects" until a product is
  open.

## The last pass before it went out (30 December 2026)

Your notes after the first look at the live site, and what was done.

- **The split screen.** The halves moved by animating their width,
  which the browser lays out again on every frame, over a blurred
  picture; that was the stutter. They now slide, in a quarter of a
  second, without any layout. Both halves are set in the sign-in
  screen's type. The Screener's line no longer mentions 500 companies.
- **The flicker had three causes.**
  - The Screener drew its "Reading the filings" notice and cleared it
    on every click. It has a third of the window above it, so the page
    jumped down and back each time. It is now drawn only on the first
    read of the data.
  - This computer is set to dark. Until the browser has connected,
    Streamlit paints the theme it remembers, which was "System": every
    page load began near-black, then went grey, then white. The site
    now writes "Light" where Streamlit keeps that memory
    (`app.py:_stay_light`, and the Screener's address page). Measured
    in a dark browser: the first page of a first visit still starts
    dark, every load after it starts light. Removing that first one
    would mean editing Streamlit's own page, which was not done.
  - Streamlit dims the page to a third during a redraw and shows grey
    placeholder boxes. Neither is drawn now, in either product.
  - Coming back to a screen from a company asked the app for the whole
    panel again (several megabytes). The browser keeps it now.
- **The display sweep.** A script opened every page at four window
  widths (1100, 1280, 1440, 1920) and checked for text that is squeezed,
  cut off, covered or spilling; three reviewers then read the pictures.
  What they found and what was fixed:
  - Analysis, "What stands against the top names": a company with two
    flags lost its name (your screenshot). Flags now stack at the right
    and the name keeps its room.
  - Analysis: the two small tables' heading rows were inset from their
    columns, because their class name was also the page header's.
  - Analysis: rank figures zigzagged down "New to the top 25"; a pair
    of criteria was cut to its first name; the caption "price has not
    followed" ran out of its row; chart names printed over each other.
  - A screen's name was cut short at 1440 with half the row empty.
  - The colour key on a short screen was the wrong way round.
  - The list of example screens showed five of seven with no sign of
    more.
  - Company page: the question cards went three across and wrapped a
    word a line (now two across); the rule above "Where it stands"
    stopped short; the price chart stopped short of the page; the
    filings list was indented; a long term ran into its text.
  - The closing rule was wider than the page; the top bar's last link
    stopped short of it.
  - At a narrow window: the filter controls ran past the rail, and the
    not-ranked reasons touched their row lines.
- **Not changed, and why.** The sign-in screen's two vertical rules are
  the Researcher's page frame and were left.

## The recheck of the figures (30 December 2026)

Two people who had not written the code recomputed its figures from the
stored filings and prices, with their own code.

**What agreed.** Twenty-nine fundamental criteria for all 500 companies:
13,437 of 13,545 figures. The six price criteria for all 500: 3,000 of
3,000. Every score, rank, percentile and exclusion on Quality
compounder. The year-ago returns. On the Analysis tab, about 390
figures across three screens (the year-on gap and its range, the
within-sector gap, every correlation, the quarter-by-quarter table, the
flags, the growth the price needs): all of them. Nothing impossible in
48,259 cells.

**What was wrong, and is fixed.** Each has a test in
`tests/test_screener_fundamentals.py` or `test_screener_analysis.py`.

- **Net income before minority interests.** Freeport tags the year's
  attributable profit one way and the quarters' another, and the only
  tag with every period was profit before minority holders: $5.0bn
  where $3.4bn is Freeport's, a P/E of 14 where it is 21. CF and Simon
  the same way. About 25 more companies moved by a few percent onto
  the shareholders' figure.
- **Crown Castle's dividend.** It files dividends paid as a negative in
  the 10-K and a positive in the 10-Qs. Summed as signed, twelve months
  came to $2.3bn where $1.8bn was paid: a yield of 6.0% where it is
  4.8%. Each period is now sized before the sum.
- **Growth across a spin-off.** GE's 2025 is GE Aerospace and its 2020
  is the conglomerate; revenue "fell 4.6% a year". A growth rate is now
  blank where a later year was recast after the base year was last
  stated. 36 companies lose a five-year revenue rate that was not one.
- **Mosaic's dividend** was filed as 440,000 a share and dropped from
  the year-ago test; its return was −11.8% where it is −8.3%.
- **"Climbed into the top quarter"** counted names that were already in
  it (30 shown on Quality compounder, 17 had climbed in). And on a
  short screen "the price has not followed" was the wrong way round.
- **Wording that did not match the number.** "Price since" is a return
  with dividends and now says so. "347 companies paid one" counted all
  500, not the ones tested. The flagged headline and its sentence
  counted names with both kinds of flag differently. The criteria
  table now says which way its sign reads.
- **The quarterly panels** were sent to the browser cut to six figures,
  which swapped one adjacent pair in five of twelve quarterly rankings
  against the Python reference. They are sent whole.

**Known, and not fixed.**

- **Sempra's trailing revenue** is about 9% low. It files total revenue
  once a year and contract revenue each quarter, so the trailing figure
  is built from the component. A rule that fell back to the year fixed
  Sempra and broke Hasbro, whose annual-only tag is the inflated one;
  it was taken out. Hasbro's five-year revenue growth reads −0.4% where
  −3.0% is right, for the same reason.
- **Not checked:** whether the stored facts match what the SEC, FINRA
  and the price providers published. That is the second-provider
  comparison on the Data page, which is a different check.

## Every blank, and why (30 December 2026)

You asked whether a missing figure could be worked out, with PEG and
expectations gap as two examples. The question was put to every
criterion for every company: 63,500 figures.

- 8,810 are blank **by rule**: the criterion does not describe that
  kind of company (a bank has no gross margin). Already said on screen.
- 6,739 were blank with no reason given. Each was traced to the first
  thing that left it without a value.

**Filled: 548.** Three ways.

- *A tag the screen did not read.* Receivables on a balance sheet that
  is not split into current and long-term (BlackRock, Booking, Boston
  Scientific: 34 companies got days sales outstanding). Cost of revenue
  stated before depreciation (Ball, Casey's, Cognizant: 16 got a gross
  margin). Pre-tax income filed only as its domestic and foreign halves
  (BNY, Deckers, Illinois Tool Works). Xcel's revenue. A few more.
- *Worked out from two figures that were on file.* Diluted EPS as net
  income over diluted shares, for the companies that tag no EPS. Interest
  cover from interest paid in cash where no interest expense line is
  filed: 65 companies, Caterpillar among them.
- *Read from one tag where it had been read from two.* See below.

**Not filled, and now said: 6,196.** Every blank cell carries a
sentence: on the Company page in place of the two bars, in the screen's
side panel, and as the tooltip on a dash in the table
(`asset_screener/why.py`).

- About 2,240 because the company **has none of the thing**: "Pays no
  dividend", "Carries no inventory", "Reports no research and
  development spending", "Does not report a cost of revenue".
- About 1,950 because **the number does not exist**: "Diluted EPS has
  not grown over the period" (that is most blank PEGs), "Net income is
  zero or negative", "Equity is under a twentieth of its assets, too
  little to divide by", "Its debt cannot be read reliably from the tags
  it files".
- About 880 for **want of history**: "Fewer than 6 fiscal years of
  revenue on file", "Recast after a spin-off or disposal; no rate is
  given across it".
- About 1,080 because the line is **not filed under a standard tag**.
  This is the part that is a gap in the data. Capital expenditure is
  the largest (432 cells): ConocoPhillips, Diamondback and Airbnb state
  it under tags of their own, which the SEC's data feed does not carry.
  Reading those would mean parsing each company's own filing.

**Two things found on the way.**

- *A regression that was live for a day.* The fix for Freeport's net
  income (previous section) took a tag that only states the year over
  one that has every quarter. That is right for Freeport and wrong for
  Salesforce, whose $1.2bn annual-only tag is not its $3.6bn of
  depreciation: its EV/EBITDA read 14.5 where 11.8 is right, and
  McKesson's and Nasdaq's moved the same way. The rule is rewritten as
  one function with the four companies that decide it written above it
  (`fundamentals._trailing`), and each has a test.
- *Tags that looked like fills and were not.* Payables stated together
  with accrued liabilities moved Clorox's days payable by 45 in a year
  in which nothing happened; a utility revenue tag moved NextEra's
  revenue 7%. Both were taken back out. A blank that says why is better
  than a figure that is wrong.

**Dividends from the exchange's record (on since 31 December).** A
build stage, `dividends`, reads what each common share was paid, by
date, and each split, from the price provider. Dividend yield, payout,
cover and five-year growth read from it, and the year-ago test adds the
dividends actually paid between its two dates.

- *What it corrects.* The filing's dividends line is every dividend the
  company paid, to anyone. Boeing's 0.3% yield was its preferred
  dividend; it now reads 0 and "Pays no dividend". The same goes for the
  preferred at State Street and Occidental, and the payments to minority
  holders at Wynn and News Corp, which had roughly doubled their yields.
  67 more companies have a payout ratio (0, where it was blank) and 63
  more a five-year growth rate.
- *It is not used blind.* Over the same twelve months, the record agrees
  with the dividend per share the company files for 325 of the 349 that
  file one. Where it is more than a tenth short, the record is set aside
  and that company reads from its filings as before
  (`engine._record_holds`). Eight are: Freeport and Ford (the record has
  the base dividend and not the variable or supplemental one), BNY and
  Vivmark (a ticker with someone else's history, or none), Brown-Forman
  and Arch (nothing on the record), Honeywell (its 2026 share
  consolidation is not on the record) and KeyCorp.
- *KeyCorp is the one that is set aside wrongly.* Its latest 10-Q states
  last year's nine-month dividend as $0.41 where its own earlier filing
  said $0.615, so the filed twelve months come to five payments and the
  record's four look short. Its yield reads 5.5% from the filing, which
  includes the preferred; 4.6% is right.
- *Specials.* A special dividend counts in the twelve months paid:
  Costco's $30 makes its yield 3.4% and its payout 163%, which is what
  happened. It does not count in growth. The provider labels some
  specials and not others (T. Rowe Price's $3.00 in 2021 is on the
  record as ordinary), so growth also drops any payment more than twice
  the usual one that year.

The provider allows five calls a minute and in practice fewer: a full
run is several hours, and it resumes where it stopped.

**Other sources that would add something.** Analyst estimates, for a
forward PEG, which is what most people mean by PEG; that is licensed
data. Each company's own filing, for the lines under its own tags.

## Slow in Safari (31 December 2026)

You said the whole thing was slow in Safari. Measured in Safari's
engine (WebKit 18) beside Chrome, on the same pages: page loads and
navigation were within a fifth of each other. The screen itself was not.

| One step of | Chrome before | Safari before | Chrome now | Safari now |
|---|---|---|---|---|
| a weight slider | 0.56s | 1.11s | 0.07s | 0.11s |
| sorting a column | 0.47s | 0.94s | 0.04s | 0.09s |
| switching tab | 0.18s | 0.48s | 0.06s | 0.12s |

Three causes, in the order they cost.

- *Every row was redrawn every time.* A slider step, a letter in the
  search box or a sort rebuilt all 360 rows and laid the whole table
  out. Now the rows in the window are drawn at once and the rest a
  moment after the list stops changing.
- *The Analysis tab was rebuilt behind the table* on every step, a fifth
  of a second each. Now it is built when it is on screen or when the
  company panel is open, and otherwise a quarter of a second after the
  last change.
- *Four pinned columns in every row.* This is the part that was
  Safari's alone: it paints a pinned cell at about three times the cost
  of a plain one. They are pinned now only while the table is slid
  sideways, which is the only time there is anything to pin them
  against.

Measured in WebKit, which is Safari's engine and not Safari itself; the
test browser is Playwright's build of it. A slider dragged on the
Analysis tab still takes about 0.2s a step in both browsers: that is
the analysis being recomputed, which is what is on screen.

## Deploys (30 December 2026)

A push used to leave the live site half-updated: the entry file new,
every imported module old, and the data whatever was unpacked first.

- `app.py` now compares the commit on disk with the one the process
  started on and reloads the project's modules when they differ.
- The Screener re-opens the sealed bundle when a newer one arrives. A
  store built on your own machine is never replaced.
- The first deploy carrying these two cannot use them (the old code is
  what is running). `requirements.txt` has a line to change when a
  rebuild has to be forced.

## The user panel (24 December 2026)

Six reviewers went through the running app and the code, each as one of
the people this is for: a fundamental PM, a systematic PM, a
quantamental fund founder, an equity analyst, a trader and a quant
researcher. All six said they would take the meeting, for the same two
reasons: the screen reports its own failed year-ago test, and the
point-in-time data handling is done properly. They also agreed on what
was wrong. Everything below is fixed and has a test
(`tests/test_screener_review.py`) unless it says otherwise.

**Figures that were wrong**

- **Lowe's Beneish score of 7.25.** Its receivables went from $94m to
  $1.09bn in a year: a business bought, not sales invented. The score is
  not given where last year's receivables were under 1% of revenue.
- **No EBITDA for 75 companies**, Microsoft and Alphabet among them.
  They file depreciation and amortisation as two lines. Both are read
  now and added where the combined line is absent.
- **"Growth delivered" was a rate between two single years** of free
  cash flow. It is now between two three-year averages four years apart,
  and blank from a base under 2% of revenue.
- **Pairs** had no floor on the dearer side's yield, which gave
  "130.6x". The dearer side must earn 1% on its price, the two must be
  in one industry group, and each side shows its flags.
- **Momentum had no reading a year ago.** The provider keeps exactly two
  years of prices, four sessions too few. The test now starts on the
  first day that has one (26 Dec 2025 at the time of writing) and gives
  the date.
- **Financials.** "Financial" covered BlackRock, CME and Aon, which
  have ordinary income statements and were blank on most of the screen.
  A financial company is now a bank, an insurer, or an ordinary
  business. Health insurers stay with insurers: their cash backs claims,
  and treating it as spare cash put Humana at the top of a quality
  screen. Banks, insurers and REITs have ten criteria of their own
  (efficiency ratio, return on tangible equity, price to FFO and so on).
- **Leases** were in invested capital and not in leverage. There is a
  lease-adjusted leverage criterion. Enterprise value is unchanged,
  because operating profit is already after rent.
- **Apple read as a net borrower.** Long-term marketable securities now
  come off the debt.
- Price to book and debt to equity are blank on a sliver of equity; a
  missing receivable is no longer read as zero; an unknown Piotroski
  test is no longer a failed one; negatives are written one way.

**Claims that said more than the evidence**

- **"11 of 25 stay however the weights are moved"** counted 90% of
  runs. It says "at least nine reweightings out of ten" and gives the
  number that never leave.
- **The year-ago test** leads with the typical (median) name, because
  one stock moved a quartile's average by ten points. The gap carries
  the range it falls in when the same companies are drawn again, is
  given again within sectors, and is not coloured where chance alone
  would explain it. Each criterion is tested on its own, and the whole
  test is run again on each of the last four quarters.
- **"Who is betting against"** is now two lists: someone positioned
  against the name, and marks on the accounts. A screen's own criteria
  are left out of its tests, and a name with no figure is "untested",
  not clean.
- The return now includes dividends.

**The short screen** reads the right way round: the suspect end is red,
the labels say "more suspect", and a top quarter that lags is the screen
working. A screen has a side, set under More options.

**The table.** Columns sort. Rank, star and company stay put when the
criteria scroll. The company panel lies over the table and no longer
squeezes it to nothing. Filters are at the top of the rail. One click on
a sector shows only that sector. There is a find box, a Columns menu
(price chart, returns, value traded, short interest, next results), a
shortlist kept in the browser, and Copy tickers. Coming back from a
company keeps your row and your place.

**Portfolio.** Shorts are read as shorts: net and gross, a score for
each side, and whether the shorts belong on the other side. Weights that
add to 100 or less are kept as typed. It lists what stands against each
holding and what the screen ranks highly that you do not hold. Sector
mix is against market value.

**Company page.** Price, revenue, EPS, a price chart and an estimated
next results date. Banks, REITs and utilities are judged against their
own sector by default. Peers are by industry, then size. New sections:
what stands against it, what the price expects, what has changed in a
year, where the cash has gone, links to the filings, ten years of
statements, and "Behind a figure" (formula, inputs, ten-year history).

**Not built, and why**

- Quarterly figures (eight quarters of margins and working capital).
  The store keeps trailing twelve months and fiscal years, not single
  quarters.
- A longer valuation history. Prices are held for two years, so a
  company's multiple is set against its own past year only.
- Rebuilding last year's index membership. The repository has ticker
  renames, not index additions and deletions.
- Cross-sectional functions in the formula box (rank, sector median),
  sector neutrality per criterion, a bank's net interest margin and
  capital ratios, an insurer's combined ratio, segment data, and
  history for short interest (two settlement dates are on file).

## Small things seen on a read-through (24 December 2026)

- **A company's name printed over its ticker, with a gap before the
  score.** The Analysis tab lays out its company rows under a class
  called `co`. The ranking table's company cell had the same class, so
  it took the Analysis layout. The cell has its own class now, and the
  name, sector and score columns are only as wide as their words.
- **The criterion list** names criteria and nothing else. The count of
  companies beside each one is gone.
- **Weight / Value / Shares** on the portfolio were pushed together with
  their corners overlapping. They are three equal cells with a gap.
- **The browser's Back left the app.** Streamlit keeps a whole app at
  one address, so there was nothing to go back to. Each view now has
  its own address (`?view=Portfolio`, `?view=Company&company=KLAC`),
  and a hidden listener (`asset_screener/ui/address.py`) tells the app
  when Back or Forward changes it. A screen you have open survives
  Back; a fresh visit to a screen's address goes to the first page,
  because an open screen lives in the visit and not in the address.

## What the overnight checks found (23 December 2026)

Two independent reviews, one of the numbers and one of the new pages.
Everything below is fixed and has a test unless it says otherwise.

**Numbers**

- **Stock splits.** A 10-K restates only two prior years after a
  split, so older years stayed on the old share count. 83 companies.
  ServiceNow's share count "grew 39% a year"; Nvidia's five-year EPS
  growth read 23% and is 95%. Counts and per-share figures are now put
  on one basis.
- **Share counts filed in millions.** 17 companies. McDonald's count
  "fell 94% a year".
- **A sliver read as revenue.** Norwegian Cruise Line's 2020 revenue
  read as $173,000, so five-year growth was 793% a year. Now 50%.
- **Growth of exactly 0.0%** where one fiscal year was compared with
  itself (Ferguson). Now blank.
- **ROE on almost no equity.** HP read 2,680%. Blank when equity is
  negative at either end or under 5% of assets.
- **Inventory and payables days** no longer apply to utilities and
  energy. CenterPoint read 220,000 days.
- **Acquisition share of spending** could go negative (Nordson
  -1,928%). Now between 0 and 1.
- **Officer departures** counted an amended 8-K twice. 44 companies.
- **Pasted holdings.** "AAPL 1,000" was read as 1 share. Shorts are
  named and left out. "BRK B" is read as BRK-B.
- 401 figures changed in all.

**Pages**

- **The data floor was 0.67, not two thirds.** Three equal weights
  dropped every company missing one of them. On one such screen 168
  were ranked where 497 should be.
- An edit made just before leaving the screen was lost.
- Enter on a button could jump to a company page. Enter twice added a
  criterion twice.
- A saved screen did not show in the screen menu until reload.
- No way back to an unsaved screen from Portfolio or Screens.
- A broken screen file crashed the page. The same file could not be
  opened twice.
- The CSV export now neutralises cells a spreadsheet would run as
  formulas.

**Checked and correct:** percentile and z-score maths, the three ways
of combining, Beneish, Altman, return and volatility windows. The
browser ranking matches Python on the real data: 28 screens, 9,060
rows, no differences.

**Fixed the next morning (23 December)**

These were first written up as "left as it is". They should not have
been, and are fixed.

- **Return on capital now counts operating leases** as capital. TJX
  read 106% and reads 30%; Starbucks 78% to 19%; Chipotle 81% to 19%.
  285 companies file a lease liability. The data was rebuilt for it.
- **A ratio never sets twelve months against a fiscal year.** Some
  lines are filed once a year (interest paid at 180 companies, the
  dividend declared at 107). A ratio that uses one is now read from
  the last fiscal year, top and bottom, and the company page marks it
  "(last fiscal year)". 460 figures are read this way. Waters' gross
  margin read 77% and is 59%. A line read only to decide something,
  such as the interest check on debt, does not trigger it.
- **Company names.** All 500 read through; 76 that no rule gets right
  are listed in `config/names.yaml` (KLA, EOG, D.R. Horton,
  McDonald's).
- **Sectors.** All 500 read through; 74 moved to where they compete
  (Nike and Tapestry out of Materials, Thermo Fisher and Agilent out
  of Technology, pipelines out of Utilities). Listed in
  `config/sectors.yaml`.
- **Inventory** was blank where a company tags no total. Nike tags
  only finished goods. 11 companies now have an inventory figure and
  7 of them inventory days (Nike 110, AutoZone 289, Sysco 29).
- **Delete** on a saved screen asks first.
- **Export CSV** clicked in Chrome: 347 rows for 347 ranked companies.

Checked again after the rebuild: the browser ranking matches Python on
28 screens, 9,088 rows, no differences.

**Still open**

- **Draft a formula** fails because of the key in `.env`. It does not
  start `sk-ant-api03-` as an API key does, and the API answers
  "invalid x-api-key". Paste a key from console.anthropic.com into
  `.env` as `ANTHROPIC_API_KEY`. Nothing else in the screen uses it.
- **Lease interest is not added back to profit** in return on capital,
  so it reads a little low for heavy renters. The filings do not state
  it as a line.
- **Seven companies still have no inventory figure** (Kroger, Ulta,
  McCormick, Freeport, Newmont, EMCOR, NVR). Each files it only under
  its own tag or in parts that do not add to a whole.
- **Sectors are still ours, not GICS**, which is licensed.

## Running it

    .venv/bin/streamlit run screener_app.py

The data is built once and refreshed when you want it fresher. Each
stage is independent and picks up where it stopped:

    .venv/bin/python scripts/build-screener-data.py facts      # SEC, ~9 min
    .venv/bin/python scripts/build-screener-data.py quotes     # ~9 min
    .venv/bin/python scripts/build-screener-data.py short      # FINRA, seconds
    .venv/bin/python scripts/build-screener-data.py prices     # ~100 min
    .venv/bin/python scripts/build-screener-data.py insiders   # about 90 min
    .venv/bin/python scripts/build-screener-data.py verify     # second opinion on market values
    .venv/bin/python scripts/build-screener-data.py audit      # 23 figures against a second provider
    .venv/bin/python scripts/build-screener-data.py crosscheck # against Asset Researcher's engine

It writes `data/screener/screener.db`, about 130 MB, which is public
data and is not committed. `MASSIVE_API_KEY` in `.env` is needed only
for `prices`.

## The words you will be asked about

- **Quantamental.** Fundamental judgements expressed as numbers so they
  can be ranked. Not a third kind of investing: a fundamental investor's
  criteria, applied systematically.
- **Factor / criterion.** One measurable thing an investor cares about,
  computed the same way for every company.
- **Percentile rank.** Where a company sits among the others, 0 to 100.
  The default way a criterion becomes a score here, because one absurd
  outlier cannot distort it.
- **Z-score.** How many standard deviations from the average. Offered as
  the alternative, with the extreme 1% at each end pulled in
  ("winsorised") so an outlier cannot run the ranking.
- **Sector-neutral.** Ranking each company against its own sector, so a
  value screen is not simply a list of banks.
- **Trailing twelve months (TTM).** The last four quarters. Computed as
  last fiscal year, plus this year to date, less last year to the same
  date - all three as filed.
- **Point-in-time.** Data stored with the date it became known, so a
  past date can be reconstructed without reading later restatements.
- **Look-ahead bias.** Testing a strategy on information that was not
  available at the time. The fault point-in-time data exists to prevent,
  and the first thing a quant asks about.
- **Coverage.** The share of a recipe, by weight, a company has data
  for. Printed beside every score.

## The decisions, and why

**A new product on the old engine, not a tab.** Asset Researcher goes
deep on one company and writes prose; a screen goes shallow across
hundreds and returns a sorted list. Bolting one onto the other makes
both worse. But what a screen needs underneath - every company's filed
figures, mapped onto common line items, checked - is the engine that
already existed.

**No model anywhere in it.** Asset Researcher resolves each company's
XBRL tags with a model call, which is right for one deep report and
wrong for five hundred companies. The screen uses a fixed priority list
of tags per line item, and chooses per period rather than per company -
a tag only counts in a period it actually carries a value for, so a tag
a filer abandoned years ago cannot be picked up.

**Every fact is kept with its filing date.** Asset Researcher takes the
most recently filed value for a period, which is right for a note
written today. A screen cannot: rank "as of 2023" on figures restated
in 2024 and it has read tomorrow's newspaper. The store answers "what
was known on this date", so a backtest later is a loop around existing
code rather than a second data model. There is no backtest yet.

**Every criterion is a one-line formula, and so is the reader's own.**
The hundred and eleven built-in criteria are written in the same small
language the "Your criteria" box accepts. That is the only honest way
to promise a reader's criterion is a first-class one, and it means the
library is its own documentation: every formula is printed beside the
criterion it defines.

**The formula box cannot run code.** A formula is parsed to a syntax
tree, every node is checked against a short whitelist, and the tree is
walked by an evaluator written for it. There is no attribute access, no
indexing, no strings and no names beyond line items and the listed
functions, so there is nothing to reach the interpreter through.

**A missing value is never a low score.** A company is scored on the
criteria it has values for and its coverage is printed. Below two
thirds of the recipe by weight it is left out and listed with the
reason. A criterion that does not apply to a kind of company - a bank's
gross margin - is shown as not applicable rather than as a blank.

**Sectors are ours, not GICS.** GICS is licensed. Each company is
grouped by the industry code on its own SEC record through a table in
the repository, with a short list of named exceptions where the code is
right on paper and useless in practice (Visa is filed under business
services).

**A visitor's own criteria are theirs alone.** The computed panel is
shared by everyone using the app. A formula one visitor writes, and
above all a file one visitor uploads, lives in a per-session layer over
it and is never written into the shared copy.

## The defects that mattered, and how each was found

None of these was found by a test passing. Each was found by building
the real data and reading named companies.

**Banks topped the quality screen.** The first ranking of "Quality
compounder" was led by a credit-card lender and two asset managers.
Most of that recipe does not describe a bank, a bank had data for the
little that did, and coverage was being measured against the criteria
that *apply* - so every bank scored "100% covered" on a quarter of the
recipe. Coverage is now measured against the whole recipe, and such a
company is listed as "only 20% of this recipe applies".

**A REIT with $27bn of debt read as barely levered - twice.** Realty
Income tags its borrowings by instrument, and the by-maturity tags
caught only its commercial paper. The first fix added the instrument
tags and an interest-rate check to choose between the two readings. It
failed on the same company: the filer had changed its interest-expense
tag in 2024, so there was no interest figure, the check passed with
nothing to check, and the sliver won again. The debt is now the larger
of the two readings - each is a floor - which does not depend on the
check at all.

**Exxon had no fiscal years.** It reorganised into a new holding
company, which gave it a new SEC registration whose record starts in
July 2026. A century of filings is under the old one. Three companies
were like this; `predecessors.yaml` names the earlier registration and
the build prints both names so a wrong entry is visible.

**Exxon then had no market value.** It reports no diluted share count,
because it has nothing dilutive, so there was no share count at all.
The basic count is now the fallback.

**A 306% return on capital.** A company whose cash nearly equals its
debt plus equity has invested capital near zero, and a return on nearly
nothing is a very large number that means nothing. Below 5% of total
assets the base is treated as not measurable.

**Every price bar was a day early.** The provider stamps a session at
02:00 UTC. Read in the laptop's own zone that is the evening before,
and Monday's close was dated Sunday. Bars are dated in UTC.

**The formula box could be made to run forever.** `10 ** 10 ** 10`
is exact integer arithmetic in Python and does not return. Powers are
computed in floating point, which overflows in constant time.

**McDonald's was worth $216,000.** It tags its weighted-average share
count in millions - 711.0 - beside a cover-page count of 705,784,744,
and price times 711 is not a market value. Found by comparing every
computed market value with the quote provider's own.

**The fix for that broke every company that had split its stock.** The
first repair made net income over EPS the judge of every other share
count, since that ratio cannot be in the wrong units. But for a year
after a split, trailing EPS mixes figures from before and after it, and
Arista's market value came out 74% short. No one of the four filed
share counts can be the judge, so a count is believed when any of the
others agrees with it within a factor of two. The same comparison that
found the first fault found the second, twenty minutes later.

**Seventeen companies have share classes the filed count does not
cover.** Visa, Berkshire, Hershey, Blackstone, Fox and others: the
screen's own figure was short by a fifth to nine tenths, or absent. For
those seventeen the quote provider's market value is used, and the Data
screen says so. For the other 483 the screen's own figure - a quoted
price times a filed share count - stands, and agrees with the
provider's within 15%. The band was a third until the audit below
showed Fox and Camden sitting inside it with a class left out.

## The audit, and what it found

You asked why a price jump was left unchecked against a second source.
It should not have been, and checking one number by hand was the wrong
size of answer. The quote provider publishes its own version of 23 of
the screen's criteria, free. `build-screener-data.py audit` now
compares all 23 for all 500 companies and lists, for each, the
companies furthest apart. Moderna was the first thing it settled: the
provider has it up 678% over the year, the screen 694%.

Then it found eleven things that were wrong. Each was the name at the
top of one of those lists, read by hand, and each has a test.

- **Arista earned $3,511.** A proxy statement's pay-versus-performance
  table tags net income in the table's own units, under the same tag
  the income statement uses, two months after the 10-K. The latest
  filing won. 106 companies had at least one such figure. Proxies are
  no longer a source.
- **Comfort Systems' revenue fell 80%.** Its March 2026 10-Q dates the
  prior-year quarter as the whole of 2025. A figure in a 10-Q that is
  exactly a quarter of the year it claims to be, and that an annual
  report contradicts, is dropped.
- **Banks' revenue was their fee income.** M&T and Huntington tag net
  interest income and noninterest income and never add them. They are
  added now. A bank's revenue here is net of interest expense; a vendor
  quoting it gross will show a larger number, and that is most of the
  remaining disagreement on price to sales.
- **Camden's revenue was $13m.** A landlord's rent is lease income,
  which sits outside the revenue tag by definition.
- **DTE's revenue was $57m,** once lease income counted - a utility
  with one stray lease line. Revenue smaller than the operating profit
  beside it is a component, not a top line, and is now unknown.
- **Philip Morris shrank 12% a year.** It filed revenue with and
  without excise tax until 2022 and only without since. The larger was
  being taken.
- **Caterpillar, GM and T-Mobile had little or no debt.** They state it
  whole in the 10-K and by segment in the 10-Q, and the SEC's feed
  leaves segment figures out. The year-end figure stands where the
  quarter has none or a fragment; interest paid in cash now counts as
  evidence of debt that is not tagged.
- **Crown Castle's dividend yield was minus 6%,** and Simon Property's
  and Public Storage's were nil. One files the payment negative; the
  others tag dividends declared, not paid.
- **Utilities had 86% gross margins.** Their "cost of goods" tag is
  fuel. Gross margin is not reported for utilities or oil producers.
- **Waters and Cummins were stuck on last year.** One closes quarters
  on a Saturday and restates them to month-ends; the other files its
  year under one revenue tag and its quarters under another. Both now
  get a trailing figure.
- **DuPont grew 95%.** After a spin-off its 10-K restated 2024 and no
  filing restated the first nine months of 2024, so a trailing figure
  mixed the old company with the new. Where that happens the year-ago
  figure is left blank.

And one that was not the screen's fault but was the screen's problem:
**the SEC's own fact feed was missing recent quarters for 38
companies** - Citigroup had nothing after its 10-K, NextEra, Duke,
Southern and Prologis nothing after March - though each had filed on
time. Their trailing figures were six to nine months old beside
today's price. The build now reads those filings' own XBRL directly:
59 filings, and the figures land in the store exactly as the feed's
would have.

**The insider criteria have no second source, so their extremes were
read instead.** The company ranked last on insider buying was NRG, with
insiders selling 24% of it in a year. Five things were wrong, and none
would have shown in a test, because each is a fact about what gets
filed and not about arithmetic:

- **A large holder is not an insider.** Anyone over ten percent files a
  Form 4. LS Power sold $2.6bn of NRG it had been paid in a deal;
  Berkshire bought $595m of Lennar. The criteria say "officers and
  directors" and now count only them.
- **A company's filing index includes forms where it is the owner.**
  Bank of America showed 64 purchases in a year, every one of another
  issuer's shares by its own desks. A form is read only if it is about
  the company.
- **Joint filers each report the same shares.** Silver Lake's funds
  each file Dell's sales. The same date, price and share count under
  two names is one trade.
- **A reinvested dividend can be filed as a purchase.** Eleven Simon
  Property directors "bought" every quarter-end; the footnote on each
  line says it is dividends reinvested on restricted stock. A line
  whose footnote says so is not a purchase, and nor are the other lots
  bought on the same form the same day, which some filers leave
  unfootnoted.
- **An amended form repeats the line it corrects.** A Phillips 66
  officer's sale was filed at $2,110,482 a share and amended to
  $211.0482; with both counted she had sold $7.4bn. The amended line
  replaces the original. As a backstop, a price more than a hundred
  times the day's close, or less than a hundredth, is not used; that
  sale was the only one of 28,000 it would have caught.

All 37,485 Form 4s were then read again under these rules, with no
failed downloads. The extremes are now real: Norwegian Cruise and
Fiserv directors buying after a fall, a founder selling down. Exxon's
insider criteria are blank because its filing index does not reach
back a full year, and a count of part of a year would be wrong.

One more, in the build itself: a filing that failed to download was
counted in a total at the end of the log and the company was marked as
done. It is now named, the company is not marked, and the next run
reads it again.

After all of it, 9,352 of 10,217 compared figures agree (92%). What is
left is understood, by category: the provider counts a bank's revenue
gross, measures 13- and 26-week returns a day or two behind, computes
beta against a different index over a different window, and is itself
wrong in places (it has Constellation Energy yielding 4.4%; it pays
0.6%). Three companies are known to be wrong here and are named on the
Data screen's note: CVS, Yum and Waters report a gross margin that
leaves out costs they tag elsewhere.

**A portfolio typed on one line was read as one holding.** "AAPL 20,
MSFT 15, COST 10" came back as Apple at 100% and the rest discarded
without a word, because the parser read line by line. Found by typing a
portfolio into the running app the way a person types one. It reads
the text as a run of tokens now: a ticker starts a position and a
number straight after it is its size.

**Bank of New York Mellon had risen thirteen-fold in a year.** It moved
from BK to BNY in May 2026, and the price provider's record for BNY
before that was a municipal bond fund at ten dollars. Read as one
series the bank had a beta of 8.1. Found by looking at the extremes of
every price criterion once the history had loaded. Two fixes: the build
keeps only the unbroken run of trading days that ends today, and a
short list of renames (`former_tickers.yaml`: BNY, Marsh, Fiserv,
Block) gets its earlier history joined on, but only where the two
series meet within days and at a comparable price. After it the highest
beta in the universe is 2.5.

**The page recomputed on every click.** The cache was keyed on the data
file's modification time, and a price build touches the file every
twelve seconds for a hundred minutes. It is keyed on the build stamps.

## What is verified, and what is not

Verified, and how:

- 523 tests on the screen, no network, in the main suite. The
  arithmetic tests run on companies written out by hand, so an expected
  figure can be checked by reading the test.
- The whole pipeline was run on live SEC data for 503 companies with no
  failures, and named companies were read against it by eye.
- **Against Asset Researcher's own engine:** for the six companies it
  has already resolved by model, 522 of 525 annual figures agree across
  sixteen line items. The three that differ are one definition: the
  screen takes net income attributable to shareholders, the researcher
  took it including minority interests. The first run of this was 434
  of 445, and five of the eleven misses were a capital-expenditure tag
  the screen's lists lacked - which is what the comparison is for.
  `build-screener-data.py crosscheck` repeats it.
- **Against the quote provider, market value:** 483 of 500 agree
  within 15%. `build-screener-data.py verify` repeats it.
- **Against the quote provider, everything it also publishes:** 23
  criteria, 500 companies, 9,352 of 10,217 figures agree. See the
  section above. `build-screener-data.py audit` repeats it, and the
  Data screen shows the result criterion by criterion.
- **Price history:** the largest one-day moves in two years were
  listed, and the ones that are public knowledge are on the right days
  at the right size: Fiserv -44% on 29 October 2025, Centene -40% on
  2 July 2025, Oracle +36% and Synopsys -36% on 10 September 2025,
  UnitedHealth -22% on 17 April 2025. There are 94 moves over 22%; they
  were not each read against the news.
- All seven views were opened in a browser on real data.

Not verified, and worth knowing before you say otherwise:

- **The audit covers 23 of 111 criteria.** The other 88 are built
  from the same line items, so a wrong revenue or net income would have
  shown; but a criterion with its own inputs - inventory days, the
  accrual measures, the filing-index counts - has no second source and
  has been checked only by test and by eye.
- **Multi-year figures cross spin-offs.** DuPont's 10-K restates three
  years; its 2022 revenue is still the old company's. A five-year
  growth rate for a company that has split is not like-for-like, and
  nothing marks it.
- **Tag lists miss things.** A filer that tags a line unusually shows a
  blank. Roughly two thirds of the fundamental criteria have a value
  for at least 80% of the companies they apply to; inventory, deferred
  revenue and R&D are the thin ones, mostly because many companies
  simply do not have them.
- **The insider criteria rest on how filers fill in a form.** The
  four rules above came from reading the extremes; a mislabelled line
  that is not extreme would not have been seen. An employee-plan
  purchase filed under the open-market code, with no footnote saying
  so, counts as a purchase.
- Price history is complete: 503 tickers, two years, and each price
  criterion has a value for at least 492 of 500 companies. The ones
  without are listings younger than the window.
- **Nothing has been tested against history.** No criterion here is
  claimed to predict returns. The library's descriptions cite what the
  literature found; this tool has not reproduced any of it.

## Open, and yours to decide

- **Deploying it.** A second Streamlit app from the same repository
  works, but the data file is 130 MB and is not committed, and the
  quotes and price history are free-tier data whose terms restrict
  redistribution. A public deployment needs a decision on both.
- **The gate is duplicated.** `asset_screener/gate.py` is a clean copy
  of the logic inside `app.py`. Moving Asset Researcher onto it is a
  small change I left alone because `app.py` is live.
- **Not built:** a backtest longer than one year (needs more price
  history than the free tier gives), alerts on change, buyback timing (needs
  more than two years of prices), filing-text criteria (risk-factor
  changes), sector-specific criteria for banks and REITs, and the
  narrative-divergence score that would join the two products.
