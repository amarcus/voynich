#!/usr/bin/env python3
"""The choice among several searches on the fitting half, then one test on the held-out half, then the global p-value.

This is how the parameters of the paper were chosen, for the manuscript and for every control text. First fit.py is run
three times with --no-test and two fit seeds each (six searches); every run leaves its best set as
params_<name>_loss<loss>.json. Then:

    python3 choose_and_test.py <text> <folder> [p-value texts, default 1000]

<text> is manuscript, one of the languages (latin, vietnamese, hawaiian, german, turkish, hebrew) or one of the ciphers
(homophonic, nomenclator, copiale, naibbe); <folder> holds the folders of the searches (fits_*/params_*_loss*.json).

The rule of the choice (written before the test): every saved set is run 100 times on the fitting layout; among the
sets with no metric beyond 2 sigma the one with the smallest sum of squared deviations is chosen, otherwise the one with
the smallest sum. The choice is printed and saved (chosen_params.json) before the held-out half is looked at. The
fitting and test material is built exactly as fit.py builds it (same layout, same seeds), so the test gives the same
table as fit.py and other_languages_scribe.py.
"""
import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voynich_scribe as scribe  # noqa: E402
import other_languages_scribe as other  # noqa: E402
import fit  # noqa: E402

RUNS = 100
# language -> (text, alphabet file, seed of the jackknife random numbers), as in fit.py --seed and Control.CONTROLS
LANGUAGES = {name: (source, alphabet, seed) for name, (source, alphabet, _, seed) in other.Control.CONTROLS.items()
             if alphabet is not None}


def material(transcription, kind):
    """The material of one text, built exactly as fit.py builds it: the fitting and test layouts, the exemplar,
    the edits of the text (a Language, or None for EVA glyphs), the metrics not compared, the fitting target with its
    errors, and the random number generator, left where fit.py leaves it before the test.

    Arguments:
      transcription  path to data/ZL3b-n.txt
      kind           manuscript, a language or a cipher (see the description of this file)

    Returns:
      dict(layout, test_layout, exemplar, edit, skip, target, errors, rng)
    """
    lines = scribe.Transcription.format(scribe.Transcription.load(transcription))
    herbal = scribe.Transcription.select_bifolia(lines, language="A", scribe="1", section="H")
    train, test = herbal[0::2], herbal[1::2]
    data_folder = scribe.HERE / "data"
    if kind == "manuscript":
        edit, skip, seed = None, (), scribe.STATISTICS_SEED
        exemplar = scribe.Transcription.words_of(train[:1])
        layout, test_layout = train[1:], test
    else:
        if kind in other.Cipher.NAMES:
            words = other.Cipher.load(kind, data_folder, scribe.Transcription.words_of(herbal))
            edit, skip, seed = None, (), 127
        elif kind in LANGUAGES:
            source, alphabet, seed = LANGUAGES[kind]
            words = other.Language.load_text(data_folder / source)
            edit = other.Language(words, json.loads((data_folder / alphabet).read_text(encoding="utf-8")))
            skip = fit.NOT_FOR_OTHER_SCRIPTS
        else:
            raise SystemExit(f"unknown text: {kind}")
        starts = (1000, 5600) if kind == "copiale" else (1000, 30000)
        exemplar = words[:fit.EXEMPLAR_WORDS]
        layout = scribe.Transcription.lay_out(words, train[1:], starts[0])
        test_layout = scribe.Transcription.lay_out(words, test, starts[1])

    rng = random.Random(seed)
    target, errors = scribe.Metrics.jackknife(layout, rng)       # the fitting target, as in fit.py
    target = {key: value for key, value in target.items() if key not in skip}
    return dict(layout=layout, test_layout=test_layout, exemplar=exemplar, edit=edit, skip=skip, target=target,
                errors=errors, rng=rng)


def simulated(arguments):
    """One more text of the procedure on the test layout, measured like the real one, with its own jackknife
    errors (for the p-value).

    Arguments:
      arguments  tuple (exemplar, params, edit, layout, seed, skip)

    Returns:
      (metrics, errors), without the metrics not compared
    """
    exemplar, params, edit, layout, seed, skip = arguments
    text = other.OtherAlphabetScribe.make_scribe(exemplar, params, random.Random(seed), edit).write(layout)
    metrics, errors = scribe.Metrics.jackknife(text, random.Random(seed + 1))
    return ({k: v for k, v in metrics.items() if k not in skip}, {k: v for k, v in errors.items() if k not in skip})


def total(metrics, errors, means, spreads):
    """T, the sum of the squared deviations z of one text from the procedure, as in
    Comparison.compute_total_squared_deviation; a metric whose value or error is not a number is skipped.

    Arguments:
      metrics  the metrics of the text
      errors   their jackknife errors
      means    the means of the procedure's runs
      spreads  the standard deviations of the procedure's runs

    Returns:
      T
    """
    t = 0.0
    for k in means:
        parts = (metrics[k], errors[k], means[k], spreads[k])
        if any(math.isnan(x) for x in parts):
            continue
        t += ((metrics[k] - means[k]) / math.sqrt(errors[k] ** 2 + spreads[k] ** 2)) ** 2
    return t


def table(real, errors, runs, skip):
    """The comparison of a text with the procedure's runs, as in the main table.

    Arguments:
      real    the metrics of the text
      errors  their jackknife errors
      runs    the results of the procedure's runs
      skip    the metrics not compared

    Returns:
      (rows of the table, sum of z squared, number of metrics within 2 sigma)
    """
    rows = scribe.Comparison.compute_table_rows(real, errors, runs, skip)
    return rows, sum(row[6] ** 2 for row in rows), sum(row[0] < 2 for row in rows)


def main():
    """Run from the command line: choose among the saved sets on the fitting half, test the chosen set once on the
    held-out half and compute the global p-value; everything is printed and written to choose_and_test.log in the
    folder of the searches.
    """
    arguments = sys.argv[1:]
    # a first argument ending in .txt is the transliteration (as in older commands); without it data/ZL3b-n.txt
    transcription = arguments.pop(0) if arguments and arguments[0].endswith(".txt") else scribe.TRANSCRIPTION
    if len(arguments) < 2:
        raise SystemExit(__doc__)

    kind, folder = arguments[0], Path(arguments[1])
    texts = int(arguments[2]) if len(arguments) > 2 else 1000
    m = material(transcription, kind)
    out = open(folder / "choose_and_test.log", "w", encoding="utf-8")

    def say(text):
        """Print a line and write it to the log at once.

        Arguments:
          text  the line
        """
        print(text, flush=True)
        out.write(text + "\n")
        out.flush()

    # 1. the choice, on the fitting layout only
    candidates = []
    for path in sorted(folder.glob("fits_*/params_*_loss*.json")):
        params = json.loads(path.read_text())
        runs = other.OtherAlphabetScribe.run_many_times(m["layout"], m["exemplar"], params, RUNS, scribe.FIRST_RUN_SEED, m["edit"])
        rows, squared, matches = table(m["target"], m["errors"], runs, m["skip"])
        clean = all(row[0] < 2 for row in rows)
        candidates.append((not clean, squared, str(path.relative_to(folder)), params))
        say(f"fitting half: {path.relative_to(folder)}: {matches} of {len(rows)}, sum {squared:.1f}")

    if not candidates:
        raise SystemExit(f"no fits_*/params_*_loss*.json in {folder}")
    candidates.sort(key=lambda c: (c[0], c[1]))
    _, _, chosen_name, params = candidates[0]
    say(f"CHOSEN (before the test): {chosen_name}")
    (folder / "chosen_params.json").write_text(json.dumps(params, indent=1), encoding="utf-8")

    # 2. one test on the held-out layout
    real, real_errors = scribe.Metrics.jackknife(m["test_layout"], m["rng"])
    real = {k: v for k, v in real.items() if k not in m["skip"]}
    runs = other.OtherAlphabetScribe.run_many_times(m["test_layout"], m["exemplar"], params, RUNS, scribe.FIRST_RUN_SEED, m["edit"])
    rows, squared, matches = table(real, real_errors, runs, m["skip"])
    say(f"\nTEST on held-out ({kind}): {matches} of {len(rows)} within 2 sigma, mismatches (>3) {sum(r[0] >= 3 for r in rows)}, T {squared:.1f}")
    say("| metric | text | procedure | z |\n|---|---|---|---|")
    for _, key, value, error, mean, spread, z in rows:
        say(f"| {key} | {value:.3f} ± {error:.3f} | {mean:.3f} ± {spread:.3f} | {z:+.1f} |")

    # 3. the global p-value: T of the real text against T of simulated texts treated the same way
    if texts > 0:
        means, spreads = {}, {}
        for key in real:
            values = [r[0][key] for r in runs if not math.isnan(r[0][key])]
            means[key] = sum(values) / len(values)
            spreads[key] = math.sqrt(sum((v - means[key]) ** 2 for v in values) / (len(values) - 1))
        t_real = total(real, real_errors, means, spreads)
        tasks = [(m["exemplar"], params, m["edit"], m["test_layout"], scribe.P_VALUE_FIRST_SEED + i, m["skip"]) for i in range(texts)]
        with ProcessPoolExecutor() as pool:
            ts = sorted(total(sm, se, means, spreads) for sm, se in pool.map(simulated, tasks))
        at_least = sum(t >= t_real for t in ts)
        say(f"\np-value: T = {t_real:.1f}; simulated median {ts[texts // 2]:.1f}, 95% below {ts[int(0.95 * texts)]:.1f}; "
            f"p = {(at_least + 1) / (texts + 1):.4f} ({at_least} of {texts})")


if __name__ == "__main__":
    main()
