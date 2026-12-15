"""Find the pairs of "similar glyphs" of a text from the text itself.

Method: take the word types that occur at least MIN_COUNT times; for every two types of the same length (in units)
that differ in exactly one position, count the replacement (a, b) at that position. The most frequent replacements
are the pairs by which similar words of this text differ. For the manuscript the units are those of the program
(ch, sh, ee, iin ...), for another text single letters. Only the fitting half (train bifolia) of the manuscript is
used, as for the fit.

Run (from this folder):
  python3 find_pairs.py manuscript
  python3 find_pairs.py data/latin.txt
"""
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
import voynich_scribe as scribe
import other_languages_scribe as other

MIN_COUNT = 2
TOP = 20


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)

    source = sys.argv[1]
    words = load_words(source)
    pairs, examples = count_replacements(words)
    total = sum(pairs.values())
    print(f"{source}: {len(words)} words, {total} word-type pairs differing in one unit\n")
    print("| rank | pair | word pairs | share | example |")
    print("| ---- | ---- | ---------- | ----- | ------- |")
    for rank, (pair, count) in enumerate(pairs.most_common(TOP), 1):
        print(f"| {rank} | {pair[0]}/{pair[1]} | {count} | {count / total:.3f} | {examples[pair]} |")


def load_words(source):
    if source == "manuscript":
        raw_lines = scribe.Transcription.load(CODE / "data" / "ZL3b-n.txt")
        lines = scribe.Transcription.format(raw_lines)
        herbal_bifolia = scribe.Transcription.select_bifolia(lines, language="A", scribe="1", section="H")
        return [tuple(word) for word in scribe.Transcription.words_of(herbal_bifolia[0::2])]
    return other.Language.load_text(source)


def count_replacements(words):
    counts = Counter(words)
    types_by_length = {}
    for word, count in counts.items():
        if count >= MIN_COUNT:
            types_by_length.setdefault(len(word), []).append(word)

    pairs, examples = Counter(), {}
    for same_length in types_by_length.values():
        for first, second in combinations(same_length, 2):
            differences = [i for i in range(len(first)) if first[i] != second[i]]
            if len(differences) != 1:
                continue
            i = differences[0]
            pair = tuple(sorted((first[i], second[i])))
            pairs[pair] += 1
            examples.setdefault(pair, "".join(first) + "/" + "".join(second))
    return pairs, examples


if __name__ == "__main__":
    main()
