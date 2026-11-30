# Audition test texts

Every voice reads the same texts with the same settings so results are comparable.
Settings: speed 1.0, no time-stretching, 24 kHz mono, export previews as 64 kbps mono mp3.
These are test texts, not publishable scripts.

## Text A: numbers, names, abbreviations (spoken form)

On July twentieth, nineteen sixty-nine, the Apollo guidance computer, the A G C, had about seventy-two
kilobytes of program memory. Then alarm twelve oh two flashed on the display. Why did the landing keep going?
Because the software dropped the low-priority work first and kept the critical work running.
Margaret Hamilton's team had built it that way.

## Text B: a question and an emotional beat

What would you have done in that seat? Thirty seconds of fuel left, and no time to be afraid.
Somehow, calmly, the crew kept going.

## Text C: slow, reflective close

And that is the strange lesson of that day: the machine did not fail by running perfectly.
It survived by deciding what it could afford to forget.

## Text D: niche line (one per niche, written when the niche catalog exists)

Short, factual, in the style of that niche. Placeholder until `niches.json` exists.

## What to record per voice

- clip duration per text, spoken word count (count the spoken form, e.g. "twelve oh two" is three words), words per second
- loudness (LUFS) and pitch range
- words the engine misread or mispronounced
- whether a Whisper pass recovers every word (flag mismatches such as a misheard "A G C")
