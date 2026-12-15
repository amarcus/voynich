#!/usr/bin/env python3
"""A copying scribe without a message: reference implementation.

This file reproduces the main result of the paper: a simple copying procedure, with parameters
fitted on half of the bifolia, reproduces the 19 statistics of the Voynich manuscript
(Herbal, Currier language A, Scribe 1) on the other half: all 19 match, none is questionable.
The scribe's habits run along the line, across word spaces, which gives the coupling between the end
of a word and the start of the next; in every edit the model chooses what is familiar, and it takes the
length of a word into account.

Usage:
    python3 voynich_scribe.py                  # prints the held-out test table (about 15 seconds)
    python3 voynich_scribe.py --runs 20        # quicker, less precise
    python3 voynich_scribe.py --p-value 1000   # also the global p-value (about 10 minutes)

data/ZL3b-n.txt is the ZL transliteration of the manuscript, version 3b, by R. Zandbergen (https://www.voynich.nu);
it is read by default, another file can be given as the first argument. Standard library only; Python 3.8 or newer.

Contents
    0. main                                        reads the data, runs the scribe, prints the tables
    1. Class Transcription: the manuscript text    load, format, select_bifolia, lay_out
    2. Classes HabitMemory, Scribe: the scribe     HabitMemory, Scribe: write, make_one_change, run_many_times
    3. Class Metrics: the metrics of a text        whole_text_metrics (19 metrics), jackknife, calculate_spreads_between_bifolia
    4. Classes Comparison, Report                  compute_table_rows, give_verdict, print_main_table

Data shapes used throughout
    word     a tuple of glyph units, e.g. ("q", "o", "k", "ee", "d", "y") for qokeedy
    line     a list of words
    page     {"name": "f10r", "lines": [(is_paragraph_start, line), ...]}
    bifolio  {"key": (quire, bifolio number), "pages": [page, ...]}
"""
import argparse
import json
import math
import random
import re
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# --- run settings ------------------------------------------------------
HERE = Path(__file__).resolve().parent
TRANSCRIPTION = HERE / "data" / "ZL3b-n.txt"   # the transliteration used when none is given
PAUSE_SECONDS = 2          # pause before each result, so that the steps can be followed on the screen
# Random seeds: fixed so that every run prints the same numbers as the paper; the values themselves are arbitrary.
STATISTICS_SEED = 103      # shuffles in the statistics of the manuscript (the same default seed as in fit.py)
FIRST_RUN_SEED = 9000      # generation runs use the seeds 9000, 9001, 9002, ...
P_VALUE_FIRST_SEED = 50000 # simulated texts for the p-value use the seeds 50000, 50001, ... (as in the paper)

# --- the alphabet of the manuscript (EVA), used by several parts of the program ---
WORD_BOUNDARY = "#"        # marks the start and the end of a word in glyph pairs
GALLOWS = {"k", "t", "p", "f", "ckh", "cth", "cph", "cfh"}   # the tall "gallows" glyphs of the manuscript
# Glyph sequences that are treated as one unit (longest first): bench glyphs, and i / e groups
# (see Transcription.to_units).
GLYPH_UNITS = sorted(["cth", "ckh", "cph", "cfh", "ch", "sh", "iiin", "iin", "in", "ii", "iir", "ir", "eee", "ee"],
                     key=len, reverse=True)


# =====================================================================
# 0. main
# =====================================================================

def main():
    # ---- 1. Read the command line ----
    """Run the test from the command line (see the usage at the top of the file)."""
    parser = argparse.ArgumentParser(description="Test of the copying-scribe procedure on held-out bifolia.")
    parser.add_argument("transcription", nargs="?", default=TRANSCRIPTION,
                        help="transliteration (default data/ZL3b-n.txt)")
    parser.add_argument("--runs", type=int, default=100, help="generation runs (default 100)")
    parser.add_argument("--p-value", type=int, default=0, metavar="RUNS",
                        help="also compute the global p-value from RUNS simulated texts (1000 in the paper; about 10 minutes)")
    arguments = parser.parse_args()

    # ---- 2. Load the data: parameters, transcription, train and test bifolia, exemplar ----
    params = Scribe.load_params(HERE / "data" / "ZL3b-n.params.json")
    raw_lines = Transcription.load(arguments.transcription)
    transcription_lines = Transcription.format(raw_lines)
    herbal_bifolia = Transcription.select_bifolia(transcription_lines, language="A", scribe="1", section="H")
    train_bifolia = herbal_bifolia[0::2]   # every second bifolio from the first: for fitting
    test_bifolia = herbal_bifolia[1::2]    # every second bifolio from the second: for the test
    exemplar = Transcription.words_of(train_bifolia[:1])           # bifolio f1+f8
    print(f"Section: Herbal, Language: Currier A, Scribe: 1, Number of bifolia: {len(herbal_bifolia)}")
    print(f"Exemplar: {len(exemplar)} words (bifolio f1+f8)")
    print(f"Train set: {len(train_bifolia)} bifolia, {len(Transcription.words_of(train_bifolia))} words")
    print(f"Test set: {len(test_bifolia)} bifolia, {len(Transcription.words_of(test_bifolia))} words")

    # ---- 3. Idle calculation: use up the same random numbers as fit.py does before the test ----
    print("\nStep 1 of 3: computing the 19 metrics of the real manuscript (test set)...", flush=True)
    rng = random.Random(STATISTICS_SEED)
    Metrics.jackknife(train_bifolia[1:], rng)  # the fitting target, as computed in fit.py (keeps the random numbers of the published run)

    # ---- 4. The 19 metrics of the manuscript (test bifolia) and their errors: jackknife calls whole_text_metrics ----
    manuscript_metrics, errors = Metrics.jackknife(test_bifolia, rng)

    # ---- 5. The scribe writes the test bifolia 100 times; the 19 metrics of each pass are computed inside
    #      (run_once calls whole_text_metrics); the main table: scribe vs. manuscript ----
    print(f"Step 2 of 3: writing the test set {arguments.runs} times with the scribe and computing the same 19 metrics",
          flush=True)
    scribe_passes = Scribe.run_many_times(test_bifolia, exemplar, params, arguments.runs, FIRST_RUN_SEED, show_progress=True)
    print("Step 3 of 3: comparing the scribe with the manuscript", flush=True)
    time.sleep(PAUSE_SECONDS)
    Report.print_main_table(Comparison.compute_table_rows(manuscript_metrics, errors, scribe_passes))

    # ---- 6. Additional check 1: does the scribe vary from bifolio to bifolio as the manuscript does? ----
    manuscript_spreads = Metrics.calculate_spreads_between_bifolia(test_bifolia)
    leave_one_out_spreads = []                     # the same, each time without one test bifolio (for the error)
    for i in range(len(test_bifolia)):
        other_bifolia = test_bifolia[:i] + test_bifolia[i + 1:]
        leave_one_out_spreads.append(Metrics.calculate_spreads_between_bifolia(other_bifolia))

    spread_rows = []
    for metric in Metrics.PER_BIFOLIO_METRICS:
        manuscript_mean, manuscript_spread = manuscript_spreads[metric]
        leave_one_out_values = []
        for i in range(len(leave_one_out_spreads)):
            other_mean, other_spread = leave_one_out_spreads[i][metric]
            leave_one_out_values.append(other_spread)
        manuscript_error = Metrics.jackknife_error(leave_one_out_values)
        scribe_spreads = []
        for i in range(len(scribe_passes)):
            pass_metrics, pass_spreads, pass_overlap = scribe_passes[i]   # one pass of the scribe: its three results
            pass_mean, pass_spread = pass_spreads[metric]                 # this metric in this pass: mean and spread between bifolia
            scribe_spreads.append(pass_spread)
        scribe_mean, scribe_deviation = Metrics.mean_and_standard_deviation(scribe_spreads)
        z = (scribe_mean - manuscript_spread) / math.sqrt(manuscript_error ** 2 + scribe_deviation ** 2)
        spread_rows.append([metric, f"{manuscript_spread:.3f} ± {manuscript_error:.3f}",
                            f"{scribe_mean:.3f} ± {scribe_deviation:.3f}", f"{z:+.1f}σ", Comparison.give_verdict(z)])

    print()
    print("Additional check 1: how much each per-bifolio metric varies from bifolio to bifolio", flush=True)
    time.sleep(PAUSE_SECONDS)
    print()
    Report.print_markdown_table(["spread between bifolia", "manuscript", "procedure", "deviation", "verdict"], spread_rows)

    # ---- 7. Additional check 2: share of words found in the exemplar; not fitted, so an independent check ----
    manuscript_overlap = Metrics.exemplar_overlap(test_bifolia, exemplar)
    leave_one_out_values = []
    for i in range(len(test_bifolia)):
        other_bifolia = test_bifolia[:i] + test_bifolia[i + 1:]
        leave_one_out_values.append(Metrics.exemplar_overlap(other_bifolia, exemplar))

    manuscript_error = Metrics.jackknife_error(leave_one_out_values)
    word_overlaps = []
    for i in range(len(scribe_passes)):
        pass_metrics, pass_spreads, pass_overlap = scribe_passes[i]   # one pass of the scribe: its three results
        word_overlaps.append(pass_overlap)

    word_overlap_mean, word_overlap_spread = Metrics.mean_and_standard_deviation(word_overlaps)
    z = (word_overlap_mean - manuscript_overlap) / math.sqrt(manuscript_error ** 2 + word_overlap_spread ** 2)
    print("\nAdditional check 2: share of words that are found in the exemplar", flush=True)
    time.sleep(PAUSE_SECONDS)
    print()
    Report.print_markdown_table(["statistic", "manuscript", "procedure", "deviation", "verdict"],
                         [["words found in the exemplar", f"{manuscript_overlap:.3f} ± {manuscript_error:.3f}",
                           f"{word_overlap_mean:.3f} ± {word_overlap_spread:.3f}", f"{z:+.1f}σ", Comparison.give_verdict(z)]])

    # ---- 8. Optional: global p-value (Monte Carlo). Could the test set be one more text of the scribe? ----
    # T of the manuscript: the sum of squared deviations of the main table. The scribe writes further texts;
    # each is treated exactly like the manuscript (its own jackknife errors) and gets its own T.
    # p = share of simulated texts with T at least that of the manuscript.
    if arguments.p_value > 0:
        scribe_means = {}
        scribe_spreads_of_metrics = {}
        for metric in manuscript_metrics:
            values = []
            for i in range(len(scribe_passes)):
                pass_metrics, pass_spreads, pass_overlap = scribe_passes[i]
                if not math.isnan(pass_metrics[metric]):
                    values.append(pass_metrics[metric])
            scribe_means[metric], scribe_spreads_of_metrics[metric] = Metrics.mean_and_standard_deviation(values)
        manuscript_t = Comparison.compute_total_squared_deviation(manuscript_metrics, errors, scribe_means, scribe_spreads_of_metrics)
        print(f"\nGlobal p-value: the scribe writes {arguments.p_value} more texts, each treated like the manuscript",
              flush=True)
        tasks = []
        for index in range(arguments.p_value):
            tasks.append((test_bifolia, exemplar, params, P_VALUE_FIRST_SEED + index))
        simulated_ts = []
        with ProcessPoolExecutor(8) as pool:
            for simulated_metrics, simulated_errors in pool.map(Scribe.write_simulated_manuscript, tasks):
                simulated_ts.append(Comparison.compute_total_squared_deviation(simulated_metrics, simulated_errors,
                                                            scribe_means, scribe_spreads_of_metrics))
                print(f"\r  {len(simulated_ts)} of {arguments.p_value} texts done", end="", flush=True)
        print()
        at_least = 0
        for i in range(len(simulated_ts)):
            if simulated_ts[i] >= manuscript_t:
                at_least = at_least + 1
        p_value = (at_least + 1) / (len(simulated_ts) + 1)
        simulated_ts.sort()
        time.sleep(PAUSE_SECONDS)
        print(f"manuscript T = {manuscript_t:.1f}; simulated texts: median T {simulated_ts[len(simulated_ts) // 2]:.1f}, "
              f"95% of T below {simulated_ts[int(0.95 * len(simulated_ts))]:.1f}")
        print(f"p = {p_value:.3f} ({at_least} of {len(simulated_ts)} simulated texts have T at least that of the manuscript)")

    # ---- 9. Print, for illustration only, a sample of text: the scribe writes one more text (seed 1, not part of the statistics) ----
    sample = Scribe(exemplar, params, random.Random(1)).write(test_bifolia)
    print("\nsample of generated text:")
    second_bifolio = sample[1]
    first_page = second_bifolio["pages"][0]
    first_lines = first_page["lines"][:8]
    for i in range(len(first_lines)):
        paragraph_start, words = first_lines[i]
        written_words = []
        for word in words:
            written_words.append("".join(word))      # a word is a tuple of glyphs: ("ch", "o", "l") -> "chol"
        print("   " + " ".join(written_words))


# =====================================================================
# 1. Class Transcription: the manuscript text
# =====================================================================


class Transcription:
    """Reading the transcription: the file, its line format, and the bifolia of one scribe.
    All methods are static: they are called on the class itself, e.g. Transcription.load(path)."""

    @staticmethod
    def load(path):
        """The lines of the transcription file, as plain text, unchanged.

        Arguments:
          path  path to the transcription file (ZL3b-n.txt)
        """
        return Path(path).read_text(encoding="latin-1").splitlines()

    @staticmethod
    def format(raw_lines):
        """Turn the text lines of the ZL transcription into the line format of this program, in order.
        Only paragraph text is kept. A page header (e.g. "<f1v> <! $Q=A $B=1 $I=H $L=A $H=1>") is remembered
        and copied into every line of its page. ZL's uncertain spaces (",") are word breaks, like certain ones (".").

        The line format:
          {"page":            page name, e.g. "f1v",
           "variables":       the page header: {"L": language, "H": scribe, "I": section, "Q": quire, "B": bifolio},
           "paragraph_start": True if the line starts a paragraph,
           "words":           list of words, each a tuple of glyphs; an unreadable word is None}

        Arguments:
          raw_lines  list of text lines of the transcription file
        """
        lines = []
        page_variables = {}
        for raw_line in raw_lines:
            if raw_line.startswith("#") or not raw_line.strip():
                continue
            page_header = re.match(r"<(f\w+)>\s*<!(.*)>", raw_line)
            if page_header:
                page_variables = dict(re.findall(r"\$(\w)=(\w+)", page_header.group(2)))
                continue
            text_line = re.match(r"<(f\w+)\.(\d+\w*),(.)(.)(.)>\s*(.*)", raw_line)
            if not text_line or text_line.group(4) != "P":      # paragraph text only
                continue
            page, text = text_line.group(1), text_line.group(6)
            paragraph_start = "<%>" in text or text_line.group(3) in "@*"
            text = re.sub(r"<![^>]*>", "", text)                 # comments
            text = re.sub(r"<[^>]*>", ".", text)                 # other markup -> word break
            text = re.sub(r"\[([^:\]]*):[^\]]*\]", r"\1", text)  # [a:b] alternatives -> first reading
            words = []
            for part in re.split(r"[.,]", text):                 # certain (.) and uncertain (,) spaces
                if not part:
                    continue
                if "?" in part:
                    words.append(None)
                    continue
                glyphs = re.findall(r"\{[^}]*\}|@\d+;|[A-Za-z]", part)
                if glyphs:
                    words.append(Transcription.to_units(tuple(glyphs)))
            if any(words):
                lines.append(dict(page=page, variables=dict(page_variables), paragraph_start=paragraph_start, words=words))
        return lines

    # Page variables of the ZL transcription used for the selection:
    #   $L  Currier language: A or B
    #   $H  scribe (hand), after L. F. Davis: 1 to 5
    #   $I  section, by the illustrations:
    #       H  herbal: one plant per page with text around it (the largest section, the start of the manuscript)
    #       A  astronomical: circles, stars, sun and moon
    #       Z  zodiac: zodiac signs with figures around them
    #       B  biological (balneological): female figures in pools and tubes
    #       C  cosmological: large circular diagrams
    #       P  pharmaceutical: jars and small plant parts
    #       S  stars: short paragraphs marked with stars in the margin
    #       T  text only, without illustrations
    #   $Q  quire, $B  bifolio within the quire
    @staticmethod
    def select_bifolia(lines, language="A", scribe="1", section="H"):
        """The bifolia of one language, scribe and section, in manuscript order.

        Arguments:
          lines     list of transcription lines: {"page", "variables" (page header), "paragraph_start", "words"}
          language  Currier language: "A" or "B"
          scribe    scribe (hand): "1" to "5"
          section   section code: "H" for the herbal (see the list above)
        """
        pages_by_bifolio = {}
        for line in lines:
            variables = line["variables"]
            in_group = (variables.get("L"), variables.get("H"), variables.get("I")) == (language, scribe, section)
            if not in_group or "Q" not in variables or "B" not in variables:
                continue
            words = [word for word in line["words"] if word]
            if not words:
                continue
            pages = pages_by_bifolio.setdefault((variables["Q"], variables["B"]), {})
            pages.setdefault(line["page"], []).append((line["paragraph_start"], words))
        return [dict(key=key, pages=[dict(name=name, lines=page_lines) for name, page_lines in pages.items()])
                for key, pages in sorted(pages_by_bifolio.items())]

    @staticmethod
    def lines_of(bifolia):
        """All lines of the bifolia, as lists of words, in order.

        Arguments:
          bifolia  list of bifolia
        """
        return [words for bifolio in bifolia for page in bifolio["pages"] for _, words in page["lines"]]

    @staticmethod
    def words_of(bifolia):
        """All words of the bifolia, in order.

        Arguments:
          bifolia  list of bifolia
        """
        return [word for words in Transcription.lines_of(bifolia) for word in words]

    @staticmethod
    def lay_out(words, layout, start=0):
        """Lay any list of words (from position `start`) into the page and line structure of the layout bifolia.

        Arguments:
          words     any list of words to lay out
          layout  bifolia whose pages and line lengths are copied
          start     position in `words` of the first word to use
        """
        result = []
        position = start
        for bifolio in layout:
            pages = []
            for page in bifolio["pages"]:
                lines = []
                for paragraph_start, line in page["lines"]:
                    lines.append((paragraph_start, words[position:position + len(line)]))
                    position += len(line)
                pages.append(dict(name=page["name"], lines=lines))
            result.append(dict(key=bifolio["key"], pages=pages))
        return result

    @staticmethod
    def to_units(glyphs):
        """Merge single EVA letters into the units the program works with: ('c','h','e','d','y') -> ('ch','e','d','y').
        A word in the file is a sequence of EVA letters; some units of the manuscript are written with several letters.

        Two kinds of units (the list is GLYPH_UNITS at the top of the file):
          ch, sh, cth, ckh, cph, cfh   one glyph of the manuscript ("bench", or a gallows inside a bench) that the
                                       EVA alphabet happens to write with two or three letters. Merging them is
                                       simply correct: otherwise one glyph would be counted as two or three.
          ee, eee, ii, iin, in, ir     a glyph repeated or a fixed group, one unit by our choice. The scribe writes
                                       these groups as stable elements ("one e / two e / three e"); other
                                       transcription alphabets (Currier, FSG) also write groups such as iin as one
                                       symbol. The choice is the same for the manuscript, the scribe and the control
                                       texts, and was made before fitting.
        Example: q o k e e d y (7 letters) -> q, o, k, ee, d, y (6 units).

        Arguments:
          glyphs  tuple of single EVA glyphs of one word
        """
        units = []
        position = 0
        while position < len(glyphs):
            for unit in GLYPH_UNITS:
                piece = glyphs[position:position + len(unit)]
                if "".join(piece) == unit and all(len(glyph) == 1 for glyph in piece):
                    units.append(unit)
                    position += len(unit)
                    break
            else:
                units.append(glyphs[position])
                position += 1
        return tuple(units)


# =====================================================================
# 2. Classes HabitMemory, Scribe: the scribe
# =====================================================================

class HabitMemory:
    """The scribe's habits: a weight for every glyph pair written, fading with a half-life in lines.

    What the memory of the hand is and why we need it

    The idea of the paper. The text of the Voynich manuscript could have been written by a person who communicated
    nothing. He copied words from an exemplar and from his own earlier writing, changing them a little each time;
    the text has no meaning. But then why is it so ordered? Glyphs stand in a strict order within words, words have
    stable beginnings and ends, neighbouring words are linked, sheets resemble themselves. Random changes would
    give a mess.

    The answer is the memory of what was written. Give a person a long text to write in an unknown language, or
    plain nonsense, and he will not invent every word anew. He will repeat from memory what he has already
    written, look at what he wrote before (on this page, in the line above, just now in this line) and keep to
    familiar combinations of glyphs. He has no meaning to tell him which word is needed, so what he has already
    seen and written becomes his support. The changes in the words are then not random: they are drawn towards
    the familiar.

    How it works in the code

    Think of the scribe's memory as a notebook: for every pair of glyphs there is a number, how often the scribe
    has already written the second glyph right after the first.
      1. Empty memory (__init__). The notebook is created empty; the Scribe then fills it with the exemplar.
         It is set how fast the scribe forgets: after how many lines the old weighs half as much (parameter
         habit_half_life_lines).
      2. How the scribe sees a word (glyph_pairs). He remembers glyph pairs, not words. dy is "start -> d",
         "d -> y", "y -> end". If the word before it in the line was ol, the first pair is "l -> d", across
         the space.
      3. Remember what is written (remember). The numbers of all pairs of the written word grow.
      4. Forgetting (fade_by_one_line). After every line the old loses a little weight and fresh writing weighs
         more.
      5. How familiar a word is (familiarity). For each pair: how often has the scribe written exactly this glyph
         after that one? The answers add up to a score, divided in part by the number of pairs (judge_power), so
         that extra length is a little "strange". The scribe uses this score in every choice.
      6. A new sheet (shift_at_new_bifolio). The numbers in the notebook change a little at random
         (bifolio_habit_shift), so the sheets differ from each other.

    Technically, instead of shrinking all old weights after each line, new writing gets an ever larger weight
    (`increment`); only ratios of weights matter, so the effect is the same and much cheaper."""

    ALPHABET_SIZE = 30      # for smoothing
    RESCALE_LIMIT = 1e8

    def __init__(self, half_life_lines):
        """Empty habits.

        Arguments:
          half_life_lines  habit half-life in lines (parameter habit_half_life_lines)
        """
        self.pair_weight = {}        # (a, b) -> weight of b written after a
        self.preceding_weight = {}   # a -> total weight of pairs starting with a
        self.increment = 1.0
        self.length_power = 1.0      # judge_power: 1 = mean per glyph pair, 0 = the whole word
        self.growth_per_line = 1.0 / (0.5 ** (1.0 / max(1.0, half_life_lines)))

    @staticmethod
    def glyph_pairs(word, previous=None):
        """Splitting of a word into a chain of transitions from glyph to glyph: this is how the scribe sees a word.

        Imagine copying a text in an unknown alphabet. You do not recognise words; to you they are chains of
        signs. You draw sign after sign, and each next one is prompted by the previous one: "after this hook
        there usually comes that loop". What stays in your head is not a dictionary but a sense of what usually
        follows what.

        dy is, to the scribe, "start -> d", "d -> y", "y -> end": ('d','y') -> ('#','d'), ('d','y'), ('y','#').

        Across a space it is the same: the start of a new word follows from the glyph that ended the previous one
        (after ol: "l -> d", i.e. ('l','d'), ('d','y'), ('y','#')). At a new line you lift your eyes and your
        hand, and this thread breaks: the start pair is again ('#', first glyph).

        Arguments:
          word      tuple of glyphs
          previous  the previous word of the line, or None at a line start
        """
        start = previous[-1] if previous else WORD_BOUNDARY
        sequence = (start,) + word + (WORD_BOUNDARY,)
        return zip(sequence, sequence[1:])

    def remember(self, word, previous=None):
        """Modelling of habituation: every written word makes its glyph combinations a little more familiar
        to the scribe.
          - The word itself is not stored; only the pairs of neighbouring glyphs are strengthened. After chol,
            the combinations "start-ch", "ch-o", "o-l", "l-end" are a little more familiar to the scribe.
          - This method gives no score to words. It changes the memory; the score is given later by familiarity,
            which looks into this memory.
          - So the score grows for any word that contains these combinations, not only for the written one.
          - Other continuations after the same glyphs become, by comparison, a little less familiar to the
            scribe: if o follows ch more and more often, ch-e seems rarer.
          - Fresh writing counts more than old (the weight `increment` grows after every line).

        Arguments:
          word      the written word
          previous  the previous word of the line, or None
        """
        for pair in HabitMemory.glyph_pairs(word, previous):
            self.pair_weight[pair] = self.pair_weight.get(pair, 0.0) + self.increment
            self.preceding_weight[pair[0]] = self.preceding_weight.get(pair[0], 0.0) + self.increment

    def fade_by_one_line(self):
        """Modelling of forgetting: the more lines the scribe has written, the weaker he remembers the first ones.
        Called after every line: the old fades by one line, so that after habit_half_life_lines lines it weighs
        half as much.

        Imagine copying nonsense: the combinations of the last lines are "in your ear", while what was many pages
        ago gradually fades. It is not forgotten completely, it only counts less and less.

        In the model, after every line everything written before loses a little weight. The parameter
        habit_half_life_lines sets after how many lines the old weighs half as much. The fitted value is about
        550 lines, so forgetting is very slow: over the whole text the first lines lose less than half of their
        weight.

        Technically the old weights are not reduced: new writing gets an ever larger weight (`increment`), and only
        ratios of weights matter. The result is the same and much cheaper to compute. When the numbers grow too
        large, all of them are divided back.
        """
        self.increment *= self.growth_per_line
        if self.increment > self.RESCALE_LIMIT:
            scale = self.increment
            for pair in self.pair_weight:
                self.pair_weight[pair] /= scale
            for glyph in self.preceding_weight:
                self.preceding_weight[glyph] /= scale
            self.increment = 1.0

    def familiarity(self, word, previous=None):
        """A score of the word: how much it resembles what the scribe has already written.

        In plain words:
          1. Cut the word into pairs of neighbouring glyphs: dy is "start-d", "d-y", "y-end".
          2. For each pair ask: "have I often written this?" Often: a good pair; rarely: a bad one; never: a very
             bad one.
          3. Add the answers up into one score.
          4. Correct a little for length, so that long words do not lose only because they are long; extra
             length still hurts a little.
        The higher the score, the more "native" the word is to the scribe. Whenever the scribe chooses (which word
        to take, how to edit it, whether to keep the edit), the option with the higher score is more likely, so
        the text is drawn towards the familiar.

        Exactly: the log probability of the word's glyph pairs under the current habits (after `previous`, if
        given), divided by (number of pairs) ** length_power: the mean per pair when length_power is 1 (length
        does not matter), the whole word when it is 0 (every extra glyph is extra effort).

        Arguments:
          word      the word to judge
          previous  the previous word of the line, or None
        """
        smoothing = 0.05 * self.increment
        total = 0.0

        # added one by one (not with sum(), which since Python 3.12 rounds differently): the published runs did so
        for pair in HabitMemory.glyph_pairs(word, previous):
            total += math.log((self.pair_weight.get(pair, 0.0) + smoothing)
                              / (self.preceding_weight.get(pair[0], 0.0) + smoothing * self.ALPHABET_SIZE))

        pair_count = len(word) + 1
        if self.length_power == 1.0:
            return total / pair_count
        return total / pair_count * pair_count / pair_count ** self.length_power

    def shift_at_new_bifolio(self, bifolio_habit_shift, rng):
        """Shift of the habits at a new bifolio: they shift a little every time the scribe sits down at a new sheet.
        It is not a reset: the memory is kept, the habits only move a little to one side or the other.

        Imagine copying nonsense not in one sitting but on different days. Each time you sit down a little
        different: yesterday your hand drew some combinations more willingly, today others. The general style is
        the same, the shades differ.

        In the model, before every new bifolio every familiar glyph combination becomes, at random, a little
        stronger or a little weaker: its weight is multiplied by exp(bifolio_habit_shift * N(0, 1)). The parameter
        bifolio_habit_shift sets how far the habits can shift.

        This is why the sheets of the manuscript differ from each other while the text within one sheet resembles
        itself: the "islands" of the bifolia.

        Arguments:
          bifolio_habit_shift  strength of the shift (parameter bifolio_habit_shift)
          rng    random number generator
        """
        for pair in sorted(self.pair_weight):
            self.pair_weight[pair] *= math.exp(bifolio_habit_shift * rng.gauss(0, 1))
        self.preceding_weight.clear()
        for pair, weight in self.pair_weight.items():
            self.preceding_weight[pair[0]] = self.preceding_weight.get(pair[0], 0.0) + weight


class Scribe:
    """The scribe who writes the text.

    The idea goes back to Timm and Schinner (2020): the text of the manuscript was produced by self-citation,
    the scribe copies words he has already written and changes them a little. Here the scribe also has an
    exemplar: one sheet in front of him. For every word he either takes a word of the exemplar or a word of his
    own earlier writing; in the fitted parameters about two words in three come from the exemplar (p_sample
    0.66) and one in three from his own writing, all from the current sheet (p_local 1.0). Every word is then
    changed a little (none is copied unchanged, p_unchanged 0); how it is changed is chosen by the memory of
    what he has written (HabitMemory).

    How the scribe works, in plain words (with the methods that do it):

    Think of a person who does not understand what he writes. One exemplar sheet lies in front of him, and he has
    to fill pages with text.

    1. Before he starts (__init__). When he starts copying, he looks at the exemplar almost all the time, so at
       the start his choices follow the glyph combinations of the exemplar. We model this by filling HabitMemory
       with the glyph pairs of the exemplar before he writes the first word (HabitMemory.remember, for every word
       of the exemplar). This stands for the sheet lying in front of him, not for anything he has learnt or
       remembers; he does not read or understand it. As he writes on, he relies more and more on his own writing,
       and the weight of the exemplar slowly fades (HabitMemory.fade_by_one_line).

    2. A new bifolio. From one bifolio to the next the scribe's habits shift a little
       (HabitMemory.shift_at_new_bifolio): he may sit down in a different mood, may have forgotten something,
       and so on. He also starts the sheet with some words of his earlier writing "at hand": it is
       natural that a scribe remembers some words he has written, and the more familiar ones more readily
       (choose_familiar_word). In the model these are 30 words (WORDS_AT_HAND), a fixed number, not fitted; the words
       he writes on this sheet are added to them, and from this set he takes most of the words he copies from his own
       writing (p_local).

    3. How each new word is written.
       - The scribe looks either at the exemplar or at what he has written before, and writes something similar to a
         word he sees there. In the model a word is chosen as the model for the new one: with probability
         p_sample a random word of the exemplar; otherwise a word of his own earlier writing, the more familiar
         ones more likely (choose_familiar_word), usually from the words at hand on this sheet (probability p_local),
         sometimes from everything written so far.
       - Usually he does not write it exactly the same but changes it a little; only with probability p_unchanged
         is the word written unchanged.
         The model simulates this by applying one or sometimes two changes to the word (modify_chosen_word,
         p_second_change). The type of change is chosen at random: a similar glyph, the start or the end of the word,
         the e's, a gallows, or two neighbouring glyphs swapped (weights weight_*). For this type of change the model
         considers all the ways to make it (chol can become shol, chal or chor) and picks one of them; a more
         natural-looking result (more like the exemplar and his earlier writing) is more likely to be picked
         (make_one_change, choose_edited_word). If after the change the word looks more natural than before,
         the change is kept; if it looks less natural, it is usually dropped and the model tries again, up to
         three times, then keeps the original word.
       - The glyph combinations of the written word become a little more familiar (HabitMemory.remember).

    4. Words within a line. A space is not a special place for the scribe: the first glyph of a new word
       follows the last glyph of the previous word just as any glyph follows the one before it inside a word.
       In the model the pair across the space counts like any other glyph pair (the argument `previous` of
       glyph_pairs, familiarity and remember). At a line start there is no previous word, so the chain breaks.

    5. Line decoration (decorate_line): sometimes a special glyph at a line start (p_first), p or f at a paragraph
       start (p_par), m at a line end (p_last).

    6. Forgetting (HabitMemory.fade_by_one_line): after every line the older habits fade a little.

    The result is a text that looks like the Voynich manuscript: words that are "relatives" of each other,
    repeats, similar sheets; but it carries no meaning. All of this behaviour is set by 17 numbers (params).

    The 17 parameters were not set by hand but found by fitting (fit.py). The scribe writes the 11 training
    bifolia (the train set without the exemplar) many times with different parameters; an evolutionary search
    (32 candidate sets, the 8 best kept and varied, 70 generations, two independent runs) looks for the
    parameters whose text is closest to the manuscript on these bifolia: the sum over the 19 metrics of the
    squared deviation, each measured in units of its error, plus a penalty if the sheets vary too much or too
    little from each other. The test bifolia are not used in fitting. Two more values are set by hand: the
    shortest and the longest word an edit may produce (minlen 1, maxlen 8).

    Arguments (of Scribe(...)):
      exemplar  list of the words of the exemplar bifolio, in order (the scribe's model sheet)
      params    dictionary of the parameters (see data/ZL3b-n.params.json):
                p_sample               chance that the model word comes from the exemplar (otherwise from own writing)
                p_local                ... from the words at hand on this sheet rather than from everything written
                p_unchanged            chance to write the word unchanged
                p_second_change        chance of a second change
                weight_similar_glyph   weight of the change "a similar glyph"
                weight_word_start      weight of the change "the start of the word"
                weight_word_end        weight of the change "the end of the word"
                weight_e_glyphs_count  weight of the change "the number of e's"
                weight_gallows         weight of the change "a gallows"
                weight_swap            weight of the change "two neighbouring glyphs swapped"
                judge_power            how length counts in familiarity: 1 mean per glyph pair, 0 the whole word
                habit_strength         how strongly the more familiar is preferred (beta in the paper)
                habit_half_life_lines  half-life of the habits, in lines (forgetting)
                bifolio_habit_shift    shift of the habits at each new bifolio (sigma in the paper)
                p_first                chance of an extra glyph at the start of a line
                p_last                 chance of a final m at the end of a line
                p_par                  chance of p or f at the start of a paragraph
                minlen                 shortest word a change may produce (set by hand, not fitted)
                maxlen                 longest word a change may produce (set by hand, not fitted)
      rng       random number generator
    """

    # Constants of the word edits (EVA glyphs)
    # Similar glyphs: groups of glyphs that can replace each other (Table B1 of the paper): Timm's rules (2014,
    # arXiv 1407.6639) in full, except chk - ckh - eke (chk and eke are several units; this change replaces one)
    SIMILAR_GLYPHS = [["in", "iin", "iiin"], ["e", "ee", "eee"], ["ee", "ch"], ["ch", "sh"], ["k", "t", "p", "f"],
                      ["o", "a"], ["o", "y"], ["n", "r", "m"], ["l", "r", "m"], ["r", "s"], ["s", "d"]]
    PREFIX_GLYPHS = ["o", "y", "d", "s"]   # weighted by the exemplar: words that occur there with and without the glyph
    FINAL_GLYPHS = ["y", "l", "r", "iin", "in", "s", "m", "n"]   # weighted by how often each ends a word of the exemplar
    INSERTABLE_GALLOWS = ["k", "t", "ckh", "cth"]   # weighted by how often each occurs in the exemplar
    E_FORMS = ("e", "ee", "eee")
    LINE_START_GLYPHS, LINE_START_WEIGHTS = ["y", "d", "s", "t"], [107, 85, 37, 26]   # first glyph of lines, fitting half
    # The six types of change; the weight of a type is the parameter "weight_" + type
    CHANGE_TYPES = ("similar_glyph", "word_start", "word_end", "e_glyphs_count", "gallows", "swap")
    # Words of his earlier writing the scribe has "at hand" at the start of each bifolio (a fixed number, not fitted)
    WORDS_AT_HAND = 30

    def __init__(self, exemplar, params, rng):
        self.exemplar = exemplar
        self.params = params
        self.rng = rng
        self.similar_glyphs = Scribe.similar_glyph_options()

        # the gallows the scribe inserts, as often as he sees them on the exemplar sheet in front of him
        gallows_counts = Counter(glyph for word in exemplar for glyph in word if glyph in Scribe.INSERTABLE_GALLOWS)
        self.insertable_gallows_weights = [gallows_counts[glyph] or 1 for glyph in Scribe.INSERTABLE_GALLOWS]

        # a front glyph is added as often as the exemplar shows a word both with and without it (dain / odain)
        vocabulary = set(exemplar)
        self.prefix_weights = [sum(1 for word in vocabulary if word[0] == glyph and word[1:] in vocabulary) or 1
                               for glyph in Scribe.PREFIX_GLYPHS]

        # a final glyph is put as often as it ends a word of the exemplar
        final_counts = Counter(word[-1] for word in exemplar)
        self.final_weights = {glyph: final_counts[glyph] or 1 for glyph in Scribe.FINAL_GLYPHS}
        self.habit_strength = params["habit_strength"]
        self.habits = HabitMemory(params["habit_half_life_lines"])
        self.habits.length_power = params["judge_power"]
        self.written = list(exemplar)              # everything the scribe can copy from his own writing
        self.previous_word = None                  # the previous word of the line, while a word is being edited
        previous = None
        for word in exemplar:          # the exemplar is a flat list: remembered as one chain with line habits
            self.habits.remember(word, previous)
            previous = word

    @staticmethod
    def similar_glyph_options():
        """For each glyph of the groups of similar glyphs (SIMILAR_GLYPHS), the glyphs that may replace it:
        all others of every group it belongs to, in the order of the list. Example: r -> n, m, l, s.
        """
        options = {}
        for group in Scribe.SIMILAR_GLYPHS:
            for glyph in group:
                for other in group:
                    if other != glyph and other not in options.setdefault(glyph, []):
                        options[glyph].append(other)
        return options

    def choose_familiar_word(self, pool, previous=None):
        """Choice of a word from a set by habit: the words that look more familiar catch the scribe's eye
        more often.

        How it works:
          1. Three candidates are taken at random from the set of words (pool).
          2. Each gets a score (familiarity): how much it resembles what the scribe has already written. If the
             previous word of the line is given, the junction with it is taken into account too.
          3. One of the three is chosen at random, the more familiar one with a higher probability. How strongly
             familiarity weighs is set by the parameter habit_strength: the larger it is, the more often the most
             familiar of the three wins.
          4. If habit_strength is zero, familiarity is not taken into account, and simply a random word is taken.

        Arguments:
          pool      list of words to choose from
          previous  the previous word of the line, or None

        Returns:
          one word of the pool (a tuple of glyphs), chosen at random with the softmax weights
        """
        if self.habit_strength <= 0:
            return self.rng.choice(pool)

        candidates = []
        for _ in range(3):
            candidates.append(self.rng.choice(pool))

        scores = []
        for i in range(len(candidates)):
            scores.append(self.habits.familiarity(candidates[i], previous))

        weights = Scribe.softmax_weights(scores, self.habit_strength)
        return self.rng.choices(candidates, weights)[0]

    def choose_edited_word(self, candidates, prior_weights):
        """The model tries every possibility and takes one with weight prior × exp(habit_strength × familiarity).
        Familiarity is judged after the previous word of the line (self.previous_word).

        Arguments:
          candidates     list of possible words
          prior_weights  list of weights of the candidates before habit is applied

        Returns:
          one of the candidates (a tuple of glyphs), chosen at random with the softmax weights
        """
        scores = []
        for i in range(len(candidates)):
            scores.append(self.habits.familiarity(candidates[i], self.previous_word))
        weights = Scribe.softmax_weights(scores, self.habit_strength, prior_weights)
        return self.rng.choices(candidates, weights)[0]

    @staticmethod
    def softmax_weights(scores, beta, prior_weights=None):
        """Softmax weights: prior × exp(beta × (score − best score)).

        Arguments:
          scores         list of scores (here: familiarity of the candidates)
          beta           how strongly a better score is preferred (the parameter habit_strength)
          prior_weights  list of weights of the candidates before the scores are applied; None: all 1
        """
        best = max(scores)
        weights = []
        for i in range(len(scores)):
            prior = 1.0 if prior_weights is None else prior_weights[i]
            weights.append(prior * math.exp(beta * (scores[i] - best)))
        return weights

    def modify_chosen_word(self, source, previous=None):
        """Change of the chosen model word towards the familiar: returns the word the scribe actually writes.

        How it works:
          1. The previous word of the line is noted, so that familiarity is judged with the junction to it.
          2. The familiarity of the original word is measured.
          3. Up to three tries. In each try one change is made (make_one_change), with probability p_second_change
             a second one on top of it. If the result is shorter than minlen or longer than maxlen glyphs, or is
             the same word, the try does not count. Otherwise the changed word is compared with the original:
               - as familiar or more familiar: the change is kept and the changed word is returned;
               - less familiar: the change is kept only with probability exp(habit_strength × loss); the larger the
                 loss and the larger habit_strength, the more rarely. Otherwise the next try follows.
          4. If no change is kept in three tries, the original word is returned unchanged.

        Arguments:
          source    the chosen model word
          previous  the previous word of the line, or None

        Returns:
          the word to write (a tuple of glyphs): changed, or the original word
        """
        self.previous_word = previous
        source_familiarity = self.habits.familiarity(source, previous)
        for _ in range(3):
            candidate = self.make_one_change(source)
            if self.rng.random() < self.params["p_second_change"]:
                candidate = self.make_one_change(candidate)
            if not (self.params["minlen"] <= len(candidate) <= self.params["maxlen"]) or candidate == source:
                continue
            gain = self.habits.familiarity(candidate, previous) - source_familiarity
            if gain >= 0 or self.rng.random() < math.exp(self.habit_strength * gain):
                return candidate
        return source

    def decorate_line(self, line, paragraph_start):
        """Decoration of a finished line: special glyphs at the edges of the line and at a paragraph start.
        In the manuscript the edges of lines are special (p or f often begins a paragraph, m often ends a line);
        this does not follow from the habits inside words, so it is a separate rule of the scribe.

        How it works (on a copy of the line):
          1. Start of the line, one of two:
             - if the line starts a paragraph, with probability p_par the first word gets p (85%) or f in front;
               if it already began with a gallows, the gallows is replaced by p or f;
             - otherwise, with probability p_first, one of y, d, s, t is put in front of the first word.
          2. End of the line: with probability p_last the last glyph of the last word is replaced by m (only if
             the line has more than one word and the last word more than one glyph).
        The decoration is made after the words have been added to the habits, so these glyphs do not enter
        the habits.

        Arguments:
          line             list of words of the line
          paragraph_start  True if the line starts a paragraph

        Returns:
          the line as it is written (a list of words)
        """
        shown = list(line)
        if paragraph_start and self.rng.random() < self.params["p_par"]:
            mark = "p" if self.rng.random() < 0.83 else "f"   # fitting half: p 34, f 7 (83%)
            first = shown[0]
            shown[0] = (mark,) + (first[1:] if first[0] in GALLOWS and len(first) > 1 else first)
        elif self.rng.random() < self.params["p_first"]:
            shown[0] = (self.rng.choices(Scribe.LINE_START_GLYPHS, Scribe.LINE_START_WEIGHTS)[0],) + shown[0]

        if len(shown) > 1 and len(shown[-1]) > 1 and self.rng.random() < self.params["p_last"]:
            shown[-1] = shown[-1][:-1] + ("m",)   # fitting half: m ends 13% of last words, 2.5% of others
        return shown

    def write(self, layout):
        """The scribe writes the text: the main method of the scribe.

        The layout gives the bifolia, their pages, their lines and the number of words in every line; the words of
        the layout are not used. The scribe goes through it as through his sheets: bifolio, page, line, word.
        For each word he chooses a model word and changes it; after each line the line is decorated and the habits
        fade a little; at each new bifolio the habits shift and a new set of words "at hand" is taken.

        Arguments:
          layout  bifolia whose layout is filled (pages, lines, words per line)

        Returns:
          the new text in the same form as the manuscript: the same bifolia, pages and line lengths, with the
          scribe's words
        """
        result = []
        for bifolio in layout:
            if self.params["bifolio_habit_shift"] > 0:
                self.habits.shift_at_new_bifolio(self.params["bifolio_habit_shift"], self.rng)
            # words "at hand" for this bifolio
            bifolio_words = [self.choose_familiar_word(self.written) for _ in range(Scribe.WORDS_AT_HAND)]
            pages = []
            for page in bifolio["pages"]:
                lines = []
                for paragraph_start, layout_line in page["lines"]:
                    line = []
                    for _ in range(len(layout_line)):
                        previous = line[-1] if line else None
                        # 1. a source word: from the exemplar, or from the scribe's own writing
                        if self.rng.random() < self.params["p_sample"]:
                            source = self.rng.choice(self.exemplar)
                        else:
                            if self.rng.random() < self.params["p_local"]:
                                pool = bifolio_words
                            else:
                                pool = self.written
                            source = self.choose_familiar_word(pool, previous)
                        # 2. usually edited toward familiar glyph pairs
                        if self.rng.random() < self.params["p_unchanged"]:
                            word = source
                        else:
                            word = self.modify_chosen_word(source, previous)
                        # 3. written and remembered
                        line.append(word)
                        self.habits.remember(word, previous)
                    lines.append((paragraph_start, self.decorate_line(line, paragraph_start)))
                    bifolio_words += line
                    self.written += line
                    self.habits.fade_by_one_line()
                pages.append(dict(name=page["name"], lines=lines))
            result.append(dict(key=bifolio["key"], pages=pages))
        return result

    def make_one_change(self, word):
        """One small change of a word: how the scribe departs from the word he copies.

        Chance decides which change it is: a similar glyph, the start or the end of the word, the e's, a gallows,
        or two neighbouring glyphs swapped. Familiarity decides which variant comes out: the one that looks more
        like what he has already seen and written is more likely. From such changes grow the families of similar
        words: chol, shol, chor, cheol.

        The types of change and the rules inside them are set by hand, from how similar words differ in the
        manuscript (k/t, ch/sh, -dy/-y, e/ee/eee). Only how often each type happens is fitted (weight_*).

        This looks like tuning to the manuscript. But the same procedure, with changes of the same kinds
        translated to other alphabets, does not fit Latin, Vietnamese or historical ciphers: the changes alone
        are not enough to make a text look like the Voynich manuscript.

        Arguments:
          word  tuple of glyphs to change

        Returns:
          the changed word (a tuple of glyphs)
        """
        weights = [self.params.get("weight_" + change_type, 0.0) for change_type in Scribe.CHANGE_TYPES]
        if sum(weights) <= 0:
            return word
        change_type = self.rng.choices(Scribe.CHANGE_TYPES, weights)[0]
        if not word:
            return word

        if change_type == "swap":
            # swap two different neighbouring glyphs; the model chooses which pair: chol (ch o l) -> ochl, chlo
            candidates = []
            for i in range(len(word) - 1):
                if word[i] != word[i + 1]:
                    swapped = list(word)
                    swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
                    candidates.append(tuple(swapped))
            return self.choose_edited_word(candidates, [1.0] * len(candidates)) if candidates else word

        if change_type == "gallows":
            # half of the time delete a gallows (if there is one); otherwise a gallows takes the place of one
            # glyph, the model chooses which: chol -> kol, chkl, chok (the length of the word stays)
            gallows_positions = [i for i, glyph in enumerate(word) if glyph in GALLOWS]
            if gallows_positions and len(word) > 1 and self.rng.random() < 0.5:
                deleted = list(word)
                del deleted[self.rng.choice(gallows_positions)]
                return tuple(deleted)
            gallows = self.rng.choices(Scribe.INSERTABLE_GALLOWS, self.insertable_gallows_weights)[0]
            candidates = [word[:i] + (gallows,) + word[i + 1:] for i in range(len(word)) if word[i] != gallows]
            return self.choose_edited_word(candidates, [1.0] * len(candidates)) if candidates else word

        if change_type == "e_glyphs_count":
            # half of the time drop one e (if there is one; the model chooses which); if there is no e, insert
            # one after ch, sh or a gallows (the model chooses where); otherwise change the form e/ee/eee
            e_positions = [i for i, glyph in enumerate(word) if glyph in Scribe.E_FORMS]
            if e_positions and len(word) > 1 and self.rng.random() < 0.5:
                return self.choose_edited_word([word[:i] + word[i + 1:] for i in e_positions],
                                               [1.0] * len(e_positions))
            if not e_positions:
                anchors = [i for i, glyph in enumerate(word[:-1]) if glyph in ("ch", "sh") or glyph in GALLOWS]
                if not anchors:
                    return word
                return self.choose_edited_word([word[:i + 1] + ("e",) + word[i + 1:] for i in anchors],
                                               [1.0] * len(anchors))
            return self.make_random_change_of_type(word, "e_glyphs_count") or word

        if change_type == "similar_glyph":
            # replace one glyph by a similar one (k/t, ch/sh, o/a, r/l ...); the model chooses which glyph and by
            # which: chol -> shol, chal, chor
            candidates, priors = [], []
            salience = self.params.get("salience", 1.0)
            for i, glyph in enumerate(word):
                if glyph not in self.similar_glyphs:
                    continue
                position_weight = 1 / salience if glyph in GALLOWS else 1.0
                options = self.similar_glyphs[glyph]
                for other in options:
                    candidates.append(word[:i] + (other,) + word[i + 1:])
                    priors.append(position_weight / len(options))
            return self.choose_edited_word(candidates, priors) if candidates else word

        if change_type == "word_start":
            # half of the time drop a front glyph o, y, d, s (if there is one); otherwise add one, the model
            # chooses which; q before ok/ot and similar cases are changed at random
            first = word[0]
            if first in Scribe.PREFIX_GLYPHS and len(word) > 1 and self.rng.random() < 0.5:
                return word[1:]
            plain_addition = (first != "q" and not (first == "o" and len(word) > 1 and word[1] in ("k", "t"))
                              and not (first in Scribe.PREFIX_GLYPHS and len(word) > 2))
            if plain_addition:
                return self.choose_edited_word([(glyph,) + word for glyph in Scribe.PREFIX_GLYPHS],
                                               self.prefix_weights)
            return self.make_random_change_of_type(word, "word_start") or word

        # the end of the word: changed at random (-dy <-> -y, another final glyph, or a final y added)
        return self.make_random_change_of_type(word, "word_end") or word

    def make_random_change_of_type(self, word, change_type):
        """A random change of the given type ("word_start", "word_end", "e_glyphs_count"), used by make_one_change
        where the model has no choice. The first random number is used up, as the published runs did (it once
        drew the type of change).

        Arguments:
          word         tuple of glyphs to edit
          change_type  "word_start", "word_end" or "e_glyphs_count" (here: the form of an e group)
        """
        self.rng.random()
        original = word
        word = list(word)
        if change_type == "word_start":
            # drop q; or put q before ok/ot; or drop a front glyph o, y, d, s; or add one (o most often)
            if word[0] == "q":
                word = word[1:]
            elif word[0] == "o" and len(word) > 1 and word[1] in ("k", "t") and self.rng.random() < 0.5:
                word = ["q"] + word
            elif word[0] in Scribe.PREFIX_GLYPHS and len(word) > 2:
                word = word[1:]
            else:
                word = [self.rng.choices(Scribe.PREFIX_GLYPHS, self.prefix_weights)[0]] + word
        elif change_type == "word_end":
            # -dy -> -y; or -y -> -dy; or another final glyph (y, l, r, iin, in, s, m, n); or add a final y
            if len(word) > 2 and word[-1] == "y" and word[-2] == "d":
                del word[-2]
            elif word[-1] == "y" and self.rng.random() < 0.5:
                word.insert(-1, "d")
            elif word[-1] in Scribe.FINAL_GLYPHS:
                options = [glyph for glyph in Scribe.FINAL_GLYPHS if glyph != word[-1]]
                word[-1] = self.rng.choices(options, [self.final_weights[glyph] for glyph in options])[0]
            else:
                word.append("y")
        elif change_type == "e_glyphs_count":
            # an e group changes its form (e, ee, eee); if there is no e, an e is inserted after ch, sh or a gallows
            e_positions = [i for i, glyph in enumerate(word) if glyph in Scribe.E_FORMS]
            if e_positions:
                i = self.rng.choice(e_positions)
                word[i] = self.rng.choice([form for form in Scribe.E_FORMS if form != word[i]])
            else:
                anchors = [i for i, glyph in enumerate(word[:-1]) if glyph in ("ch", "sh") or glyph in GALLOWS]
                if anchors:
                    word.insert(self.rng.choice(anchors) + 1, "e")
        return tuple(word) or original      # a word is never made empty (dropping q from the word "q")

    @staticmethod
    def load_params(path):
        """Parameters from a JSON file: either plain {name: value} or annotated {name: {"value": ..., "about": ...}}.

        Arguments:
          path  path to the JSON file of parameters
        """
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        params = {}
        for name, entry in raw.items():
            if name.startswith("_"):
                continue
            params[name] = entry["value"] if isinstance(entry, dict) else entry
        return params

    @staticmethod
    def run_once(arguments):
        """One generation run. -> (19 statistics, spread between bifolia, overlap with the exemplar).

        Arguments:
          arguments  tuple (layout bifolia, exemplar words, parameters, random seed)
        """
        layout, exemplar, params, seed = arguments
        text = Scribe(exemplar, params, random.Random(seed)).write(layout)
        return Metrics.whole_text_metrics(text, random.Random(seed + 1), shuffles=6), Metrics.calculate_spreads_between_bifolia(text), Metrics.exemplar_overlap(text, exemplar)

    @staticmethod
    def run_many_times(layout, exemplar, params, count, base_seed, workers=8, show_progress=False):
        """`count` passes of the scribe in parallel, with the seeds base_seed, base_seed + 1, ...
        -> list of passes, each a tuple (19 metrics, spreads between bifolia, overlap), in seed order.

        Arguments:
          layout         bifolia whose layout the scribe fills
          exemplar       list of the words of the exemplar
          params         dictionary of the 17 parameters
          count          number of passes
          base_seed      seed of the first pass; the others follow
          workers        number of parallel processes
          show_progress  True: print how many passes are done
        """
        tasks = []
        for run in range(count):
            tasks.append((layout, exemplar, params, base_seed + run))

        results = []
        with ProcessPoolExecutor(workers) as pool:
            for result in pool.map(Scribe.run_once, tasks):      # results arrive in the order of the tasks
                results.append(result)
                if show_progress:
                    print(f"\r  {len(results)} of {count} passes done", end="", flush=True)
        if show_progress:
            print()
        return results

    @staticmethod
    def write_simulated_manuscript(arguments):
        """For the p-value: one more text of the scribe, treated exactly like the manuscript
        (its 19 metrics and their jackknife errors). -> (metrics, errors).

        Arguments:
          arguments  tuple (layout bifolia, exemplar words, parameters, random seed)
        """
        layout, exemplar, params, seed = arguments
        text = Scribe(exemplar, params, random.Random(seed)).write(layout)
        return Metrics.jackknife(text, random.Random(seed + 1))


# =====================================================================
# 3. Class Metrics: the metrics of a text
# =====================================================================

class Metrics:
    """The metrics of a text: the 19 whole-text metrics, the per-bifolio spreads, the overlap with the exemplar,
    and their jackknife errors. All methods are static: Metrics.whole_text_metrics(text, rng)."""

    # The four metrics computed for every bifolio separately
    PER_BIFOLIO_METRICS = ["h2 per bifolio", "word length per bifolio", "word diversity per bifolio", "top word share per page"]

    @staticmethod
    def whole_text_metrics(bifolia, rng, shuffles=6):
        """The 19 statistics. Order effects are measured against `shuffles` random shuffles (words within lines,
        or lines within pages), so that they reflect order rather than vocabulary.

        Arguments:
          bifolia   the text: list of bifolia
          rng       random number generator for the shuffles
          shuffles  number of random shuffles for each order effect
        """
        pages = [[words for _, words in page["lines"]] for bifolio in bifolia for page in bifolio["pages"]]
        lines = [line for page in pages for line in page]
        words = [word for line in lines for word in line]
        result = {}

        # --- words
        result["h2"] = Metrics.conditional_entropy(words)
        lengths = [len(word) for word in words]
        mean_length = sum(lengths) / len(words)
        result["word length"] = mean_length
        result["length spread"] = math.sqrt(sum((x - mean_length) ** 2 for x in lengths) / len(lengths))
        result["glyph order"] = Metrics.glyph_order(words)
        result["hapax share"] = sum(count == 1 for count in Counter(words).values()) / len(words)

        # --- neighbours within a line, vs. words shuffled within each line
        real = Metrics.adjacent_word_stats(lines)
        shuffled = [0.0] * 5
        for _ in range(shuffles):
            for i, value in enumerate(Metrics.adjacent_word_stats([rng.sample(line, len(line)) for line in lines])):
                shuffled[i] += value / shuffles

        result["repeated pairs ×"] = Metrics.ratio_or_nan(real[0], shuffled[0])
        result["immediate repeat ×"] = Metrics.ratio_or_nan(real[1], shuffled[1])
        result["near repeat ×"] = Metrics.ratio_or_nan(real[2], shuffled[2])

        # Junction: mutual information between the last glyph of a word and the first glyph of the next, minus the
        # same quantity after shuffling words within each line (a permutation control). The shuffle keeps every line's
        # words, so differences between pages, bifolia and scribes in which glyphs start and end words stay in the
        # baseline and cancel; so does the small-sample bias of mutual information. Only the effect of which word
        # stands next to which remains. (A shuffle over the whole text would let such mixing pass as coupling.)
        result["junction, bits"] = real[3] - shuffled[3]
        result["shared glyphs left ×"] = real[4] / shuffled[4]

        # --- the line above, vs. lines shuffled within each page
        across_break, same_above, shared_above = Metrics.vertical_stats(pages)
        baseline_same = baseline_shared = baseline_information = 0.0
        for _ in range(shuffles):
            _, same_shuffled, shared_shuffled = Metrics.vertical_stats([rng.sample(page, len(page)) for page in pages])
            baseline_same += same_shuffled / shuffles
            baseline_shared += shared_shuffled / shuffles
            starts = [start for _, start in across_break]
            rng.shuffle(starts)
            baseline_information += Metrics.mutual_information([(end, start) for (end, _), start in zip(across_break, starts)]) / shuffles

        result["junction across line, bits"] = Metrics.mutual_information(across_break) - baseline_information
        result["same word above ×"] = Metrics.ratio_or_nan(same_above, baseline_same)
        result["shared glyphs above ×"] = Metrics.ratio_or_nan(shared_above, baseline_shared)

        # --- line edges and bifolio islands
        shuffled_edges = sum(Metrics.line_edge_information([rng.sample(line, len(line)) for line in lines]) for _ in range(shuffles)) / shuffles
        result["line edges, bits"] = Metrics.line_edge_information(lines) - shuffled_edges
        result["bifolio island"] = Metrics.bifolio_island(bifolia)

        # --- paragraph starts
        starts = [(paragraph_start, words[0][0] in ("p", "f"))
                  for bifolio in bifolia for page in bifolio["pages"] for paragraph_start, words in page["lines"]]

        at_paragraph = [is_pf for paragraph_start, is_pf in starts if paragraph_start]
        elsewhere = [is_pf for paragraph_start, is_pf in starts if not paragraph_start]
        result["p,f at paragraph start"] = ((sum(at_paragraph) / len(at_paragraph) if at_paragraph else 0)
                                            - (sum(elsewhere) / len(elsewhere) if elsewhere else 0))

        # --- similar words directly above vs. displaced; gallows among one-glyph changes
        hits, totals = Counter(), Counter()
        one_glyph_changes = gallows_changes = 0

        def count_change(a, b):
            """Count a pair of words that differ by one glyph, and whether a gallows is involved.

            Arguments:
              a  word (tuple of glyphs)
              b  word (tuple of glyphs)
            """
            nonlocal one_glyph_changes, gallows_changes
            changed = Metrics.one_change(a, b)
            if changed:
                one_glyph_changes += 1
                gallows_changes += any(glyph in GALLOWS for glyph in changed)

        for page in pages:
            for line in page:
                for a, b in zip(line, line[1:]):
                    count_change(a, b)
            for i in range(1, len(page)):
                for position, word in enumerate(page[i]):
                    for above_position, above_word in enumerate(page[i - 1]):
                        distance = abs(above_position - position)
                        if distance <= 1:
                            count_change(above_word, word)
                        bucket = 0 if distance == 0 else 3 if distance >= 3 else None
                        if bucket is not None:
                            totals[bucket] += 1
                            hits[bucket] += word == above_word or Metrics.near(word, above_word)

        result["similar word above / displaced"] = ((hits[0] / totals[0]) / (hits[3] / totals[3])
                                                    if totals[0] and hits[3] else float("nan"))

        result["gallows edit share"] = Metrics.ratio_or_nan(gallows_changes, one_glyph_changes)
        result["island stability"] = Metrics.island_stability(bifolia)
        return result

    @staticmethod
    def calculate_spreads_between_bifolia(bifolia):
        """How much the bifolia of one text differ from each other. -> {key: (mean, spread between bifolia)}.

        Arguments:
          bifolia  the text: list of bifolia
        """
        values = {key: [] for key in Metrics.PER_BIFOLIO_METRICS}
        for bifolio in bifolia:
            words = Transcription.words_of([bifolio])
            if len(words) < 60:
                continue
            values["h2 per bifolio"].append(Metrics.conditional_entropy(words))
            values["word length per bifolio"].append(sum(len(word) for word in words) / len(words))
            values["word diversity per bifolio"].append(len(set(words[:200])) / len(words[:200]))
            top_share = 0.0
            for page in bifolio["pages"]:
                page_words = [word for _, line in page["lines"] for word in line]
                if len(page_words) >= 30:
                    top_share = max(top_share, Counter(page_words).most_common(1)[0][1] / len(page_words))
            values["top word share per page"].append(top_share)

        result = {}
        for key, numbers in values.items():
            mean = sum(numbers) / len(numbers)
            result[key] = (mean, math.sqrt(sum((x - mean) ** 2 for x in numbers) / (len(numbers) - 1)))
        return result

    @staticmethod
    def exemplar_overlap(bifolia, exemplar):
        """Share of the text's words that occur in the exemplar's vocabulary.

        Arguments:
          bifolia   the text: list of bifolia
          exemplar  list of the words of the exemplar
        """
        vocabulary = set(exemplar)
        words = Transcription.words_of(bifolia)
        return sum(word in vocabulary for word in words) / len(words)

    @staticmethod
    def jackknife(bifolia, rng):
        """Statistics of the bifolia and their delete-one-bifolio jackknife standard errors.

        Arguments:
          bifolia  the text: list of bifolia
          rng      random number generator for the shuffles
        """
        count = len(bifolia)
        full = Metrics.whole_text_metrics(bifolia, rng, shuffles=12)
        leave_one_out = [Metrics.whole_text_metrics(bifolia[:i] + bifolia[i + 1:], rng, shuffles=6) for i in range(count)]
        errors = {}
        for key in full:
            mean = sum(result[key] for result in leave_one_out) / count
            errors[key] = math.sqrt((count - 1) / count * sum((result[key] - mean) ** 2 for result in leave_one_out))
        return full, errors

    @staticmethod
    def conditional_entropy(words):
        """h2: entropy of a glyph given the previous one (word boundaries included), in bits.

        Arguments:
          words  list of words
        """
        pair_counts, preceding_counts = Counter(), Counter()
        for word in words:
            for previous, glyph in HabitMemory.glyph_pairs(word):
                pair_counts[previous, glyph] += 1
                preceding_counts[previous] += 1
        return Metrics.entropy(pair_counts) - Metrics.entropy(preceding_counts)

    @staticmethod
    def glyph_order(words):
        """Asymmetry of the order of adjacent glyphs, for glyphs covering 95% of the text (0 free, 1 fixed).

        Arguments:
          words  list of words
        """
        counts = Counter(glyph for word in words for glyph in word)
        total, covered, frequent = sum(counts.values()), 0, set()
        for glyph, count in counts.most_common():
            frequent.add(glyph)
            covered += count
            if covered >= 0.95 * total:
                break

        adjacent = Counter()
        for word in words:
            for i in range(len(word) - 1):
                a, b = word[i], word[i + 1]
                if a in frequent and b in frequent and a != b:
                    adjacent[a, b] += 1

        numerator = denominator = 0
        for (a, b), count in adjacent.items():
            if a < b or (b, a) not in adjacent:
                reverse = adjacent.get((b, a), 0)
                numerator += abs(count - reverse)
                denominator += count + reverse
        return numerator / denominator if denominator else 0

    @staticmethod
    def adjacent_word_stats(lines):
        """-> (recurring word pairs, immediate repeats, near repeats, junction information, shared glyph types).

        Arguments:
          lines  list of lines, each a list of words
        """
        word_pairs = Counter()
        identical = near_repeats = shared = pair_count = 0
        junction_pairs = []
        for line in lines:
            for a, b in zip(line, line[1:]):
                word_pairs[a, b] += 1
                pair_count += 1
                if a == b:
                    identical += 1
                elif Metrics.near(a, b):
                    near_repeats += 1
                junction_pairs.append((a[-1], b[0]))
                shared += len(set(a) & set(b))

        recurring = sum(count for count in word_pairs.values() if count > 1)
        return (recurring / pair_count, identical / pair_count, near_repeats / pair_count,
                Metrics.mutual_information(junction_pairs), shared / pair_count)

    @staticmethod
    def vertical_stats(pages):
        """-> (pairs across line breaks, share of words found in the line above, glyphs shared with the words above).

        Arguments:
          pages  list of pages, each a list of lines
        """
        across_break = []
        same_above = word_count = shared_above = 0
        for page in pages:
            for i in range(1, len(page)):
                above, current = page[i - 1], page[i]
                across_break.append((above[-1][-1], current[0][0]))
                above_words = set(above)
                for position, word in enumerate(current):
                    word_count += 1
                    same_above += word in above_words
                    nearby = set()
                    for k in (position - 1, position, position + 1):
                        if 0 <= k < len(above):
                            nearby |= set(above[k])
                    shared_above += len(nearby & set(word))
        return across_break, same_above / word_count, shared_above / word_count

    @staticmethod
    def line_edge_information(lines):
        """Information between a word's position (first / middle / last) and its first glyph; lines of 5+ words.

        Arguments:
          lines  list of lines, each a list of words
        """
        pairs = []
        for line in lines:
            if len(line) >= 5:
                for index, word in enumerate(line):
                    position = "f" if index == 0 else "l" if index == len(line) - 1 else "m"
                    pairs.append((position, word[0]))
        return Metrics.mutual_information(pairs)

    @staticmethod
    def bifolio_island(bifolia):
        """Mean similarity of pages of the same bifolio minus that of pages of different bifolia.

        Arguments:
          bifolia  list of bifolia
        """
        vectors = []
        for index, bifolio in enumerate(bifolia):
            for page in bifolio["pages"]:
                if sum(len(words) for _, words in page["lines"]) >= 40:
                    vectors.append((index, Metrics.glyph_pair_vector([word for _, words in page["lines"] for word in words])))

        same, different = [], []
        for x in range(len(vectors)):
            for y in range(x + 1, len(vectors)):
                (same if vectors[x][0] == vectors[y][0] else different).append(Metrics.cosine(vectors[x][1], vectors[y][1]))
        return sum(same) / len(same) - sum(different) / len(different) if same and different else float("nan")

    @staticmethod
    def island_stability(bifolia):
        """Correlation of the (double-centred) bifolio similarity structure computed from odd and from even lines.

        Arguments:
          bifolia  list of bifolia
        """
        halves = []
        for parity in (0, 1):
            vectors = []
            for bifolio in bifolia:
                page_vectors = []
                for page in bifolio["pages"]:
                    words = [word for i, (_, line) in enumerate(page["lines"]) if i % 2 == parity for word in line]
                    if len(words) >= 12:
                        page_vectors.append(Metrics.glyph_pair_vector(words))
                vectors.append(page_vectors)
            count = len(vectors)
            similarity = [[0.0] * count for _ in range(count)]
            for i in range(count):
                for j in range(i + 1, count):
                    values = [Metrics.cosine(x, y) for x in vectors[i] for y in vectors[j]]
                    similarity[i][j] = similarity[j][i] = sum(values) / len(values) if values else 0.0
            row_means = [sum(similarity[i][j] for j in range(count) if j != i) / (count - 1) for i in range(count)]
            grand_mean = sum(row_means) / count
            halves.append([similarity[i][j] - row_means[i] - row_means[j] + grand_mean for i in range(count) for j in range(i + 1, count)])

        xs, ys = halves
        mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
        variance_x, variance_y = sum((a - mean_x) ** 2 for a in xs), sum((b - mean_y) ** 2 for b in ys)
        if not (variance_x and variance_y):
            return 0.0
        return sum((a - mean_x) * (b - mean_y) for a, b in zip(xs, ys)) / math.sqrt(variance_x * variance_y)

    @staticmethod
    def entropy(counter):
        """Shannon entropy, in bits, of the counts in a Counter.

        Arguments:
          counter  Counter: item -> count
        """
        total = sum(counter.values())
        if not total:
            return 0.0
        return -sum(count / total * math.log2(count / total) for count in counter.values())

    @staticmethod
    def mutual_information(pairs):
        """Mutual information, in bits, between the first and the second element of pairs.

        Arguments:
          pairs  list of pairs (a, b)
        """
        return Metrics.entropy(Counter(a for a, _ in pairs)) + Metrics.entropy(Counter(b for _, b in pairs)) - Metrics.entropy(Counter(pairs))

    @staticmethod
    def near(a, b):
        """The words differ by at most one glyph (substitution, insertion or deletion).

        Arguments:
          a  word (tuple of glyphs)
          b  word (tuple of glyphs)
        """
        if abs(len(a) - len(b)) > 1:
            return False
        if len(a) == len(b):
            return sum(x != y for x, y in zip(a, b)) <= 1
        if len(a) > len(b):
            a, b = b, a
        i = 0
        while i < len(a) and a[i] == b[i]:
            i += 1
        return a[i:] == b[i + 1:]

    @staticmethod
    def one_change(a, b):
        """If the words differ by exactly one glyph -> the glyphs involved; otherwise None.

        Arguments:
          a  word (tuple of glyphs)
          b  word (tuple of glyphs)
        """
        if a == b or abs(len(a) - len(b)) > 1:
            return None
        if len(a) == len(b):
            differences = [(x, y) for x, y in zip(a, b) if x != y]
            return [differences[0][0], differences[0][1]] if len(differences) == 1 else None
        if len(a) > len(b):
            a, b = b, a
        i = 0
        while i < len(a) and a[i] == b[i]:
            i += 1
        return [b[i]] if a[i:] == b[i + 1:] else None

    @staticmethod
    def glyph_pair_vector(words):
        """Counts of the glyph pairs of the words (a fingerprint of a page).

        Arguments:
          words  list of words
        """
        counts = Counter()
        for word in words:
            counts.update(HabitMemory.glyph_pairs(word))
        return counts

    @staticmethod
    def cosine(a, b):
        """Cosine similarity of two count dictionaries (1 = the same proportions).

        Arguments:
          a  Counter of glyph pairs
          b  Counter of glyph pairs
        """
        if len(a) > len(b):
            a, b = b, a
        dot = sum(value * b.get(key, 0) for key, value in a.items())
        return dot / math.sqrt(sum(value * value for value in a.values()) * sum(value * value for value in b.values()))

    @staticmethod
    def ratio_or_nan(numerator, denominator):
        """numerator / denominator, or 'not a number' if the denominator is 0.

        Arguments:
          numerator    number
          denominator  number
        """
        return numerator / denominator if denominator else float("nan")

    @staticmethod
    def mean_and_standard_deviation(values):
        """Mean and sample standard deviation (divided by n - 1) of a list of numbers.

        Arguments:
          values  list of numbers
        """
        mean = sum(values) / len(values)
        squared_deviations = 0
        for i in range(len(values)):
            deviation = values[i] - mean
            squared_deviations = squared_deviations + deviation ** 2
        return mean, math.sqrt(squared_deviations / (len(values) - 1))

    @staticmethod
    def jackknife_error(leave_one_out_values):
        """Delete-one jackknife standard error, from the values computed each time without one bifolio.

        Arguments:
          leave_one_out_values  the value computed each time without one bifolio
        """
        count = len(leave_one_out_values)
        mean = sum(leave_one_out_values) / count
        squared_deviations = 0
        for i in range(count):
            deviation = leave_one_out_values[i] - mean
            squared_deviations = squared_deviations + deviation ** 2
        return math.sqrt((count - 1) / count * squared_deviations)

    @staticmethod
    def stability_penalty(generated, manuscript, tolerance=1.5, width=0.2):
        """Penalty if the spread between bifolia differs from the manuscript's by more than a factor `tolerance`,
        or if one word takes over the pages (degeneration).

        Arguments:
          generated   spreads between bifolia of the generated text
          manuscript  spreads between bifolia of the manuscript
          tolerance   factor by which the spreads may differ without penalty
          width       how fast the penalty grows beyond the tolerance
        """
        penalty = 0.0
        for key in Metrics.PER_BIFOLIO_METRICS:
            excess = abs(math.log(generated[key][1] / manuscript[key][1])) - math.log(tolerance)
            if excess > 0:
                penalty += (excess / width) ** 2

        excess = generated["top word share per page"][0] / manuscript["top word share per page"][0] - tolerance
        if excess > 0:
            penalty += (excess / width) ** 2
        return penalty


# =====================================================================
# 4. Classes Comparison, Report: comparison with the manuscript and output
# =====================================================================

class Comparison:
    """Comparison of the scribe with the manuscript: deviations, verdicts and the total T for the p-value."""

    @staticmethod
    def compute_table_rows(manuscript, errors, runs, skip=()):
        """Rows (|z|, statistic, manuscript, error, procedure mean, procedure spread, z), most deviating first.
        z = (procedure mean − manuscript) / √(manuscript error² + procedure spread²).

        Arguments:
          manuscript  dictionary: metric -> value of the manuscript
          errors      dictionary: metric -> its jackknife error
          runs        list of the scribe's passes, each a tuple (19 metrics, spreads between bifolia, overlap)
          skip        names of metrics to leave out
        """
        rows = []
        for key in manuscript:
            if key in skip:
                continue
            values = [run_metrics[key] for run_metrics, _, _ in runs if not math.isnan(run_metrics[key])]
            mean = sum(values) / len(values)
            spread = math.sqrt(sum((x - mean) ** 2 for x in values) / (len(values) - 1))
            z = (mean - manuscript[key]) / math.sqrt(errors[key] ** 2 + spread ** 2)
            rows.append((abs(z), key, manuscript[key], errors[key], mean, spread, z))
        rows.sort(reverse=True)
        return rows

    @staticmethod
    def give_verdict(z):
        """"match" if |z| < 2, "questionable" if |z| < 3, otherwise "mismatch".

        Arguments:
          z  deviation in units of the combined error
        """
        return "match" if abs(z) < 2 else "questionable" if abs(z) < 3 else "mismatch"

    @staticmethod
    def compute_total_squared_deviation(metrics, errors, scribe_means, scribe_spreads):
        """T: the sum over the 19 metrics of ((value - scribe mean) / combined error) ** 2, as in the main table.

        Arguments:
          metrics         dictionary: metric -> value of the text
          errors          dictionary: metric -> its jackknife error
          scribe_means    dictionary: metric -> mean over the scribe's passes
          scribe_spreads  dictionary: metric -> spread over the scribe's passes
        """
        total = 0.0
        for metric in scribe_means:
            if math.isnan(metrics[metric]) or math.isnan(scribe_means[metric]):
                continue
            combined_error = math.sqrt(errors[metric] ** 2 + scribe_spreads[metric] ** 2)
            total = total + ((metrics[metric] - scribe_means[metric]) / combined_error) ** 2
        return total


class Report:
    """Printing of the results."""

    @staticmethod
    def print_markdown_table(header, rows):
        """Print a Markdown table with columns padded to equal width, so that it is also readable in a terminal.
        header: list of column titles; rows: list of rows, each a list of cell texts.

        Arguments:
          header  list of column titles
          rows    list of rows, each a list of cell texts
        """
        widths = []
        for column in range(len(header)):
            width = len(header[column])
            for row in rows:
                width = max(width, len(row[column]))
            widths.append(width)

        def line(cells):
            """One table line: the cells padded to the column widths, between | signs.

            Arguments:
              cells  list of cell texts
            """
            padded = []
            for column in range(len(cells)):
                padded.append(cells[column].ljust(widths[column]))
            return "| " + " | ".join(padded) + " |"

        print(line(header))
        print(line(["-" * width for width in widths]))
        for row in rows:
            print(line(row))

    @staticmethod
    def print_main_table(rows, text_name="manuscript"):
        """Print the main table and the summary line (match, mismatch, sum of squared sigmas).

        Arguments:
          rows       list of table rows: (|z|, metric, manuscript value, error, procedure mean, spread, z)
          text_name  title of the column of the compared text
        """
        table_rows = []
        for _, key, value, error, mean, spread, z in rows:
            table_rows.append([key, f"{value:.3f} ± {error:.3f}", f"{mean:.3f} ± {spread:.3f}", f"{z:+.1f}σ", Comparison.give_verdict(z)])
        print()
        Report.print_markdown_table(["statistic", text_name, "procedure", "deviation", "verdict"], table_rows)
        print(f"\nmatch {sum(row[0] < 2 for row in rows)} of {len(rows)}, mismatch (>3σ) {sum(row[0] >= 3 for row in rows)}, "
              f"sum of squared sigmas {sum(row[6] ** 2 for row in rows):.1f}")


if __name__ == "__main__":
    main()
