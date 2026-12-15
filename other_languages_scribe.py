#!/usr/bin/env python3
"""The scribe of voynich_scribe.py for texts in other alphabets: real languages (Latin, Vietnamese, Hawaiian, German,
Turkish, Hebrew) and ciphers.
These are the control texts of the paper: the same procedure, laid out on the manuscript's pages and lines,
should not fit them as it fits the manuscript.

The classes of voynich_scribe.py (Transcription, Scribe, Metrics, Comparison, Report) are used as they are; this file
adds only what another alphabet needs: reading a plain text, the changes of words in its alphabet (Language) and a
scribe that uses them (OtherAlphabetScribe). fit.py takes these from here to fit the procedure to such a text.

Alphabet file (JSON) for another language, e.g. data/latin.alphabet.json:
    "similar_pairs":         pairs of letters that may replace each other, found from the text by find_pairs.py:
                             the 20 most frequent single-letter differences between similar words (Latin i/o, a/i, m/s ...)
    "vowels":                letters that may be deleted by the "number of e" change
    "insertable_vowels":     letters it may insert
    "insertable_consonants": letters the "gallows" change may insert near the word start
    "repeated_letters":      true: the "number of e" change doubles a letter, undoubles it or confuses minims (Latin)
    "doubling_letters":      letters it may double: those found doubled in the text (Latin l, i, s, r, f ...)
The letters a word may start or end with are taken from the text itself, by frequency.

Ciphers (Cipher.load) are written in EVA glyphs, so the scribe of the manuscript changes them with its own rules:
    homophonic   Pliny (data/latin.txt) with a key like those of about 1400 (Barbavara, Mantua 1395-1403;
                 Sercambi, Lucca): each vowel has three symbols, used in turn, every other letter one symbol (35 symbols)
    nomenclator  the same key, plus a code of one symbol for each of 12 common words and 3 null symbols
    copiale      the Copiale cipher (data/copiale.txt; transcription of Knight, Megyesi and Schaefer 2011)
    naibbe       the Naibbe cipher of Pliny (data/naibbe.txt; Greshko 2026, MIT license)
The symbols of a cipher become EVA glyphs by frequency: the most frequent symbol becomes the most frequent glyph of
the manuscript, the next one the next glyph, and so on.

Run (the controls of the paper, with the parameters fitted to each text, data/<text>.params.json):
    python3 other_languages_scribe.py                  all ten texts, a few minutes
    python3 other_languages_scribe.py latin naibbe     some of them
Each text is laid out on the pages and lines of the manuscript's bifolia; the procedure is tested on the test layout
as the manuscript is (100 passes, the same table). A text the procedure cannot imitate gets mismatches.
"""
import argparse
import json
import random
import re
import sys
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voynich_scribe as scribe  # noqa: E402


def main():
    """Run the controls from the command line: read the manuscript, take the layout of its 24 herbal bifolia, test
    the procedure on each chosen control text and print a summary table.
    """
    parser = argparse.ArgumentParser(description="The procedure of voynich_scribe.py tested on control texts.")
    parser.add_argument("texts", nargs="*", help="the transliteration (optional, default data/ZL3b-n.txt), then which "
                                                 "control texts (default: all): " + ", ".join(Control.CONTROLS))
    arguments = parser.parse_args()
    # a first argument ending in .txt is the transliteration (as in older commands); the rest are names of texts
    transcription = scribe.TRANSCRIPTION
    if arguments.texts and arguments.texts[0].endswith(".txt"):
        transcription = arguments.texts.pop(0)
    unknown = [name for name in arguments.texts if name not in Control.CONTROLS]
    if unknown:
        parser.error(f"unknown text(s): {', '.join(unknown)}; choose from {', '.join(Control.CONTROLS)}")
    names = arguments.texts or list(Control.CONTROLS)

    lines = scribe.Transcription.format(scribe.Transcription.load(transcription))
    # Only the layout of the manuscript is taken, not its words: the same 24 bifolia of the herbal (language A,
    # scribe 1) give the pages, the lines, the number of words in each line and the paragraph starts. Every text is
    # laid out on them word by word (Transcription.lay_out), so that any difference from the manuscript comes from
    # the text and not from the layout. For a cipher, the glyph frequencies of these bifolia also give Cipher.to_eva.
    herbal_bifolia = scribe.Transcription.select_bifolia(lines, language="A", scribe="1", section="H")

    summary = []
    for name in names:
        matches, compared, mismatches, squared = Control.run(name, herbal_bifolia)
        summary.append([name, f"{matches} of {compared}", str(mismatches), f"{squared:.1f}"])

    print("\nSummary (the manuscript: 19 of 19, mismatches 0, sum 13.1)\n")
    scribe.Report.print_markdown_table(["text", "match", "mismatch (>3σ)", "sum of squared sigmas"], summary)


class OtherAlphabetScribe(scribe.Scribe):
    """The scribe of voynich_scribe.py, for a text in another alphabet (the language controls of the paper).

    Why an adaptation is needed. No language is a full copy of another: each has its own features of writing. The
    manuscript has features an ordinary alphabet does not have: gallows (k, t, p, f), groups of e of different length,
    the prefixes o, y, d, s, pairs of similar glyphs. The rules of change in voynich_scribe.py name these glyphs, so the
    same procedure cannot simply be run on a Latin or Vietnamese text: the scribe would put manuscript glyphs into
    Latin words. We adapt it, choosing for each feature the closest analogue we could find, by the role the glyph
    plays in a word, not by its shape. Everything else is unchanged: copying from the exemplar, the habits of the
    hand, the type of change drawn by its weight, the variant chosen by familiarity wherever the manuscript's scribe
    does so, the layout by bifolia.

    How each feature is adapted (the letters come from Language and the alphabet file, e.g. data/latin.alphabet.json):
      1. similar glyphs -> similar letters: the manuscript's pairs (k/t, ch/sh, o/a ...) are those by which its
         similar words differ. For another text the pairs are found the same way, from the text itself, by
         find_pairs.py: the 20 most frequent one-letter differences between its repeated words (Latin i/o, a/i,
         m/s: suos/suis, usus/usum). Run on the manuscript, the same search finds k/t, r/l, o/a, ch/sh, s/d among
         its first 13 pairs. A letter is replaced by one of its pairs; which letter and by which, the model chooses.
      2. the prefixes o, y, d, s -> typical first letters: half of the time the first letter is dropped; otherwise
         one of the 4 most frequent first letters of the text is added (the manuscript also has 4 prefixes);
         the model chooses which, weighted by frequency.
      3. the word end -> typical last letters: the last letter is dropped or replaced by a frequent last letter;
         chosen at random, as for the manuscript.
      4. the count of e -> repeated letters (Latin, German) or vowels (the others): e, ee, eee replace each other
         (Timm's rule e-ee-eee: the same glyph repeated). Latin and German have many doubled letters and were written
         in manuscripts with minims, so the analogue is a known copying error: a doubled letter written once or a letter
         written twice (colo/collo, tusis/tussis), and the minims i, u, n, m confused (in/m, n/u); "repeated_letters"
         in their alphabet files. Vietnamese, Hawaiian and Turkish have almost no doubled letters: half of the time a
         vowel is dropped, otherwise one is inserted; in Hebrew the vowel letters are dropped or inserted.
      5. gallows -> consonants near the word start: gallows are the support glyphs near the word start; here half
         of the time a consonant among the first three letters is dropped (at random); otherwise a consonant takes
         the place of one letter, and the model chooses which place.
      6. swapping two neighbouring letters does not depend on the alphabet and is made as for the manuscript.

    Not compared: the share of gallows edits and p/f at paragraph start mean nothing in another language, so 17 of
    the 19 statistics are compared. The line marks belong to the manuscript's layout: for languages their parameters
    are 0 and not fitted. Taken from the text itself: the frequencies of letters, of first and of last letters, and
    the longest word allowed after a change (the length that only 0.1% of the words exceed).

    Arguments (of OtherAlphabetScribe(...)):
      exemplar  list of the words of the exemplar
      params    dictionary of the parameters
      rng       random number generator
      edit      the Language of this text (its letters and their frequencies; it changes the end of a word)
    """
    PREFIX_COUNT = 4    # the typical first letters a word may get (the manuscript's scribe has 4: o, y, d, s)

    def __init__(self, exemplar, params, rng, edit):
        """The scribe of voynich_scribe.py, plus the Language of the text whose letters the edits use.

        Arguments:
          exemplar  list of the words of the exemplar
          params    dictionary of the parameters
          rng       random number generator
          edit      the Language of this text
        """
        super().__init__(exemplar, params, rng)
        self.edit = edit

    def make_one_change(self, word):
        """One small change of a word in this language, made as Scribe.make_one_change makes it for the manuscript:
        the type of change is drawn by its weight, and wherever the manuscript's scribe chooses a variant by
        familiarity, this scribe does too. Only the letters come from the language (Language), not from EVA.

        Arguments:
          word  tuple of letters to change

        Returns:
          the changed word (a tuple of letters)
        """

        weights = [self.params.get("weight_" + change_type, 0.0) for change_type in scribe.Scribe.CHANGE_TYPES]
        if sum(weights) <= 0:
            return word
        change_type = self.rng.choices(scribe.Scribe.CHANGE_TYPES, weights)[0]
        if not word:
            return word

        language = self.edit                          # the Language of this text: its letters and their frequencies
        if change_type == "swap":
            # swap two different neighbouring letters; the model chooses which pair
            candidates = []
            for i in range(len(word) - 1):
                if word[i] != word[i + 1]:
                    swapped = list(word)
                    swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
                    candidates.append(tuple(swapped))
            return self.choose_edited_word(candidates, [1.0] * len(candidates)) if candidates else word

        if change_type == "gallows":
            # half of the time delete a consonant near the start; otherwise a consonant takes the place of one letter
            consonant_positions = [i for i, letter in enumerate(word[:3]) if letter not in language.vowels]
            if consonant_positions and len(word) > 1 and self.rng.random() < 0.5:
                deleted = list(word)
                del deleted[self.rng.choice(consonant_positions)]
                return tuple(deleted)
            consonant = language.pick(language.letter_frequency, self.rng, among=language.insertable_consonants)
            candidates = [word[:i] + (consonant,) + word[i + 1:] for i in range(len(word)) if word[i] != consonant]
            return self.choose_edited_word(candidates, [1.0] * len(candidates)) if candidates else word

        if change_type == "e_glyphs_count" and language.repeated_letters:
            # repeated letters (Latin, German), the analogue of e/ee/eee: a doubled letter is written once or a letter is
            # doubled (colo/collo), or one minim group is read as another (in/m, n/u); the model chooses the variant
            candidates = []
            for i in range(len(word)):
                if i + 1 < len(word) and word[i] == word[i + 1]:
                    candidates.append(word[:i] + word[i + 1:])
                elif word[i] in language.doubling_letters and (i == 0 or word[i - 1] != word[i]):
                    candidates.append(word[:i + 1] + (word[i],) + word[i + 1:])

            text = "".join(word)
            for first, second in Language.MINIM_GROUPS:
                for one, other_group in ((first, second), (second, first)):
                    start = text.find(one)
                    while start >= 0:
                        candidates.append(tuple(text[:start] + other_group + text[start + len(one):]))
                        start = text.find(one, start + 1)
            return self.choose_edited_word(candidates, [1.0] * len(candidates)) if candidates else word

        if change_type == "e_glyphs_count":
            # half of the time drop one vowel (the model chooses which); otherwise insert a vowel (the model chooses where)
            vowel_positions = [i for i, letter in enumerate(word) if letter in language.vowels]
            if vowel_positions and len(word) > 1 and self.rng.random() < 0.5:
                return self.choose_edited_word([word[:i] + word[i + 1:] for i in vowel_positions],
                                               [1.0] * len(vowel_positions))
            vowel = language.pick(language.letter_frequency, self.rng, among=language.insertable_vowels)
            candidates = [word[:i] + (vowel,) + word[i:] for i in range(1, len(word) + 1)]
            return self.choose_edited_word(candidates, [1.0] * len(candidates))

        if change_type == "similar_glyph":
            # replace one letter by a similar one (one of its pairs, found from the text); the model chooses which and by which
            candidates, priors = [], []
            for i, letter in enumerate(word):
                if letter not in language.similar_letters:
                    continue
                options = sorted(language.similar_letters[letter])
                for other in options:
                    candidates.append(word[:i] + (other,) + word[i + 1:])
                    priors.append(1.0 / len(options))
            return self.choose_edited_word(candidates, priors) if candidates else word

        if change_type == "word_start":
            # half of the time drop the first letter; otherwise add a typical first letter, the model chooses which
            if len(word) > 2 and self.rng.random() < 0.5:
                return word[1:]
            letters = [letter for letter, _ in language.first_letter_frequency.most_common(OtherAlphabetScribe.PREFIX_COUNT)]
            priors = [language.first_letter_frequency[letter] for letter in letters]
            return self.choose_edited_word([(letter,) + word for letter in letters], priors)

        # the end of the word: changed at random, as for the manuscript
        return language.change_word_end(word, self.rng) or word

    @staticmethod
    def make_scribe(exemplar, params, rng, edit):
        """The scribe that writes the text: the manuscript's own scribe for EVA glyphs (the manuscript and the
        ciphers, edit None), or OtherAlphabetScribe for a language.

        Arguments:
          exemplar  list of the words of the exemplar
          params    dictionary of the parameters
          rng       random number generator
          edit      the Language of the text, or None for EVA glyphs
        """
        if edit is None:
            return scribe.Scribe(exemplar, params, rng)
        return OtherAlphabetScribe(exemplar, params, rng, edit)

    @staticmethod
    def run_once(arguments):
        """One pass of the scribe over the layout, measured as in scribe.Scribe.run_once. It is a separate function so
        that the passes can run in parallel processes.

        Arguments:
          arguments  tuple (layout, exemplar, params, seed, edit)

        Returns:
          (19 metrics, spreads between bifolia, overlap with the exemplar)
        """
        layout, exemplar, params, seed, edit = arguments
        text = OtherAlphabetScribe.make_scribe(exemplar, params, random.Random(seed), edit).write(layout)
        return (scribe.Metrics.whole_text_metrics(text, random.Random(seed + 1), shuffles=6),
                scribe.Metrics.calculate_spreads_between_bifolia(text), scribe.Metrics.exemplar_overlap(text, exemplar))

    @staticmethod
    def run_many_times(layout, exemplar, params, count, base_seed, edit, workers=8, show_progress=False):
        """`count` passes of the scribe in parallel, with the seeds base_seed, base_seed + 1, ...

        Arguments:
          layout         bifolia whose layout the scribe fills
          exemplar       list of the words of the exemplar
          params         dictionary of the parameters
          count          number of passes
          base_seed      seed of the first pass
          edit           the Language of the text, or None for EVA glyphs
          workers        number of parallel processes
          show_progress  True: print how many passes are done

        Returns:
          list of the results of run_once, in seed order
        """
        tasks = []
        for run in range(count):
            tasks.append((layout, exemplar, params, base_seed + run, edit))
        results = []
        with ProcessPoolExecutor(workers) as pool:
            for result in pool.map(OtherAlphabetScribe.run_once, tasks):      # results arrive in the order of the tasks
                results.append(result)
                if show_progress:
                    print(f"\r  {len(results)} of {count} passes done", end="", flush=True)
        if show_progress:
            print()
        return results


class Language:
    """Another language (Latin, Vietnamese, Hawaiian, German, Turkish, Hebrew): reading its text, and its letters for
    the scribe's edits. The edit types of the manuscript, translated to an ordinary alphabet, are made by
    OtherAlphabetScribe.make_one_change with the letters of this class:
      similar_glyph   replace a letter by a similar one
      word_start      drop the first letter, or add a typical first letter
      word_end        drop the last letter, or replace it by a typical last letter (Language.change_word_end)
      e_glyphs_count  delete or insert a vowel (or, with repeated_letters, a doubled letter or a minim group)
      gallows         delete or insert a consonant near the word start
      swap            swap two neighbouring letters (needs no letters of the language)
    Letters are chosen in proportion to their frequency in the text."""
    # Minims: i, u, n and m are written with the same short vertical strokes, so copyists confused these groups
    # (m and in look alike, n and u look alike). Used only for Latin and German, the languages with "repeated_letters"
    # in their alphabet files (many doubled letters, written in manuscripts with minims); not for the other languages.
    MINIM_GROUPS = [("m", "in"), ("m", "ni"), ("n", "u"), ("in", "ui"), ("ni", "iu")]

    def __init__(self, words, alphabet):
        """The letters of a language for the edits: frequencies of all, first and last letters counted on the text,
        and the similar letters, vowels and insertable letters given by the alphabet file.

        Arguments:
          words     words of the text (tuples of letters)
          alphabet  contents of the alphabet file (see data/latin.alphabet.json)
        """
        self.letter_frequency = Counter(letter for word in words for letter in word)
        self.first_letter_frequency = Counter(word[0] for word in words)
        self.last_letter_frequency = Counter(word[-1] for word in words)

        # similar letters: the pairs by which similar words of the text differ (found from the text, as for the manuscript)
        self.similar_letters = {}
        for first, second in alphabet["similar_pairs"]:
            self.similar_letters.setdefault(first, set()).add(second)
            self.similar_letters.setdefault(second, set()).add(first)

        self.vowels = set(alphabet["vowels"])
        self.insertable_vowels = set(alphabet["insertable_vowels"])
        self.insertable_consonants = set(alphabet["insertable_consonants"])

        # repeated letters (Latin, German): a letter doubled or undoubled, and minim groups that may replace each other
        self.repeated_letters = alphabet.get("repeated_letters", False)
        self.doubling_letters = set(alphabet.get("doubling_letters", ""))

    def change_word_end(self, word, rng):
        """The end of a word, changed at random as for the manuscript: in a word of more than two letters the last
        letter is dropped with chance 0.3; otherwise it is replaced by another letter that ends words of the text,
        in proportion to how often it does.

        Arguments:
          word  tuple of letters
          rng   random number generator
        """
        rng.random()   # one draw kept so the random numbers, and the published tables, stay exactly the same
        word = list(word)
        if len(word) > 2 and rng.random() < 0.3:
            return tuple(word[:-1])
        word[-1] = self.pick(self.last_letter_frequency, rng, exclude=word[-1])
        return tuple(word)

    def pick(self, counts, rng, exclude=None, among=None):
        """A random letter, in proportion to its count.

        Arguments:
          counts   Counter of letters
          rng      random number generator
          exclude  a letter that may not be chosen (or None)
          among    the letters allowed (or None: all)
        """
        options = [(letter, count) for letter, count in counts.items() if letter != exclude and (among is None or letter in among)]
        return rng.choices([letter for letter, _ in options], [count for _, count in options])[0]

    @staticmethod
    def load_text(path):
        """Words of a plain text file: lower case, letters only, each word a tuple of letters.

        Arguments:
          path  path to the text file
        """
        words = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            for raw in unicodedata.normalize("NFC", line.lower()).split():
                word = "".join(character for character in raw if character.isalpha())
                if word:
                    words.append(tuple(word))
        return words


class Cipher:
    """The four ciphers of the controls: their texts, made or read, and written in EVA glyphs, so that the scribe of
    the manuscript changes them with his own rules (the cipher controls of the paper).

    The ciphers (Cipher.NAMES):
      homophonic   Pliny (data/latin.txt) enciphered with a key like those of about 1400: three symbols for each
                   vowel, used in turn, one symbol for every other letter (Cipher.nomenclator without codes and nulls)
      nomenclator  the same key with one-symbol codes for 12 common words and 3 null symbols (Cipher.nomenclator)
      copiale      the Copiale cipher, a real enciphered manuscript (data/copiale.txt, Cipher.load_copiale)
      naibbe       the Naibbe cipher of Pliny, already written in EVA by its author (data/naibbe.txt, Cipher.load_eva_text)

    The symbols of the first three become EVA glyphs by frequency rank (Cipher.to_eva): the most frequent symbol is
    the most frequent glyph of the manuscript, and so on. Cipher.load gives the words of any of the four.
    The constants below are the key of the homophonic cipher and the nomenclator.
    """
    NAMES = ("homophonic", "nomenclator", "copiale", "naibbe")

    # the key of about 1400: three homophones per vowel, one symbol for the other letters, 12 codes, 3 nulls
    VOWELS = "aeiou"              # the letters that get several symbols (homophones)
    HOMOPHONES_PER_VOWEL = 3      # symbols per vowel, used in turn: a -> a0, a1, a2, a0, ...
    # the 12 most frequent function words of Pliny's text; in the nomenclator each is written by one code symbol
    CODE_WORDS = ("et", "in", "cum", "ex", "est", "ad", "aut", "non", "item", "ut", "quae", "vel")
    NULL_COUNT = 3                # null symbols (they stand for nothing), used in turn
    NULL_PROBABILITY = 0.1        # chance that one null is put into a word: about every tenth word

    @staticmethod
    def to_eva(words, manuscript_words):
        """Words of cipher symbols -> words of EVA glyphs, matched by frequency rank: the most frequent symbol becomes
        the most frequent glyph of the manuscript, the second the second, and so on. The cipher is then written with
        the manuscript's glyphs, so the manuscript's scribe can edit it with his own rules. If the cipher has more
        symbols than the manuscript has glyphs, the rarest symbols all become the rarest glyph.

        Arguments:
          words             words of the cipher (tuples of symbols)
          manuscript_words  words of the manuscript material (tuples of glyphs), for the glyph frequencies
        """
        glyph_counts = Counter(glyph for word in manuscript_words for glyph in word)
        glyphs_by_frequency = [glyph for glyph, _ in glyph_counts.most_common()]

        symbol_counts = Counter(symbol for word in words for symbol in word)
        glyph_of_symbol = {}
        for rank, (symbol, _) in enumerate(symbol_counts.most_common()):
            glyph_of_symbol[symbol] = glyphs_by_frequency[min(rank, len(glyphs_by_frequency) - 1)]
        return [tuple(glyph_of_symbol[symbol] for symbol in word) for word in words]

    @staticmethod
    def nomenclator(plain_words, seed=3, codes=True, nulls=True):
        """Encipher a text with a key like those of about 1400 (Barbavara, Mantua 1395-1403; Sercambi, Lucca): each vowel
        has three symbols, used in turn; every other letter has one symbol; the 12 CODE_WORDS have a code of one symbol;
        one of 3 nulls is put into a word with probability 0.1, at a random place, the nulls in turn. Without codes and
        nulls it is the homophonic cipher. Symbols are strings: they are only told apart and counted by Cipher.to_eva.

        Arguments:
          plain_words  words of the plain text (tuples of letters)
          seed         seed of the random numbers (where the nulls go)
          codes        True: code the CODE_WORDS
          nulls        True: put in nulls
        """
        rng = random.Random(seed)
        letters = sorted({letter for word in plain_words for letter in word})
        symbols = {}
        for letter in letters:
            count = Cipher.HOMOPHONES_PER_VOWEL if letter in Cipher.VOWELS else 1
            symbols[letter] = [f"{letter}{number}" for number in range(count)]

        turn = {letter: 0 for letter in letters}
        next_null = 0
        enciphered = []

        for word in plain_words:
            if codes and "".join(word) in Cipher.CODE_WORDS:
                cipher_word = ["code_" + "".join(word)]
            else:
                cipher_word = []
                for letter in word:
                    options = symbols[letter]
                    cipher_word.append(options[turn[letter] % len(options)])
                    turn[letter] += 1

            if nulls and rng.random() < Cipher.NULL_PROBABILITY:
                cipher_word.insert(rng.randint(0, len(cipher_word)), f"null{next_null % Cipher.NULL_COUNT}")
                next_null += 1
            enciphered.append(tuple(cipher_word))
        return enciphered

    @staticmethod
    def load_copiale(path):
        """Words of the Copiale transcription: words are split by spaces, the symbols of a word by |.

        Arguments:
          path  path to data/copiale.txt
        """
        words = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            for raw_word in line.split():
                words.append(tuple(raw_word.split("|")))
        return words

    @staticmethod
    def load_eva_text(path):
        """Words of a text already written in EVA (the Naibbe cipher); lines starting with # are skipped, and the letters
        are merged into glyph units (ch, sh, iin ...) as in the transliteration.

        Arguments:
          path  path to the text file
        """
        words = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            for raw_word in re.findall(r"[a-z]+", line):
                words.append(scribe.Transcription.to_units(tuple(raw_word)))
        return words

    @staticmethod
    def load(name, data_folder, manuscript_words):
        """Words (tuples of EVA glyphs) of one of the four ciphers (Cipher.NAMES): Naibbe as it is, Copiale converted
        by to_eva, the homophonic cipher and the nomenclator made from Pliny (data/latin.txt) and converted by to_eva.

        Arguments:
          name              one of Cipher.NAMES
          data_folder       the data folder
          manuscript_words  words of the manuscript material, for to_eva
        """
        data_folder = Path(data_folder)
        if name == "naibbe":
            return Cipher.load_eva_text(data_folder / "naibbe.txt")
        if name == "copiale":
            return Cipher.to_eva(Cipher.load_copiale(data_folder / "copiale.txt"), manuscript_words)

        pliny = Language.load_text(data_folder / "latin.txt")
        if name == "homophonic":
            # the homophonic part of the same key: three homophones per vowel used in turn, one symbol for other letters
            return Cipher.to_eva(Cipher.nomenclator(pliny, codes=False, nulls=False), manuscript_words)
        if name == "nomenclator":
            return Cipher.to_eva(Cipher.nomenclator(pliny), manuscript_words)
        raise ValueError(name)


class Control:
    """The controls of the paper: the main test of voynich_scribe.py repeated on ten other texts, six languages and four
    ciphers, each with the parameters fitted to that text (data/<text>.params.json).

    Each text is laid out word by word on the layout of the manuscript's bifolia (Transcription.lay_out): the fitting
    passage starts at word 1000 of the text, the test passage at word 30000 (5600 for the shorter Copiale), and the
    exemplar is the first 361 words, as many as in the manuscript's exemplar f1+f8. The scribe writes the test
    layout 100 times, and the metrics are compared with those of the text, as for the manuscript (Control.run).
    For a language two metrics are not compared: the gallows edits and p/f at paragraph start mean nothing in
    another alphabet, so 17 of the 19 remain. The ciphers are written in EVA glyphs, so all 19 are compared.
    """
    # text -> (file or cipher name, alphabet file or None for a cipher, where the fit passage and the test passage start
    #          in the text (word numbers), seed of the jackknife random numbers, as in the published runs)
    CONTROLS = {
        "latin":       ("latin.txt", "latin.alphabet.json", (1000, 30000), 127),
        "vietnamese":  ("vietnamese.txt", "vietnamese.alphabet.json", (1000, 30000), 137),
        "hawaiian":    ("hawaiian.txt", "hawaiian.alphabet.json", (1000, 30000), 147),
        "german":      ("german.txt", "german.alphabet.json", (1000, 30000), 177),
        "turkish":     ("turkish.txt", "turkish.alphabet.json", (1000, 30000), 167),
        "hebrew":      ("hebrew.txt", "hebrew.alphabet.json", (1000, 30000), 157),
        "homophonic":  ("homophonic", None, (1000, 30000), 127),
        "nomenclator": ("nomenclator", None, (1000, 30000), 127),
        "copiale":     ("copiale", None, (1000, 5600), 127),       # the Copiale cipher is shorter: 13 thousand words
        "naibbe":      ("naibbe", None, (1000, 30000), 127),
    }

    EXEMPLAR_WORDS = 361                  # as many words as the manuscript's exemplar bifolio f1+f8
    # the paragraph marks p/f and the gallows edits mean nothing in another alphabet: not compared for languages
    NOT_FOR_LANGUAGES = {"p,f at paragraph start", "gallows edit share"}

    @staticmethod
    def run(name, herbal_bifolia):
        """The test of one control text, as the main test of the manuscript: the text is laid out on the fitting and
        the test bifolia, the scribe writes the test layout 100 times with the parameters fitted to this text, and the
        metrics are compared. Prints the table of the text.

        Arguments:
          name            one of Control.CONTROLS
          herbal_bifolia  the 24 herbal bifolia of the manuscript (their layout is used)

        Returns:
          (metrics within 2 sigma, metrics compared, metrics beyond 3 sigma, sum of squared deviations)
        """
        source, alphabet_file, (fit_start, test_start), jackknife_seed = Control.CONTROLS[name]
        print(f"\n{name}: reading the text and measuring it", flush=True)
        data_folder = scribe.HERE / "data"
        if alphabet_file is None:
            words = Cipher.load(source, data_folder, scribe.Transcription.words_of(herbal_bifolia))
            edit = None                                    # EVA glyphs: the scribe's own changes
            skip = set()
        else:
            words = Language.load_text(data_folder / source)
            edit = Language(words, json.loads((data_folder / alphabet_file).read_text(encoding="utf-8")))
            skip = Control.NOT_FOR_LANGUAGES

        params = scribe.Scribe.load_params(data_folder / f"{name}.params.json")
        train_bifolia, test_bifolia = herbal_bifolia[0::2], herbal_bifolia[1::2]
        fit_layout = scribe.Transcription.lay_out(words, train_bifolia[1:], fit_start)
        test_layout = scribe.Transcription.lay_out(words, test_bifolia, test_start)
        exemplar = words[:Control.EXEMPLAR_WORDS]

        rng = random.Random(jackknife_seed)
        scribe.Metrics.jackknife(fit_layout, rng)          # the fitting target: uses up the same random numbers as the fit
        text_metrics, errors = scribe.Metrics.jackknife(test_layout, rng)

        print(f"  writing the test layout 100 times", flush=True)
        passes = OtherAlphabetScribe.run_many_times(test_layout, exemplar, params, 100, scribe.FIRST_RUN_SEED, edit,
                                                    show_progress=True)
        rows = scribe.Comparison.compute_table_rows(text_metrics, errors, passes, skip=skip)

        print(f"\n{name}: {len(words)} words", flush=True)
        scribe.Report.print_main_table(rows, text_name=name)

        matches = sum(row[0] < 2 for row in rows)
        mismatches = sum(row[0] >= 3 for row in rows)
        return matches, len(rows), mismatches, sum(row[6] ** 2 for row in rows)


if __name__ == "__main__":
    main()
