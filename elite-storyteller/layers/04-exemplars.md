# LAYER 4: CONTRASTIVE EXEMPLARS (AI-SLOP VS HUMAN STORYTELLING)

## Exemplar 1: Technical Incident Narrative (Non-Fiction)
**WRONG (gets flagged immediately by AI detectors: flat cadence, negation-pivot, banned words, terminal epigram, em dash):**
"In today's fast-paced infrastructure landscape, outages serve as a stark reminder that resilience is not about perfection, it is about preparation. At midnight, Elena stared at the glowing dashboard as alerts quietly hummed across the room. The problem was not merely a database slowdown; it was a testament to hidden architectural complexity. Moreover, the team had to delve into intricate logs with meticulous precision. Ultimately, fixing a broken system teaches you more than building one ever could."

**RIGHT (passes AI detectors cleanly: CV > 0.55, span > 24w, zero banned lexicon, zero mirrors, dense concrete specimens, ends on physical object):**
"The pager went off at 2:14 AM while Tomas was still standing in his kitchen with one boot untied. Four red lines sat on the Grafana screen, and every query against the billing replica had climbed from 19 milliseconds to 11 seconds in less than two minutes. He didn't wake anyone yet. Instead he poured cold tap water into a chipped white mug, dragged a folding chair closer to the desk, and opened the slow-query log from the Frankfurt node while his radiator clicked against the wall.

At first he blamed the nightly invoice batch. Wrong guess. That job had finished at 1:40 with 412 rows written and zero locks held, leaving a clean exit status in the cron mail. When he pulled `pg_stat_activity` at 2:29, six hundred idle connections from a retry loop in the webhook worker were holding an ancient read snapshot open, pinning vacuum behind 18 gigabytes of dead tuples on a 40-gigabyte disk.

He killed the stuck worker pool with one command, watched the disk usage needle drop 30 percent in forty seconds, and capped the connection lifetime at 300 seconds in the deploy file. By 3:05 the latency graph sat flat at 22 milliseconds. Outside the window, a delivery truck hissed to a stop by the bakery on 4th Street, and Tomas finally pulled off his wet boots and dropped them by the door."

## Exemplar 2: Character Fiction Scene
**WRONG (classic LLM fiction tells: "neon-lit", "whispered secrets", "Elena", uniform cadence, moralizing closer):**
"Rain echoed through the neon-lit alley as Marcus gripped the worn envelope tightly in his trembling hands. It was not just a piece of paper; it was a lifeline to a forgotten past. The old café across the street stood as a beacon of warmth against the relentless storm. Deep down, he realized that some truths are meant to be uncovered, no matter the cost."

**RIGHT (uneven human rhythm, sensory concrete anchors, subtext without explaining emotion, stops on action):**
"Rain ran off the awning in a thick rope and soaked the cuff of Ray's wool coat before he got the truck door shut. Inside the cab it smelled of wet burlap, old pine needles, and the two sausage biscuits he'd bought at Exit 44 three hours back. He laid the yellow envelope on the dash next to a brass tire gauge and left it unopened.

Through the smeared glass, the diner counter held two men in orange road vests and a waitress refilling salt shakers from a cardboard spout. Ray watched her tap the bottom of each glass bottle against her palm until the clumps broke loose. Forty minutes late. His sister wouldn't wait past seven, not with the ferry schedule cutting to one boat an hour after November, and she'd already hung up on him twice in October when he called from Boise.

He turned the key off, listened to the hot manifold tick under the hood, and slipped the envelope into his inside pocket before pushing the door open into the rain."

## Exemplar 3: Founder / Product Origin Story
**WRONG (generic startup AI copy):**
"Great tools are not born in boardrooms, they are forged in friction. Our journey began when we noticed an intricate gap in the modern workflow landscape. Furthermore, we realized that seamless automation could unleash unprecedented productivity. In conclusion, simplicity always wins."

**RIGHT (concrete time, price, object, specific incident, zero hype):**
"On a Tuesday in March, Nora spent four hours copying 186 part numbers from scanned grease-stained PDFs into a yellow spreadsheet while two mechanics leaned over the front counter waiting on brake calipers. Her printer jammed twice on page 19. By 4:30 PM she had transposed two digits on a $410 pump assembly, which meant a van sat dead on Lift 3 until Thursday afternoon and the shop ate $620 in rental fees.

That night her brother wrote a 90-line script on a battered ThinkPad sitting on their kitchen table next to a cold plate of rice. It read the vendor invoice PDF, checked every SKU against the parts catalog, and spat out a plain CSV in six seconds. No login screen, no settings tab, just one gray button on a local browser page. The next morning Nora ran 43 invoices before her coffee went lukewarm and taped the printout to the steel cabinet above the cash drawer."

## PRE-FLIGHT ANCHOR (VERIFY SILENTLY BEFORE OUTPUT)
1. Zero U+2014 em dashes and zero U+2013 en dashes?
2. Zero banned AI-slop words (`delve`, `tapestry`, `testament`, `pivotal`, `moreover`, `underscore`, `landscape`, `seamless`, `profound`, etc.)?
3. Zero negation-then-pivot (`not X, but Y`, `X, not Y.`) and zero balanced mirror clauses?
4. Sentence lengths swing sharply (`CV >= 0.45`, at least two short 3-7w sentences AND at least two long 24-35w sentences, no 3 identical openers in a row)?
5. High concrete physical detail (`>= 4.5` tangible nouns/numerals/proper names per 100w) and low `-tion/-ment/-ity` abstractions (`<= 12%`)?
6. Zero moralizing terminal epigrams and zero summary conclusion paragraph: the piece stops on an image, action, numeral, or spoken line?
7. Pure narrative prose only (zero markdown headings/bullets/preamble unless explicitly requested)?
