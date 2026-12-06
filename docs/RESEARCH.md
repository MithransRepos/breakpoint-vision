# Verify the labels, then find breaking points

A generator of synthetic images with metadata-derived answers is no longer novel. Task Me Anything, BYO-Eval, BlindTest and VisOnlyQA already do it, so the Visual Task Factory should be designed around what those systems leave out. Three gaps stand out in the surveyed literature. No benchmark re-derives its "correct by construction" answer from the rendered pixels. No benchmark runs a closed-loop search for each model's breaking point on freshly generated images. And none combines exact, label-known metamorphic variants with pairwise scoring. Task choice should follow the weaknesses that persist in 2026 models: tracing paths through crossings, counting dense or overlapping items, reading a pointer against a scale, estimating unlabelled chart values, and counting familiar layouts that have been altered. Label reading, digital readouts and counting up to five well-separated shapes are at or near ceiling and belong only in a control tier. On grading, the factory controls the answer type, so it should score deterministically by type and report chance, majority and no-image baselines with confidence intervals. A few hundred items can only separate models that differ by roughly 7 to 13 points, and the report must say so. The originality claims rest on about a dozen targeted searches, not a systematic review, and no per-task BlindTest numbers for 2026 frontier models were found.

## Generators are crowded; verified labels and adaptive search are not

The genre has run through three generations. CLEVR (2017) set the template: scenes sampled from a scene graph, each question paired with a functional program executed on that graph, ill-posed and degenerate questions rejected, and answers rejection-sampled toward uniform within each of 90 question families ([CLEVR](https://ar5iv.arxiv.org/html/1612.06890)). FigureQA, DVQA and PlotQA scaled template chart QA to millions of pairs ([PlotQA](https://arxiv.org/pdf/1909.00997)). From 2023 the influential work became small diagnostic suites. BlindTest drew seven tasks from 2D primitives and four 2024 models averaged **58.57%** against roughly 24% chance ([BlindTest v4](https://arxiv.org/html/2407.06581v4)). VisOnlyQA built geometry figures from scripts with no LLM in the loop ([VisOnlyQA](https://ar5iv.labs.arxiv.org/html/2412.00947)). Tunnel Vision used 125 to 200 procedurally generated examples per variant ([Tunnel Vision](https://arxiv.org/html/2507.13361v1)).

The third generation is the factory itself. **Task Me Anything** ships 28 programmatic task generators able to produce 750M QA pairs ([Task Me Anything](https://arxiv.org/abs/2406.11775)). **BYO-Eval** renders the Cartesian product of YAML-defined variables in Blender and reads answers from per-image JSON legends; a 210-image GPT-4.1 diagnostic cost about $0.44 ([BYO-Eval](https://arxiv.org/html/2506.05440v1)). AutoBench-V automates everything but gives up construction-time ground truth because models generate the images and answers ([AutoBench-V](https://arxiv.org/abs/2410.21259)).

The design lessons these works repeat are now table stakes:

| Lesson | Precedent |
|---|---|
| Answer = deterministic program over generator metadata | CLEVR, VisOnlyQA, BYO-Eval |
| Balance answers; reject ill-posed and degenerate items | CLEVR |
| Sweep one parameter at a time; report curves, not one score | BlindTest, BYO-Eval |
| Report chance and human baselines | BlindTest, Tunnel Vision |
| Two or more prompt paraphrases; constrained output format | BlindTest |
| Shortcut-blocking variant beside a shortcut-available control | Tunnel Vision (single-colour vs unique-colour wires) |
| Negated and option-balanced question pairs | VisOnlyQA |
| Regenerate from seeds because static sets get contaminated | [VLB](https://arxiv.org/abs/2410.08695) |

Two cautions follow from the same record. Template chart QA overstates ability: CharXiv found small changes to charts or questions cut performance by up to 34.5% ([CharXiv](https://arxiv.org/pdf/2406.18521.pdf)). And a public generator doubles as training data: models trained only on Euclid's synthetic shapes beat Gemini-1.5-Pro on Geoperception ([Euclid](https://arxiv.org/pdf/2412.08737)).

What is original, then? The research notes rank four ideas as most differentiated, and this is their assessment, not a sourced claim. First, **independent pixel-level verification**: every surveyed benchmark trusts its generator, and none measures how often occlusion, clipping or anti-aliasing makes the label wrong. Second, **adaptive threshold search**: prior work reports curves over pre-chosen grids, or selects items from fixed pools as AutoJudger does ([AutoJudger](https://arxiv.org/html/2505.21389v1)); no closed-loop staircase over a generator parameter was found. Third, **exact metamorphic suites**: MetaRA applies metamorphic relations to real images without ground truth ([MetaRA](https://arxiv.org/pdf/2605.19307)), whereas a generator knows the expected answer of every variant. Fourth, **programmatic minimal pairs** scored pairwise; existing counterfactual sets use edited real images with human review ([VLMs are Biased](https://arxiv.org/pdf/2505.23941)). More task families, larger datasets, leaderboards and LLM-written questions add little.

## Models recognise objects but cannot bind positions to them

The persistent failures share one cause: localisation precision, not recognition. On MeasureBench most models name an instrument's unit above 90% of the time yet read its value at 17 to 31% ([MeasureBench](https://arxiv.org/html/2510.26865v2)). Five mid-2025 models scored 100% on unmodified familiar images and **17.05%** when one element was changed, with about three quarters of answers matching the memorised prior ([VLMs are Biased](https://arxiv.org/html/2505.23941v1)).

| Task family | Evidence it still discriminates | Main difficulty knobs |
|---|---|---|
| Path tracing | Exact match: Gemini 3.1 Pro 0.82, GPT-5.4 0.78, Claude Opus 4.6 0.13 ([TraversalBench](https://arxiv.org/html/2604.10999)) | Self-intersections (strongest), tortuosity, vertex count, distractor lines |
| Dense or overlapping counting | Dense subset exact: Gemini 3.1 Pro 49.0%, GPT-5.5 20.0%, Claude Opus 4.8 1.0% ([HoloCount](https://arxiv.org/html/2607.06420)) | Count past 5, overlap, object size at or below 32 px |
| Dials and gauges | GPT-5 16.9% and Gemini 2.5 Pro 26.3% on synthetic instruments; composite dials 1.7 to 15% ([MeasureBench](https://arxiv.org/html/2510.26865v2)) | Tick density, pointer count, readout type |
| Prior-conflict counting | Game boards with one row and column changed: 0.00 to 4.76% across five models ([VLMs are Biased](https://arxiv.org/html/2505.23941v1)) | Familiar layout with one element changed, each with a matched control |
| Chart visual reasoning | Visual questions about 50 to 53% vs 85 to 89% on text-answerable ones for top models; humans 98.2% ([ChartMuseum](https://arxiv.org/html/2505.13444v3)) | Removing data labels, sparse axes, line crossings |
| Large grid reading | Gemini 3.x read 13 of 24 extra-large grids exactly in one view ([Seeing vs. Counting](https://arxiv.org/html/2611.08998v1)) | Grid dimension 7×7 and above; empty cells |

Proximity is the lever with the best documentation. Two-circle accuracy was worst at tangency and small gaps, while resolution had no consistent effect and line width only a slight one ([BlindTest v4](https://arxiv.org/html/2407.06581v4)). The same paper found all four models counted five overlapping circles at 96% or better and fell sharply from six, that path accuracy dropped 59% to 41% to 26% for one, two and three paths, and that empty grids scored 34% against 60% for grids with text in the cells. Those curves are from 2024 models; equivalent curves for 2026 models were not found, so the thresholds are starting points for a pilot sweep and not settled facts.

Two findings shape the reporting. Exact and tolerant scoring diverge widely: Gemini 3.1 Pro's dense counts are 49.0% exact but 79.0% within 5% ([HoloCount](https://arxiv.org/html/2607.06420)). And reasoning effort moves thresholds, with one model rising from 69% to 92% between low and high thinking on one task class ([Seeing vs. Counting](https://arxiv.org/html/2611.08998v1)), so the setting must be logged per run.

Saturation is the mirror image. Frontier models are at or near ceiling on unmodified familiar images, chart questions answerable from printed text, and small binary-image tasks (98 to 100% for Gemini 3.x) ([Seeing vs. Counting](https://arxiv.org/html/2611.08998v1)). Saturation is also vendor-specific. Path tracing is nearly solved for Gemini and GPT flagships but not Claude. Absent-object counting sits at 85 to 96% for most models yet only 55 to 62% for Gemini 3.x ([HoloCount](https://arxiv.org/html/2607.06420)). A fixed-difficulty suite therefore risks looking solved on day one, which is the practical argument for unbounded parametric difficulty.

## Deterministic grading and honest statistics carry the credibility

"Known by construction" needs evidence. Widely used test sets carry an estimated 3.3% label errors on average ([Northcutt et al.](https://arxiv.org/abs/2103.14749)), and ChartQAPro's annotators initially agreed on only 66.17% of items ([ChartQAPro](https://arxiv.org/html/2504.05506)). The established controls are generation-time rejection (CLEVR), an "all strong models wrong, so inspect" screen ([MMBench](https://arxiv.org/html/2307.06281v5)), and a human audit of a sample. The notes add a stronger step by inference: recompute each answer from the rendered PNG through a separate code path and reject disagreements. Its benefit is unquantified, because no source reports how often such a check fires.

Grading error is large enough to distort results. A single multiple-choice pass overstated accuracy by 4.7 to 34.1 points relative to circular evaluation, and heuristic answer parsing succeeded for 64.8% to over 99% of outputs depending on the model ([MMBench](https://arxiv.org/html/2307.06281v5)). The factory avoids both problems because it controls answer type. It should require a fixed final line such as `ANSWER: X`, parse it deterministically, and record format failures as their own category, as Inspect's scorers do ([Inspect](https://inspect.aisi.org.uk/scorers.html)). Tolerance should follow ChartQAPro: exact match for categorical answers and years, relative error only for estimated values ([ChartQAPro](https://arxiv.org/html/2504.05506)).

Blind baselines are expected. GeminiPro reached 42.9% on MMMU with no image, and MMStar discarded about 48% of its candidate pool after text-only models answered the questions ([MMStar](https://arxiv.org/html/2403.20330)). MMStar's multimodal gain, with-image score minus no-image score, is the statistic to report.

Sample size sets what can be claimed. Detecting a 3-point gap at 80% power takes about 969 questions; with 198 questions the minimum detectable effect is 13.2%, falling to 7.5% with ten resamples per item ([Adding Error Bars to Evals](https://arxiv.org/html/2411.00640v1)). The same paper recommends paired per-item comparisons and standard errors clustered on shared sources, which on popular evals were over three times the naive ones ([Anthropic summary](https://www.anthropic.com/research/statistical-approach-to-model-evals)). Variants of one base scene form exactly such a cluster. On reproducibility, 17 of 24 audited benchmarks shipped no script to replicate their results and 14 of 24 reported no uncertainty ([BetterBench](https://arxiv.org/html/2411.12990v1)), so a one-command replication path is a cheap way to stand out.

## Design decisions

| Area | Decision |
|---|---|
| Positioning | Pitch verified labels and per-model breaking points. Do not pitch "a generator" or "models fail simple tasks". |
| Task families | Build path tracing with crossings, dense and overlapping counting, dial and gauge reading, prior-conflict boards and clocks, unlabelled chart estimation, and large grid reading. |
| Control tier | Keep an easy level in every family (five or fewer separated shapes, labelled bars, one path, digital readout). Report the easy-to-hard gap. |
| Difficulty knobs | Expose gap or overlap, count (straddling 5, up to 50+), crossings and distractor paths, grid size (5, 7, 9, 12+), cue removal, tick density and pointer count. Treat resolution and line width as secondary. |
| Ground truth | Sample the answer first, then build the scene. Enforce ambiguity margins as recorded parameters. Derive the answer from metadata and again from pixels; reject mismatches and publish the count. |
| Shortcut controls | Report chance, majority-class and no-image baselines per task. Pair every prior-conflict item with an unmodified control. |
| Variants | Emit answer-preserving and answer-changing variants per base scene. Report accuracy, consistency rate and all-variants-correct group accuracy. |
| Prompts and output | Use two or more paraphrase templates per task and a fixed `ANSWER:` line. Prefer free-form integer or short answers over multiple choice. |
| Grading | No LLM judge. Exact match for counts and categories, stated tolerance for estimates plus a tolerance-sensitivity table. Report parse-failure rate per model. Unit-test the grader. |
| Adaptive search | Run a staircase or bisection on one knob per task and model. Report the threshold with an interval, such as "counts reliably to N". |
| Statistics | Give n and a Wilson 95% interval for every cell. Compare models with paired differences, clustered on base scene. State the minimum detectable difference. |
| Reproducibility | Derive per-item seeds by hashing version, task and index. Pin libraries and fonts. Write a JSONL manifest with parameters, gold answer and image hash. Store raw responses, model version and reasoning setting. |
| Human audit | Have a person answer a stratified sample of about 100 items from the image alone. Report agreement with an interval. |

The first cut, if time is short, should be task breadth: two or three families with verification, baselines and difficulty curves are more defensible than six without them.

## Conclusion

Label verification, the most distinctive feature available, is also the one prior work needs most. The tasks that still defeat frontier models sit at tangency, single-tick and one-pixel margins, which is exactly where a renderer's anti-aliasing makes the "known" answer ambiguous. A factory that pushes difficulty toward those margins without a pixel-level check would generate its hardest items where its labels are least trustworthy.

Two questions stay open and are cheap to settle empirically. The first is how late-2026 models perform on BlindTest-style primitives: the only evidence found is a figure caption in the December 2026 journal version saying Gemini 3 Pro preview and GPT-5.2 still fail the two-circles task, with no magnitudes ([Nature portfolio article](https://www.nature.com/articles/s44488-026-00020-0)). The second is whether the prior-conflict effect survives in 2026 models, since no re-run was found. A pilot sweep on day one answers both and decides which families earn the item budget.
