# Breakpoint: technical explanation

Innodata AI Hackathon 2026, Track 2 (Visual Problem & Model Evaluation).

## The visual problem and why it matters

People already hand vision-language models pictures of instruments, charts, diagrams and forms and act on the answers. The question Breakpoint asks is narrow and practical: **how hard can a picture get before a given model stops reading it correctly?**

The image family is synthetic technical graphics: the kind of picture where there is one right answer and a wrong one has a cost.

| Task family | Real-world counterpart |
|---|---|
| Read an analogue gauge | Pressure, temperature and flow meters; medical dials; utility meter readings |
| Compare bars with no value labels | Dashboards and report charts where the numbers are not printed |
| Count grid rows and columns | Tables, spreadsheets and forms |
| Follow a tangled path | Wiring diagrams, circuit traces, pipe and network schematics |
| Count overlapping circles | Cell and colony counts, parts on a tray, overlapping items in inventory photos |
| Count line crossings | Trend lines crossing in time-series charts, route maps |
| Familiar layout with one thing changed | Defect and anomaly inspection: noticing that this unit differs from what such units usually look like |

## Design decisions

**Answer first, picture second.** Each generator picks the answer from a uniform range, then builds a scene that has it. The answer is a property of the scene's geometry and never depends on how it was drawn. This also balances the answers, so no single value is a good blind guess.

**Verify every label from the pixels.** "Known by construction" is a claim, not evidence: a renderer can clip a shape, overdraw a line or place two lines so close that the picture no longer shows what the label says. `vtf/verify.py` is a second program that receives only the finished image and public layout facts (label names, axis range). It never sees the scene geometry or the answer. It derives the answer again with plain image analysis, and the dataset builder keeps an item only if both agree.

- Images are drawn without anti-aliasing, so each pixel is an exact, known colour.
- Elements that must look identical to a viewer (circles, paths) are drawn with a one-step difference in the red channel in a working copy of the image. The checker uses this to separate them without being told how many there are.
- **The tags never ship.** After the check passes, `core.flatten` repaints every tagged element in the one plain ink colour, and that flattened file is what is saved, hashed and sent to models. Otherwise a model (or anyone with an image library) could read the answer by counting distinct colours. A unit test confirms shipped images contain no tag colours.
- Honest limit: because the checker reads tags the renderer wrote, it catches a scene whose drawing does not match its label (clipping, overdraw, hidden or merged elements, wrong label), but it is not a from-scratch vision system. It shares the renderer's colour table and layout constants.

**Difficulty is one open-ended integer.** Each family maps a level to its parameters by formula (for example, level L means 2L+1 to 2L+3 circles). The fixed dataset uses levels 1 to 6; the adaptive search can keep climbing to the family's maximum.

**Find the breaking point, not just a score.** `vtf/adaptive.py` climbs the ladder with freshly generated items (a separate seed stream from the fixed dataset): 8 new items per level. A level is passed when accuracy is at least 60% and at least 25 points above the chance rate for those items. The climb continues until two levels in a row are failed, since difficulty is not perfectly monotone. Failed API calls are excluded, never counted as wrong. The output is "highest level passed" per model and family, with the per-level counts and every reply saved in `runs/<model>/adaptive.json`. With 8 items per level it is a coarse estimate, and the report prints the counts beside it.

**Grade deterministically.** Models must end with `ANSWER: <value>`. Counts and labels are matched exactly; gauge readings within a stated tolerance; grid sizes as an ordered pair. There is no LLM judge. Replies with no usable answer are counted wrong and reported separately, so a formatting failure is not mistaken for a vision failure.

**Measure guessing.** Every base item is also asked with no image attached. The report shows accuracy with the image, without it, and the difference.

**Report uncertainty.** Per-family accuracy carries a 95% interval from a bootstrap that resamples whole base scenes, because variants of one scene are not independent. Per-level points use the same bootstrap. The chance line on each chart is the per-item chance rate averaged over that level.

## Task variation strategy

Variation comes from four independent sources:

1. **Seven families** covering counting, comparison, estimation, tracing and memory-versus-seeing.
2. **Difficulty levels** that change what the picture demands (more items, smaller margins, fewer cues), not just its appearance.
3. **Answer-preserving variants** of each base scene: restyled (different background, ink, accent colours and stroke width), reworded (a second phrasing of the question), and mirrored (for families where left and right do not affect the answer). These measure consistency: a model that sees the picture should give the same verdict on all of them.
4. **Controls and changed layouts** in the familiar-layout family: level 1 is the usual object (8-column chessboard, 5-point star, 12-mark clock), levels 2 and 3 change it by one or more. Comparing the two shows whether a model counts or recalls.

Every item is derived from one master seed by hashing the seed with the family, level and index. The same command produces a byte-identical dataset, confirmed by a fingerprint over all image hashes.

## Core assumptions

- **Abstract pictures isolate perception.** A model cannot use world knowledge to guess how many circles were drawn, so a wrong answer is a seeing error. The cost is that results describe clean synthetic graphics, not photographs.
- **The pixel check confirms the picture matches its label.** It cannot prove a person would find the picture unambiguous. The margin filters exist for that: lines stay at least 44 px apart unless they cross; two paths may come within 10 px only where they actually cross, and only for a short stretch, so a path never touches another and turns back or runs along it; a winning bar must lead by a set margin.
- **Difficulty levels are ordered within a family but not comparable across families.** Level 4 of one task is not "as hard as" level 4 of another.
- **A model's reply is taken as given.** One attempt per item, provider default settings, no retries on wrong answers.
- **Small samples.** The fixed dataset has 5 base scenes per family and level (15 for the familiar-layout family, which has three levels). This shows a difficulty curve; it cannot separate two models that are close.

## Validation evidence

| Evidence | Where |
|---|---|
| Pixel-check agreement and rejected candidates per family | `dataset/verification.json`, and the report's "Dataset validation" table |
| Mutation testing: 280 seeded scenes (40 per family) are each corrupted so the picture no longer matches its label (element added or removed, paths swapped, needle moved, bars reordered, grid resized). The checker caught 280 of 280 | `vtf/mutate.py`, `logs/mutation_test.log` |
| Hand-written sabotage tests for each family | `tests/test_vtf.py`, class `VerifierCatchesErrors` |
| A scene is kept only if every variant of it (restyled, mirrored) passes the pixel check, not just the base image | `vtf/dataset.py`, `make_scene` |
| Replies are tied to the exact image they answered by its SHA-256; a reply for an older version of an image is ignored and asked again | `vtf/evaluate.py`, `vtf/report.py` |
| Grader unit tests, including off-format and ambiguous replies | `tests/test_vtf.py`, class `Grading` |
| Reproducibility test: same seed gives the same fingerprint, a different seed gives a different one | `tests/test_vtf.py`, `test_deterministic` |
| End-to-end test: a model that always answers correctly scores 100%, and a model with no image scores low | `tests/test_vtf.py`, class `EndToEnd` |
| Failure cases: wrong replies shown beside the image and the correct answer | `report/index.html`, "Example failures" |
| Test and pipeline logs from the committed run | `logs/` |
| Every raw model reply with its parsed answer and verdict | `runs/<model>/responses.jsonl` |

### Manual fixes

- **Star check.** The first version of the pixel check for stars miscounted points because some angle bins were empty. It rejected valid stars in a 120-scene trial. The check was corrected (wider bins and smoothing) before any committed data was generated with it. No labels were edited by hand.

- **Path ambiguity.** A review of the first dataset found path pictures where two paths touched without crossing, or ran together for a long stretch, so a careful person could not be sure which was which. The generator now rejects those scenes. 21 path answers changed as a result, and all path items were re-evaluated.
- **Tag leak.** The same review found that the hidden colour tags were present in the shipped files. Images are now flattened before saving, and the affected families were regenerated and re-evaluated.
- **Grader.** Three reply formats were being scored wrong and are now handled: a count followed by a breakdown in brackets ("7 (3 + 4)"), a grid size followed by words ("4x6 (4 rows, 6 columns)"), and a Unicode minus sign. The report re-grades every stored reply with the current grader, so grades never depend on when a reply was collected.

No labels, model replies or grades have been edited by hand.

## Reused components

- **Pillow** for drawing, **NumPy** for pixel analysis, **Matplotlib** for charts.
- **Python standard library** for HTTP calls, statistics and tests.
- No benchmark datasets, images or code from other projects are included. The task ideas draw on published evaluations, listed with links in [RESEARCH.md](RESEARCH.md).

## Model choices

Evaluated: three Google Gemini models of different sizes, `gemini-3.5-flash-lite`, `gemini-3.8-flash` and `gemini-4-hydrogen`, called through the Gemini API with default settings on 5 and 6 December 2026. Three sizes from one vendor show how the breaking point moves with model capacity while keeping everything else equal.

Adapters for Anthropic, OpenAI and OpenRouter are included in `vtf/models.py` but have not been run against live APIs.

`mock:*` models are offline stand-ins for testing the pipeline. They are handed the answer and are not vision models.

## Tools and models used to build this

- Claude Fable 5.2 (Anthropic), through Claude Code, was used to research prior work, to write the code and documentation, and to run an adversarial review of the project before submission. The fixes from that review are listed under "Manual fixes".
- Google Gemini models are the systems under evaluation.

## Known limitations

- Results describe synthetic graphics, not photographs or scanned documents.
- Sample sizes are small; read the intervals, not just the percentages.
- One vendor's models were evaluated.
- No human audit of the images has been done.
- The reasoning setting of each model is the provider default and is not logged.
- The Dockerfile has not been built on the development machine (no Docker available). `sh run_all.sh`, which is what the container runs, has been tested end to end.
- The fixed dataset and the adaptive search do not always agree on where a model breaks, because each uses few items per level. Both are shown.
