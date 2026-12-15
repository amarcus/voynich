#!/usr/bin/env python3
"""Fit the copying-scribe procedure to the manuscript, or to any other text, and test it on held-out material.

Usage:
    python3 fit.py
        Fit to the manuscript: check on known parameters, two fit runs, test on the 12 held-out bifolia.
    python3 fit.py --text data/latin.txt --alphabet data/latin.alphabet.json
        Fit to another text laid out on the manuscript's page and line layout (fit on one passage,
        test on another). The edits are translated to that text's letters with the alphabet file.
    python3 fit.py --cipher naibbe
        Fit to a cipher (homophonic, nomenclator, copiale, naibbe; see other_languages_scribe.py), laid out the same
        way. Its symbols are EVA glyphs, so the scribe changes them as in the manuscript; all 17 parameters and all
        19 statistics, as for the manuscript.

A fit takes hours (70 generations × 32 candidates × 5 runs, in parallel); --generations 5 gives a quick trial.
Results go to the --out folder (default: results/).

The reading of other texts and their changes (Language, OtherAlphabetScribe, Cipher, the alphabet file) are in
other_languages_scribe.py.
"""
import argparse
import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voynich_scribe as scribe  # noqa: E402
import other_languages_scribe as other  # noqa: E402

NOT_FOR_OTHER_SCRIPTS = {"p,f at paragraph start", "gallows edit share"}

EXEMPLAR_WORDS = 361
TEST_RUNS = 100


def main():
    """Fit the 17 parameters of the scribe to the manuscript, to another text (--text with an alphabet file) or to
    a cipher (--cipher): build the fitting and test layouts and the fitting target, check the fit on known parameters
    (manuscript only, unless --skip-check), run two searches, save the best sets, and test the best set on the
    held-out half (unless --no-test).
    """
    parser = argparse.ArgumentParser(description="Fit the copying-scribe procedure and test it on held-out material.")
    parser.add_argument("transcription", nargs="?", default=scribe.TRANSCRIPTION,
                        help="transliteration (default data/ZL3b-n.txt; its layout is used for any text)")
    parser.add_argument("--text", help="another text (plain words); without it the procedure is fitted to the manuscript")
    parser.add_argument("--cipher", choices=other.Cipher.NAMES, help="fit to a cipher instead (see the top of this file)")
    parser.add_argument("--alphabet", help="alphabet file for --text (JSON, see the top of this file)")
    parser.add_argument("--generations", type=int, help="generations of the search (default 70 for the manuscript, 50 for a text)")
    parser.add_argument("--seed", type=int, help="random seed (default 103 for the manuscript, 127 for a text)")
    parser.add_argument("--fit-seeds", type=int, nargs=2, help="seeds of the two fit runs (default 11 12 / 21 22)")
    parser.add_argument("--starts", type=int, nargs=2,
                        help="word offsets in the text of the fitting passage and the test passage "
                             "(default 1000 30000; for the shorter Copiale cipher 1000 5600)")
    parser.add_argument("--skip-check", action="store_true", help="skip the check on known parameters")
    parser.add_argument("--no-test", action="store_true",
                        help="stop after the fit, without the test: for the six searches of choose_and_test.py, where "
                             "the held-out half is not looked at before the choice")
    parser.add_argument("--out", default="results", help="output folder")
    arguments = parser.parse_args()
    output = Path(arguments.out)
    output.mkdir(parents=True, exist_ok=True)   # e.g. searches/latin/fits_21_22

    raw_lines = scribe.Transcription.load(arguments.transcription)
    transcription_lines = scribe.Transcription.format(raw_lines)

    # The bifolia of one scribe. For another text or a cipher only their layout is used (pages, lines, the number
    # of words in each line, paragraph starts): the text is laid out on them word by word (Transcription.lay_out).
    herbal_bifolia = scribe.Transcription.select_bifolia(transcription_lines, language="A", scribe="1", section="H")
    train_bifolia = herbal_bifolia[0::2]   # every second bifolio from the first: for fitting
    test_bifolia = herbal_bifolia[1::2]    # every second bifolio from the second: for the test
    ranges, default = dict(Parameters.RANGES), dict(Parameters.DEFAULT)
    ranges.update(Parameters.HAND_RANGES)
    default.update(Parameters.HAND_DEFAULT)

    if arguments.text or arguments.cipher:
        # another text in the manuscript's layout; line marks are a feature of the manuscript's script: off
        if arguments.cipher:
            # a cipher in EVA glyphs: the scribe of the manuscript with all its parameters, all 19 statistics
            words = other.Cipher.load(arguments.cipher, scribe.HERE / "data", scribe.Transcription.words_of(herbal_bifolia))
            edit = None
            skip = ()
            name = arguments.cipher
            default_starts = (1000, 5600) if arguments.cipher == "copiale" else (1000, 30000)
        else:
            words = other.Language.load_text(arguments.text)
            alphabet = json.loads(Path(arguments.alphabet).read_text(encoding="utf-8"))
            edit = other.Language(words, alphabet)
            for parameter in Parameters.LINE_MARKS:
                default[parameter] = 0.0
                ranges.pop(parameter)
            skip = NOT_FOR_OTHER_SCRIPTS
            name = Path(arguments.text).stem
            default_starts = (1000, 30000)
        # the longest word allowed after a change, taken from the text itself: the length that only 0.1% of its
        # words exceed (the same rule gives 8 for the manuscript, as in DEFAULT; Latin 15; Vietnamese 10)
        lengths = sorted(len(word) for word in words)
        default["maxlen"] = lengths[int(0.999 * len(lengths)) - 1]
        fit_start, test_start = arguments.starts or default_starts
        exemplar = words[:EXEMPLAR_WORDS]
        layout = scribe.Transcription.lay_out(words, train_bifolia[1:], fit_start)
        test_layout = scribe.Transcription.lay_out(words, test_bifolia, test_start)
        seed, fit_seeds, generations = arguments.seed or 127, arguments.fit_seeds or (21, 22), arguments.generations or 50
        print(f"{name}: {len(words)} words, exemplar {EXEMPLAR_WORDS} words, generations {generations}, parameters {len(ranges)}")
    else:
        edit = None                                   # the manuscript: the EVA changes of voynich_scribe.Scribe
        exemplar = scribe.Transcription.words_of(train_bifolia[:1])
        layout, test_layout = train_bifolia[1:], test_bifolia
        skip = ()
        seed, fit_seeds, generations = arguments.seed or scribe.STATISTICS_SEED, arguments.fit_seeds or (11, 12), arguments.generations or 70
        name = "manuscript"
        print(f"manuscript: exemplar f1+f8, {len(exemplar)} words; generations {generations}, parameters {len(ranges)}")

    rng = random.Random(seed)
    target, errors = scribe.Metrics.jackknife(layout, rng)
    target = {key: value for key, value in target.items() if key not in skip}
    scale = {key: max(errors[key], 0.03 * abs(target[key]), 0.01) for key in target}
    context = dict(layout=layout, exemplar=exemplar, edit=edit, target=target, scale=scale,
                   stability=scribe.Metrics.calculate_spreads_between_bifolia(layout), ranges=ranges, default=default)

    if not (arguments.text or arguments.cipher) and not arguments.skip_check:
        EvolutionarySearch.check_known_parameters(context, generations)

    print(f"\n=== 2. Fit ({len(layout)} bifolia) ===", flush=True)
    runs = sorted((EvolutionarySearch.run(context, f"{name}, run {i + 1}", fit_seed, generations)[::-1]
                   for i, fit_seed in enumerate(fit_seeds)), key=lambda run: run[0])

    print("  loss per run: " + ", ".join(f"{run_loss:.1f}" for run_loss, _ in runs))
    found = Parameters.spread([params for _, best_sets in runs for params in best_sets], ranges)
    for parameter, (low, high) in ranges.items():
        note = "not identifiable" if found[parameter][1] / (high - low) > 0.2 else ""
        print(f"  {parameter:<10} {found[parameter][0]:.2f} ± {found[parameter][1]:.2f}   {note}")

    params = runs[0][1][0]
    (output / f"params_{name}.json").write_text(json.dumps(params, indent=1), encoding="utf-8")
    for run_loss, best_sets in runs:   # the best set of every run, for the choice among searches (choose_and_test.py)
        (output / f"params_{name}_loss{run_loss:.1f}.json").write_text(json.dumps(best_sets[0], indent=1), encoding="utf-8")

    if arguments.no_test:
        return

    print(f"\n=== 3. Test on {len(test_layout)} held-out bifolia: {TEST_RUNS} runs ===", flush=True)
    real, real_errors = scribe.Metrics.jackknife(test_layout, rng)
    test_runs = other.OtherAlphabetScribe.run_many_times(test_layout, exemplar, params, TEST_RUNS, scribe.FIRST_RUN_SEED, edit)
    rows = scribe.Comparison.compute_table_rows(real, real_errors, test_runs, skip)
    scribe.Report.print_main_table(rows, name)
    with open(output / f"test_{name}.md", "w", encoding="utf-8") as report:
        report.write(f"| statistic | {name} | procedure | deviation | verdict |\n|---|---|---|---|---|\n")
        for _, key, value, error, mean, generated_spread, z in rows:
            report.write(f"| {key} | {value:.3f} ± {error:.3f} | {mean:.3f} ± {generated_spread:.3f} | {z:+.1f}σ | {scribe.Comparison.give_verdict(z)} |\n")
        report.write(f"\nFit loss per run: {', '.join(f'{run_loss:.1f}' for run_loss, _ in runs)}.\n")


class Parameters:
    """The parameters of the scribe for the fit.

    DEFAULT holds the starting values (a parameter that is not fitted keeps its value), RANGES the limits of the search
    for the 15 fitted parameters of the procedure, HAND_RANGES and HAND_DEFAULT the two of the hand (the swap weight and
    the judge power): 17 in all. LINE_MARKS are the three parameters of line decoration, a feature of the manuscript's
    script: for a language they are set to 0 and not fitted.
    """
    # Starting values of all parameters. A fitted parameter is drawn at random from RANGES at the start of the
    # search; the others keep these values (minlen and maxlen; for a language maxlen is taken from its text).
    DEFAULT = dict(
        minlen=1,
        maxlen=8,
        p_sample=0.3,
        p_local=0.8,
        p_unchanged=0.1,
        p_second_change=0.4,
        weight_similar_glyph=0.8,
        weight_word_start=0.6,
        weight_word_end=0.8,
        weight_e_glyphs_count=0.8,
        weight_gallows=1.2,
        p_first=0.6,
        p_last=0.15,
        p_par=0.45,
        habit_strength=1.0,
        habit_half_life_lines=400.0,
        bifolio_habit_shift=1.3,
    )

    # The 15 fitted parameters of the procedure and the limits of the search
    # (the "Range" column of the table of parameters in the paper).
    RANGES = dict(
        p_sample=(0, 1),
        p_local=(0, 1),
        p_unchanged=(0, 1),
        p_second_change=(0, 0.6),
        weight_similar_glyph=(0, 2),
        weight_word_start=(0, 2),
        weight_word_end=(0, 2),
        weight_e_glyphs_count=(0, 2),
        weight_gallows=(0, 2),
        p_first=(0, 0.9),
        p_last=(0, 0.4),
        p_par=(0, 1),
        habit_strength=(0, 4),
        habit_half_life_lines=(10, 1000),
        bifolio_habit_shift=(0, 2),
    )

    # The 2 fitted parameters of the hand: the weight of the swap edit and how word length counts in familiarity.
    HAND_RANGES = dict(
        weight_swap=(0.0, 2.0),
        judge_power=(0.0, 1.0),
    )
    # Their starting values.
    HAND_DEFAULT = dict(
        weight_swap=0.5,
        judge_power=0.75,
    )

    # The parameters of line decoration, a feature of the manuscript's script: for a language 0 and not fitted.
    LINE_MARKS = ("p_first", "p_last", "p_par")

    @staticmethod
    def spread(parameter_sets, ranges):
        """Mean and spread (standard deviation) of each fitted parameter over several good sets, to see which
        parameters the fit determines.

        Arguments:
          parameter_sets  list of parameter dictionaries
          ranges          the fitted parameters (their names are the keys)

        Returns:
          dict parameter -> (mean, standard deviation)
        """
        result = {}
        for name in ranges:
            values = [params[name] for params in parameter_sets]
            mean = sum(values) / len(values)
            result[name] = (mean, math.sqrt(sum((x - mean) ** 2 for x in values) / len(values)))
        return result


class EvolutionarySearch:
    """The evolutionary search for the parameters (Eiben and Smith 2015).

    A generation has POPULATION (32) parameter sets. Each set writes the fitting layout RUNS_PER_CANDIDATE (20) times
    and gets its loss; the SURVIVORS (8) with the lowest loss are kept, and new sets are made from two survivors: each
    parameter is taken from one of them and changed a little at random (less as the search goes on), within its range.
    The work is spread over WORKERS processes.
    """
    POPULATION, SURVIVORS, RUNS_PER_CANDIDATE, WORKERS = 32, 8, 20, 8

    # The context of a fit, shared with the worker processes:
    #   layout, exemplar, edit, target, scale, stability, ranges, default
    CONTEXT = {}

    @staticmethod
    def init_worker(context):
        """Give a worker process the context of the fit (called once, when the process starts).

        Arguments:
          context  dictionary: layout, exemplar, edit, target, scale, stability, ranges, default
        """
        EvolutionarySearch.CONTEXT.update(context)

    @staticmethod
    def average_stability(stabilities):
        """The spreads between bifolia, averaged over several texts.

        Arguments:
          stabilities  list of results of Metrics.calculate_spreads_between_bifolia

        Returns:
          dict metric -> (mean, spread), each averaged over the texts
        """
        return {key: (sum(s[key][0] for s in stabilities) / len(stabilities), sum(s[key][1] for s in stabilities) / len(stabilities))
                for key in scribe.Metrics.PER_BIFOLIO_METRICS}

    @staticmethod
    def loss(arguments):
        """The loss of one parameter set: the set writes the fitting layout once per seed, the mean of each metric is
        compared with the target in units of its scale, the squares are summed, and the penalty for unrealistic variation
        between bifolia is added.

        Arguments:
          arguments  tuple (params, seeds)

        Returns:
          the loss (a number)
        """
        params, seeds = arguments
        context = EvolutionarySearch.CONTEXT              # the context of this fit, given to the process at start
        rng = random.Random(seeds[0] * 7 + 1)
        run_metrics, texts = [], []
        for seed in seeds:
            writer = other.OtherAlphabetScribe.make_scribe(context["exemplar"], params, random.Random(seed), context["edit"])
            text = writer.write(context["layout"])
            run_metrics.append(scribe.Metrics.whole_text_metrics(text, rng, shuffles=4))
            texts.append(text)

        mean = {key: sum(run[key] for run in run_metrics) / len(run_metrics) for key in run_metrics[0]}
        deviation = sum(((mean[key] - context["target"][key]) / context["scale"][key]) ** 2
                        for key in context["target"] if not math.isnan(mean[key]))
        spreads = [scribe.Metrics.calculate_spreads_between_bifolia(text) for text in texts]
        return deviation + scribe.Metrics.stability_penalty(EvolutionarySearch.average_stability(spreads), context["stability"])

    @staticmethod
    def run(context, label, seed, generations):
        """One search: POPULATION random sets within the ranges, then the generations; the best loss is printed every
        10 generations.

        Arguments:
          context      the context of the fit (see init_worker)
          label        name printed with the progress
          seed         seed of the search (the fit seed)
          generations  number of generations

        Returns:
          (the SURVIVORS best sets of the last generation, the loss of the best)
        """
        ranges, default = context["ranges"], context["default"]
        rng = random.Random(seed)
        population = []
        for _ in range(EvolutionarySearch.POPULATION):
            params = dict(default)
            for name in ranges:
                params[name] = rng.uniform(*ranges[name])
            population.append(params)

        scored = []
        with ProcessPoolExecutor(EvolutionarySearch.WORKERS, initializer=EvolutionarySearch.init_worker,
                                 initargs=(context,)) as pool:
            for generation in range(generations):
                run_seeds = [1000 * generation + seed * 100000 + run for run in range(EvolutionarySearch.RUNS_PER_CANDIDATE)]

                losses = list(pool.map(EvolutionarySearch.loss, [(params, run_seeds) for params in population]))

                scored = sorted(zip(losses, range(len(population)), population), key=lambda item: item[0])

                best = [params for _, _, params in scored[:EvolutionarySearch.SURVIVORS]]

                if generation % 10 == 0 or generation == generations - 1:
                    print(f"  [{label}] generation {generation:2d}: best loss {scored[0][0]:.1f}", flush=True)

                step = 0.15 * (1 - generation / generations) + 0.02    # mutations shrink as the search goes on

                population = list(best)

                while len(population) < EvolutionarySearch.POPULATION:
                    parent_a, parent_b = rng.sample(best, 2)

                    child = dict(default)
                    for name in ranges:
                        low, high = ranges[name]
                        parent = parent_a if rng.random() < 0.5 else parent_b
                        child[name] = min(high, max(low, parent[name] + rng.gauss(0, step * (high - low))))

                    population.append(child)

        return [params for _, _, params in scored[:EvolutionarySearch.SURVIVORS]], scored[0][0]

    @staticmethod
    def check_known_parameters(context, generations):
        """Check of the fit on known parameters: the scribe writes the fitting layout 10 times
        with fixed known parameters, the search is run on this text as on the manuscript, and for each parameter the true
        value, the found one and how well it is recovered are printed (good: error below 12% of its range).

        Arguments:
          context      the context of the fit
          generations  number of generations
        """
        print("\n=== 1. Check of the fit on known parameters ===", flush=True)
        truth = dict(context["default"], p_sample=0.25, p_local=0.75, p_unchanged=0.1, p_second_change=0.35, weight_similar_glyph=0.7, weight_word_start=0.5, weight_word_end=0.9,
                     weight_e_glyphs_count=0.8, weight_gallows=1.3, p_first=0.55, p_last=0.15, p_par=0.45, habit_strength=1.1, habit_half_life_lines=300, bifolio_habit_shift=1.2)

        runs = other.OtherAlphabetScribe.run_many_times(context["layout"], context["exemplar"], truth, 10, 777000, context["edit"])
        target = {key: sum(run_metrics[key] for run_metrics, _, _ in runs) / len(runs) for key in runs[0][0]}
        stability = EvolutionarySearch.average_stability([s for _, s, _ in runs])
        best, best_loss = EvolutionarySearch.run(dict(context, target=target, stability=stability), "check", 7, generations)
        print(f"  best loss: {best_loss:.1f}")
        found = Parameters.spread(best, context["ranges"])
        for name, (low, high) in context["ranges"].items():
            error = abs(found[name][0] - truth[name]) / (high - low)
            quality = "good" if error < 0.12 else "approximate" if error < 0.25 else "poor"
            print(f"  {name:<10} true {truth[name]:<7.2f} found {found[name][0]:.2f} ± {found[name][1]:.2f}   {quality}")


if __name__ == "__main__":
    main()
