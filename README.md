# Code for "Copying is all you need: reproducing the Voynich manuscript by imitating a scribe"

Preprint of the paper: <https://doi.org/10.5281/zenodo.25258711>

Reference implementation of the procedure, the 19 statistics and the fit described in the paper.
Pure Python 3.8 or newer, standard library only.

| file | what it does |
|---|---|
| `voynich_scribe.py` | reads the transcription, generates text with the procedure, computes the 19 statistics, prints the held-out test table (the main table of the paper) |
| `fit.py` | fits the 17 parameters by evolutionary search, to the manuscript or to any other text, and tests the result |
| `other_languages_scribe.py` | the controls: the same test on six natural languages and four ciphers, with the parameters fitted to each text; reading a plain text, the changes in its alphabet, the ciphers; uses the classes of `voynich_scribe.py` |
| `choose_and_test.py` | the choice among six searches on the fitting half, then one test on the held-out half and the global p-value (how the parameters of the paper were chosen) |
| `find_pairs.py` | finds the pairs of similar letters of a text (for an alphabet file) |
| `data/` | every text with its files side by side: the manuscript (`ZL3b-n.txt`) and the control texts (`<text>.txt`), the alphabet file of each language (`<text>.alphabet.json`), and the parameters fitted to each text (`<text>.params.json`; for the manuscript `ZL3b-n.params.json`, used in the paper) |

## The transcription

The manuscript text is the ZL transliteration, version 3b, by René Zandbergen: file `data/ZL3b-n.txt`
from the transliteration page of <https://www.voynich.nu>, included here as used in the paper. The programs read
it by default; another transliteration file can be given as the first argument.
To check that a copy is the same version:

```
shasum -a 256 data/ZL3b-n.txt
bf5b6d4ac1e3a51b1847a9c388318d609020441ccd56984c901c32b09beccafc
```

## Reproducing the main result

```
python3 voynich_scribe.py
```

About 16 seconds on a computer with 10 cores. The program works in three steps and shows its progress:

1. it computes the 19 metrics of the 12 test bifolia of the manuscript and their errors (jackknife);
2. the scribe writes the test bifolia 100 times, and the same 19 metrics are computed for each pass;
3. it compares the scribe with the manuscript and prints the main table: for each metric the manuscript value,
   the procedure's mean over 100 passes, the deviation z and the verdict (|z| < 2 match, < 3 questionable,
   otherwise mismatch).

Expected: `match 19 of 19, mismatch (>3σ) 0`, sum of squared sigmas 13.1; the largest deviations are
"h2" (+1.6σ), "bifolio island" (+1.5σ) and "glyph order" (−1.2σ).
The parameters are the best of six fits (seeds 11–16), each rerun 100 times on the fitting half; chosen on the fitting half only.

Two additional checks follow, in the same table format:

- **Additional check 1:** how much four per-bifolio metrics (h2, word length, word diversity, top word share)
  vary from bifolio to bifolio, in the manuscript and in the scribe. The main table averages over all bifolia;
  this check asks whether the scribe's sheets differ from each other as much as the manuscript's do.
  Expected: all four match; word length is the weakest (the scribe varies less, −1.5σ).
- **Additional check 2:** the share of words that are found in the exemplar: 0.434 ± 0.023 in the manuscript,
  0.381 ± 0.041 in the scribe (−1.1σ). This quantity was not used in fitting, so it is an independent check.

At the end the program prints eight lines of one more text of the scribe, for illustration only.

### The global p-value

```
python3 voynich_scribe.py --p-value 1000
```

About 11 minutes on 10 cores. Nineteen statistics give nineteen chances for a deviation; this tests the table as a whole.
T is the sum of squared deviations of the main table (13.1 for the manuscript). The scribe writes 1000 more
texts, each treated exactly like the manuscript (its own jackknife errors), and each gets its own T.
p is the share of these texts with T at least that of the manuscript. Expected: median T 9.8,
95% of T below 19.1, p = 0.249 (248 of 1000); the hypothesis that the test set could be one more text of
the scribe is not rejected.

**Why the test uses only the held-out half.** The 17 parameters were tuned until the generated text matched the 11 fitting bifolia, so agreement on those bifolia is expected and proves little. The test asks whether the procedure *predicts* text it has not seen: the 12 held-out bifolia are never used in fitting. Running the check on all 24 bifolia is possible but would mix the two and is not evidence. Further support comes from more independent predictions (swapping the halves, other scribes and language B) and from the negative controls: the same fitting fails on six natural languages and four ciphers, so the procedure is not flexible enough to fit any text.

## The control texts

```
python3 other_languages_scribe.py
```

About two minutes on 10 cores. The same test, with the same layout of the manuscript's pages and lines, on ten texts
that are not the manuscript: six natural languages (Latin, Pliny; Vietnamese, Hawaiian, German, Hebrew, the Bible;
Turkish, the New Testament) and four ciphers of Pliny or of a real cipher (homophonic substitution, nomenclator, the
Copiale cipher, the Naibbe cipher). For each text the procedure was fitted
to that text (the parameters are in `data/<text>.params.json`); the question is whether it can imitate it as it
imitates the manuscript. Names of texts after the file name run only those. Expected summary:

| text        | match    | mismatch (>3σ) | sum of squared sigmas |
| ----------- | -------- | -------------- | --------------------- |
| latin       | 13 of 17 | 2              | 80.2                  |
| vietnamese  | 11 of 17 | 2              | 128.4                 |
| hawaiian    | 11 of 17 | 4              | 97.1                  |
| german      | 14 of 17 | 3              | 90.9                  |
| turkish     | 15 of 17 | 1              | 37.4                  |
| hebrew      | 9 of 17  | 5              | 116.3                 |
| homophonic  | 10 of 19 | 5              | 305.6                 |
| nomenclator | 16 of 19 | 3              | 148.7                 |
| copiale     | 14 of 19 | 2              | 58.2                  |
| naibbe      | 17 of 19 | 1              | 30.6                  |

The manuscript: 19 of 19, no mismatch, sum 13.1. For the six languages two statistics (p/f at paragraph start,
the share of gallows edits) mean nothing and are not compared. The parameters of each text were chosen as for the manuscript: the
best of six fits, chosen on the fitting passage only. The homophonic cipher and the nomenclator follow keys of about
1400 (Barbavara, Mantua 1395–1403; Sercambi, Lucca): each vowel has three symbols, used in turn, every other letter one
symbol; the nomenclator adds a one-symbol code for each of 12 common words and three null symbols. Cipher symbols
become EVA glyphs by frequency, so the scribe changes them with the manuscript's own rules. Data: `data/copiale.txt` (transcription of Knight, Megyesi
and Schaefer 2011), `data/naibbe.txt` (Greshko 2026, MIT license).

## The hand and word junctions

In the manuscript the last glyph of a word and the first glyph of the next word in the same line are coupled
("junction, bits"); across a line break the coupling disappears. In the main procedure this follows from the
scribe's habits: he does not tell a glyph pair inside a word from a pair across a space. A word written after
another word in the same line is remembered, chosen and edited together with the pair (last glyph of the
previous word, first glyph of this one). At a line start there is no previous word, so the chain breaks.
No table from the manuscript and no extra parameter are needed.

The model also chooses inside every edit (`Scribe.make_one_change`): where an edit has a
choice (which glyph to substitute and by what, where to put a gallows or an e, which front glyph, which pair
of neighbouring glyphs to swap), every possibility is tried and one is taken with weight exp(habit_strength × familiarity),
the same rule as for choosing a word. A gallows takes the place of a glyph instead of being added; an e or a
front glyph that is there is dropped half of the time. And the hand feels the length of a word: familiarity is
the sum of the pair scores divided by (number of pairs) ** `judge_power` (1 = mean per pair, length does not
matter; 0 = the whole word, every glyph is extra effort). Without the hand, random gallows insertions break
the fixed order of glyphs within words (glyph order −2.2σ in the earlier version 7); with the hand but without
`judge_power` words become too long.

**How the coupling is measured.** Mutual information between the two glyphs, minus the same quantity after the
words of each line are shuffled (a standard permutation control; the mean of several shuffles). The shuffle keeps
every line's words in place, so differences between pages, bifolia and scribes in how words start and end stay in
the baseline and cancel out; so does the small-sample bias of mutual information. A shuffle over the whole text
would let such mixing pass as coupling (a Simpson-type aggregation effect). Smith & Ponzi (2019, *Cryptologia*)
measured the same coupling against expected counts for random word order in the whole manuscript; Rozanova &
Temerev (2026, arXiv 2608.17096) with shuffle-corrected estimates. Both find it.

Only the final procedure (version 8) is included here. The earlier versions compared in the paper (random edits;
habits inside words only; a junction rule with a table from the manuscript) and their fitted parameters are in the
project repository (`scripts/`, `results/`).

## Uncertain spaces

ZL marks certain spaces with `.` and uncertain spaces with `,` (about 8% of the spaces in this section).
Both are read as word breaks (`Transcription.format`).

## Fitting

```
python3 fit.py                          # the manuscript: check on known parameters, two fits, test
python3 fit.py --generations 5          # a quick trial
```

A full fit takes several hours. The result is written to `results/params_manuscript.json` and `results/test_manuscript.md`.

### Six searches and the choice (how the parameters of the paper were found)

The parameters of the paper are not the result of one fit. For the manuscript and for every control text, `fit.py`
was run three times with two fit seeds each (six searches of 70 generations), without the test; then
`choose_and_test.py` ran every saved set 100 times on the fitting half and chose one by a rule fixed in advance (among
the sets with no metric beyond 2 sigma the smallest sum of squared deviations, otherwise the smallest sum). Only the
chosen set was then tested once on the held-out half. The commands below repeat this exactly, with the seeds of the
paper; each pair of lines is one text (the `for` line runs the three fits, the second line the choice, the test and
the p-value). Six searches take about a day for each text.

```
# the manuscript
for s in 11 13 15; do python3 fit.py --generations 70 --no-test --skip-check --fit-seeds $s $((s+1)) --out searches/manuscript/fits_${s}_$((s+1)); done
python3 choose_and_test.py manuscript searches/manuscript

# the languages
for s in 21 23 25; do python3 fit.py --generations 70 --no-test --skip-check --text data/latin.txt --alphabet data/latin.alphabet.json --fit-seeds $s $((s+1)) --out searches/latin/fits_${s}_$((s+1)); done
python3 choose_and_test.py latin searches/latin
for s in 31 33 35; do python3 fit.py --generations 70 --no-test --skip-check --text data/vietnamese.txt --alphabet data/vietnamese.alphabet.json --seed 137 --fit-seeds $s $((s+1)) --out searches/vietnamese/fits_${s}_$((s+1)); done
python3 choose_and_test.py vietnamese searches/vietnamese
for s in 61 63 65; do python3 fit.py --generations 70 --no-test --skip-check --text data/hawaiian.txt --alphabet data/hawaiian.alphabet.json --seed 147 --fit-seeds $s $((s+1)) --out searches/hawaiian/fits_${s}_$((s+1)); done
python3 choose_and_test.py hawaiian searches/hawaiian
for s in 91 93 95; do python3 fit.py --generations 70 --no-test --skip-check --text data/german.txt --alphabet data/german.alphabet.json --seed 177 --fit-seeds $s $((s+1)) --out searches/german/fits_${s}_$((s+1)); done
python3 choose_and_test.py german searches/german
for s in 81 83 85; do python3 fit.py --generations 70 --no-test --skip-check --text data/turkish.txt --alphabet data/turkish.alphabet.json --seed 167 --fit-seeds $s $((s+1)) --out searches/turkish/fits_${s}_$((s+1)); done
python3 choose_and_test.py turkish searches/turkish
for s in 71 73 75; do python3 fit.py --generations 70 --no-test --skip-check --text data/hebrew.txt --alphabet data/hebrew.alphabet.json --seed 157 --fit-seeds $s $((s+1)) --out searches/hebrew/fits_${s}_$((s+1)); done
python3 choose_and_test.py hebrew searches/hebrew

# the ciphers
for s in 21 23 25; do python3 fit.py --generations 70 --no-test --skip-check --cipher homophonic --fit-seeds $s $((s+1)) --out searches/homophonic/fits_${s}_$((s+1)); done
python3 choose_and_test.py homophonic searches/homophonic
for s in 21 23 25; do python3 fit.py --generations 70 --no-test --skip-check --cipher nomenclator --fit-seeds $s $((s+1)) --out searches/nomenclator/fits_${s}_$((s+1)); done
python3 choose_and_test.py nomenclator searches/nomenclator
for s in 21 23 25; do python3 fit.py --generations 70 --no-test --skip-check --cipher copiale --fit-seeds $s $((s+1)) --out searches/copiale/fits_${s}_$((s+1)); done
python3 choose_and_test.py copiale searches/copiale
for s in 21 23 25; do python3 fit.py --generations 70 --no-test --skip-check --cipher naibbe --fit-seeds $s $((s+1)) --out searches/naibbe/fits_${s}_$((s+1)); done
python3 choose_and_test.py naibbe searches/naibbe
```

`--generations 70` must be given for the control texts: without it `fit.py` makes 50 generations for a text or a
cipher (a shorter default for quick trials). `choose_and_test.py` writes `chosen_params.json` (the choice, written
before the test) and `choose_and_test.log` in the folder of the text; the choice, the test and the p-value take about
15 minutes for the manuscript.

#### Running the searches and checking the result

Six searches run for about a day. To keep them running when the terminal is closed (and, on macOS, the computer
awake), start a text in the background with `nohup` (and `caffeinate -i` on macOS), writing a log; for the manuscript:

```
caffeinate -i nohup zsh -c 'for s in 11 13 15; do python3 fit.py --generations 70 --no-test --skip-check --fit-seeds $s $((s+1)) --out searches/manuscript/fits_${s}_$((s+1)); done; python3 choose_and_test.py manuscript searches/manuscript' > manuscript.log 2>&1 &
tail -f manuscript.log
```

`tail -f` shows the progress (Ctrl+C stops showing it, not the run). For another text put its two lines from above
inside the quotes. On Linux leave out `caffeinate -i`.

When the run is over, the chosen set must be the same as the parameters of the paper:

```
python3 -c "import json; print('same' if json.load(open('searches/manuscript/chosen_params.json')) == json.load(open('data/ZL3b-n.params.json')) else 'DIFFERENT')"
```

(for a control text compare `searches/<text>/chosen_params.json` with `data/<text>.params.json`), and
`searches/manuscript/choose_and_test.log` must show the numbers of the paper: the chosen set with the sum 8.7 on the
fitting half, 19 of 19 on the test half, T 13.1 and p about 0.25. The seeds are fixed, so the result is the same to
the last digit. The runs of the paper were made with Python 3.14.4; another version of Python may round sums
differently and give slightly different numbers.

### The list of similar glyphs

The edit "replace a glyph by a similar one" uses groups of glyphs that can replace each other
(`Scribe.SIMILAR_GLYPHS` in `voynich_scribe.py`, Table B1 of the paper): Timm's rules (2014, arXiv 1407.6639) in full,
except chk – ckh – eke (several glyphs at once). The list is set by hand, not fitted.

## Another language

Any plain text can be fitted the same way. It is laid out on the manuscript's page and line layout;
the fit uses one passage and the test another. You need an alphabet file that tells the edits which letters
are similar, which are vowels, and which may be inserted (see `data/latin.alphabet.json`). For Latin and German (many
doubled letters, written in manuscripts with minims) the analogue of the change e/ee/eee is a known copying error: a
doubled letter is written once or a letter is written twice, and the minims (strokes of i, u, n, m) are confused
(in/m, n/u) (`"repeated_letters": true`, `"doubling_letters"`: the letters found doubled in the text). Vietnamese,
Hawaiian and Turkish have almost no doubled letters, so there a vowel is dropped or inserted; in Hebrew a vowel letter. The pairs of similar
letters are found from the text itself, the same way the manuscript's pairs (k/t, ch/sh, o/a ...) come from
how its similar words differ: `find_pairs.py` lists the most frequent one-letter differences between repeated
words; the first 20 go into `"similar_pairs"`. On the manuscript it finds k/t, r/l, o/a, ch/sh, s/d among the
first 13.

```
python3 find_pairs.py data/latin.txt
python3 find_pairs.py manuscript
```

```
python3 fit.py --text data/latin.txt --alphabet data/latin.alphabet.json
python3 fit.py --text data/vietnamese.txt --alphabet data/vietnamese.alphabet.json --seed 137 --fit-seeds 31 32
python3 fit.py --text data/hawaiian.txt --alphabet data/hawaiian.alphabet.json --seed 147
python3 fit.py --text data/german.txt --alphabet data/german.alphabet.json --seed 177
python3 fit.py --text data/turkish.txt --alphabet data/turkish.alphabet.json --seed 167
python3 fit.py --text data/hebrew.txt --alphabet data/hebrew.alphabet.json --seed 157
```

For your own text,
the text should have at least 35,000 words (or set `--starts` to other passage offsets).
For another alphabet `fit.py` uses the scribe of `other_languages_scribe.py`, `OtherAlphabetScribe` (the scribe of `voynich_scribe.py` with
the letters of that alphabet, `Language`): the same six types of change are made with the text's letters, and
the scribe chooses among all variants by familiarity wherever it does so for the manuscript. The longest word an
edit may produce (`maxlen`) is taken from the text: the length that only 0.1% of its words exceed (8 for the
manuscript, 15 for Latin, 10 for Vietnamese, 13 for Hawaiian, 15 for German, 16 for Turkish, 8 for Hebrew). The same rule is used for the ciphers: 15 for homophonic and
nomenclator, 21 for Copiale, 8 for Naibbe.

Sources of the control texts: Pliny, *Naturalis Historia* books XX–XXVII (Latin Wikisource);
*Kinh Thánh* 1934 (eBible.org, `vie1934`); the Hawaiian Bible, 1868 revision (eBible.org, `haw1868`); the Luther
Bible, 1912 revision (eBible.org, `deu1912`); the Masoretic text of the Old Testament without vowel points
(eBible.org, `hbo`). These are in the public domain. The Turkish text is the Open Basic Turkish New Testament
(Biblica 2023, eBible.org, `turobt`), licensed CC BY-SA 4.0.

The four ciphers of the controls are fitted the same way:

```
python3 fit.py --cipher homophonic
python3 fit.py --cipher nomenclator
python3 fit.py --cipher copiale
python3 fit.py --cipher naibbe
```

A cipher's symbols are EVA glyphs (see "The control texts"), so no alphabet file is needed: the scribe of the
manuscript changes them with its own rules, with all 17 parameters, and all 19 statistics are compared. The
parameters of the paper are in `data/<cipher>.params.json`.

## Where things are in the code

| paper | code |
|---|---|
| material, split into halves | `Transcription` (`load`, `format`, `select_bifolia`), `main` (every second bifolio) |
| the procedure | `Scribe` (`write`, `make_one_change`, `make_random_change_of_type`), with `HabitMemory` |
| habits along the line | `HabitMemory.glyph_pairs(word, previous)` |
| the 19 statistics (whole-text metrics) | `Metrics.whole_text_metrics` |
| uncertainty | `Metrics.jackknife`, `Comparison.compute_table_rows` |
| spread between bifolia | `Metrics.calculate_spreads_between_bifolia`, `Metrics.stability_penalty` |
| the fit | `fit.py`: `loss`, `fit`, `check_known_parameters` |
| other texts | `other_languages_scribe.py`: `Language`, `OtherAlphabetScribe`, `Cipher`, `Control`; `Transcription.lay_out` |

## Reading the code without knowing Python

A few constructs cover almost everything:

- `for word in line:` repeats the indented block for each word of the line.
- `[len(word) for word in words]` makes a list (here, of word lengths); `{key: value for ...}` makes a dictionary.
- `Counter(words)` counts how often each word occurs.
- `def name(arguments):` defines a function; the text in triple quotes below it says what it does.
- `rng.random()` is a random number between 0 and 1; `rng.choice(items)` a random element;
  `rng.choices(items, weights)` a random element with given weights. A fixed seed (`random.Random(103)`)
  makes every run give the same numbers.
- A word is a tuple of glyphs: `("q", "o", "k", "ee", "d", "y")`; `word[0]` is the first glyph, `word[-1]` the last.

## Parameters (`data/ZL3b-n.params.json`)

The settings of the generator used in the paper: 17 found by `fit.py`, and `minlen`, `maxlen` set by hand.

| Parameter | What it does | Value |
|---|---|---|
| `minlen` | Shortest word (glyphs) an edit may produce | 1 |
| `maxlen` | Longest word (glyphs) an edit may produce | 8 (for another text: the length that only 0.1% of its words exceed) |
| `p_sample` | Chance to take the source word from the exemplar bifolio; otherwise from the scribe's own earlier writing | 0.658 |
| `p_local` | When copying from own writing: chance to take it from the current bifolio rather than from everything written so far | 1 |
| `p_unchanged` | Chance to copy the source word unchanged, without any edit | 0 |
| `p_second_change` | Chance to apply a second edit after the first | 0.556 |
| `weight_similar_glyph` | Weight of the edit 'replace one glyph by a similar one' | 1.23 |
| `weight_word_start` | Weight of the edit 'change the word start' (add or drop o, y, d, s; q) | 1.76 |
| `weight_word_end` | Weight of the edit 'change the word end' | 1.23 |
| `weight_e_glyphs_count` | Weight of the edit 'add, drop or change an e' | 1.85 |
| `weight_gallows` | Weight of the edit 'a gallows takes the place of a glyph, or is deleted' | 1.21 |
| `weight_swap` | Weight of the edit 'swap two neighbouring glyphs' | 0.168 |
| `p_first` | Chance to add an extra glyph at the start of a line | 0.631 |
| `p_last` | Chance to end the last word of a line with m | 0.375 |
| `p_par` | Chance to begin a paragraph with p or f | 0.389 |
| `habit_strength` | Habit strength: how strongly the hand prefers familiar glyph pairs when choosing and editing words | 2.02 |
| `judge_power` | How the hand judges a word: 1 = mean per glyph pair (length does not matter), 0 = the whole word | 0.637 |
| `habit_half_life_lines` | Habit half-life in lines: how fast the memory of written glyph pairs fades | 583 |
| `bifolio_habit_shift` | Habit shift at each new bifolio: how much the preferences drift between sheets | 1.33 |

## License

The code (the `.py` files) and the fitted parameters (`data/*.params.json`) are under the MIT
license, see `LICENSE`. The texts in `data/` keep the licenses of their sources: the Bibles of eBible.org
(Vietnamese 1934, Hawaiian 1868, German 1912, Hebrew) and Pliny (Latin Wikisource) are in the public domain; the Turkish
New Testament is CC BY-SA 4.0 (Biblica 2023); the Naibbe text is MIT (Greshko 2026); the Copiale transcription is
from Knight, Megyesi and Schaefer (2011). The transliteration `data/ZL3b-n.txt` is the work of René Zandbergen
(<https://www.voynich.nu>).
