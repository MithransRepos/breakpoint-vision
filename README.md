# Breakpoint

**How hard can a picture get before an AI model stops reading it correctly?**

Breakpoint is a factory for visual tests. It draws pictures whose answers are fixed before a pixel is drawn, checks every answer a second time from the pixels, and uses them to find the difficulty level at which a vision-language model stops seeing accurately.

Innodata AI Hackathon 2026, Track 2: Visual Problem & Model Evaluation. Team Excelsior.

**Live demo: https://breakpoint-vision.vercel.app** ([full scorecard](https://breakpoint-vision.vercel.app/report/index.html))

![Accuracy by difficulty level](report/accuracy_by_level.png)

## Why this problem

People already hand AI models photos of gauges, charts, tables and wiring diagrams and act on the answers. A single benchmark score does not say when that is safe. Breakpoint reports, per task, the level a model passes and the level where it breaks, so the question "can I trust it on this kind of picture?" gets a specific answer.

| Task family | What the model must do | Real-world counterpart |
|---|---|---|
| `gauge_read` | Read a needle against a scale | Pressure, temperature and utility meters; medical dials |
| `bar_chart` | Pick the tallest or shortest bar, no value labels | Dashboards and report charts |
| `grid_dims` | Count rows and columns of an empty grid | Tables, spreadsheets, forms |
| `path_trace` | Follow one line through a tangle to its end | Wiring diagrams, circuit traces, pipe schematics |
| `circle_count` | Count overlapping circles | Cell and colony counts, parts on a tray |
| `line_intersections` | Count how often two lines cross | Trend lines in time-series charts, route maps |
| `prior_conflict` | Count a feature of a familiar object that has been changed (a chessboard with 9 columns, a star with 6 points) | Defect inspection: noticing that this unit differs from the usual one |

Each family has a difficulty ladder driven by one integer. Level 1 is easy; the top level (6 to 12, depending on the family) is hard for a person in a hurry.

## What we found

Three Google Gemini models of different sizes were each asked 1,035 questions on the fixed dataset, then run through the breaking-point search. Full scorecard: [report/REPORT.md](report/REPORT.md) (or open `report/index.html`).

| | `gemini-3.5-flash-lite` (small) | `gemini-3.8-flash` (mid) | `gemini-4-hydrogen` (large) |
|---|---|---|---|
| Correct with the image (810 items) | 55.6% | 82.2% | 96.5% |
| Correct with no image (225 items) | 8.9% | 10.2% | 8.9% |
| Compare bars | 100% | 100% | 100% |
| Count line crossings | 67% | 100% | 100% |
| Follow a tangled path | 59% | 84% | 97% |
| Count grid rows and columns | 56% | 58% | 100% |
| Read a gauge (strict) | 13% | 80% | 89% |
| Count overlapping circles | 12% | 54% | 88% |
| Familiar layout, changed | 62% | 94% | 100% |

1. **One score hides the shape of the failure.** All three models are perfect at comparing bars, even at level 12 where the winner leads by about 1%. The same small model that never misses a bar gets 12% on counting circles.
2. **Counting overlapping circles breaks every model.** Highest level passed on fresh pictures: 0, 2 and 5 of 12. The large model is 20 of 20 up to level 4 (9 to 11 circles) and 9 of 20 at level 6.
3. **Grid size separates the large model from the other two.** Small and mid both fall apart past level 3 (roughly 7 by 9); the large model is 120 of 120 and passes all 12 levels of the search.
4. **The small model answers from memory, on clock faces.** On familiar objects drawn normally it scores 100%. With one thing changed it scores 62%. All 36 clock faces with 10, 11, 13 or 14 tick marks were answered "12", so 36 of its 46 wrong answers are the usual value. It counted the changed chessboards, dice and traffic lights correctly. The mid model made the same clock error 6 times; the large model never.
5. **Gauge errors are near misses, not blindness.** Under strict scoring the small model gets 13%; within 5% of the scale it gets 60%. Mid and large reach 100% at 5%.
6. **Consistency is its own signal.** The mid model gives the same verdict on every variant of a circle scene in only 40% of scenes: restyling or mirroring the same picture changes whether it counts correctly.
7. **Guessing does not explain any of it.** Without the image the models score about 9 to 10%, close to or below the chance rate.

### What this means in practice

- **Reading bar charts without printed values** is safe to delegate to any of these three models, on clean charts like these.
- **Counting anything that overlaps** (cells, parts, items) is not: even the large model drops below 50% at 13 to 15 circles.
- **Table and form structure** needs the large model. The two smaller ones miscount rows and columns once a grid passes about 7 by 9.
- **Meter reading** with the smaller models needs a tolerance band or a second check; the small model is within 5% of the scale only 60% of the time.
- **Inspection for "something is different"** needs care with the small model: on clock faces it reported the usual 12 marks every time, whatever was drawn.

These are statements about clean synthetic graphics with 15 to 20 items per level. They show where to look, not a guarantee for photographs.

## How the answers are validated

"Correct by construction" is a claim. This is the evidence.

- **Answer first, picture second.** The generator picks the answer from a uniform range, then builds a scene that has it. Drawing never feeds back into the label.
- **Independent pixel check.** [vtf/verify.py](vtf/verify.py) receives only the finished image and public layout facts (label names, axis range). It never sees the scene geometry or the answer. It works the answer out again by counting colours, connected blobs, bar heights, the needle angle and so on. A scene is kept only if **every variant** of it passes.
- **The check itself is tested.** [vtf/mutate.py](vtf/mutate.py) corrupts 280 seeded scenes so the picture no longer matches its label (element added or removed, paths swapped, needle moved, bars reordered). The checker caught **280 of 280**. Log: [logs/mutation_test.log](logs/mutation_test.log).
- **No hidden hints in the files.** During checking, look-alike elements carry a one-step colour tag so the checker can tell them apart. Shipped images are flattened to one ink colour first, and a test confirms it, so a model cannot read the answer from colour values.
- **Ambiguity filters.** Lines stay 44 px apart unless they cross. Paths may only come close where they actually cross. A winning bar must lead by a set margin.
- **Guessing is measured.** Each model answers every base question with no image attached. The report shows accuracy with the image, without it, and the chance rate.
- **Exact grading.** No AI judge. Models end with `ANSWER: <value>`; counts and labels are matched exactly, gauge readings within a stated tolerance. Unparseable replies are reported separately from wrong ones. Failed API calls are retried, never counted as wrong.
- **Reproducible.** One seed fixes everything. The manifest stores a SHA-256 per image; the same command gives the same dataset fingerprint. Each saved reply is tied to the hash of the exact image it answered.

The committed dataset (seed 2026) has 810 items from 225 base scenes. All 810 passed the pixel check; 3 candidate scenes were rejected during generation. See [dataset/verification.json](dataset/verification.json).

Design decisions, assumptions, manual fixes and limitations are written up in [docs/TECHNICAL.md](docs/TECHNICAL.md). Background research is in [docs/RESEARCH.md](docs/RESEARCH.md).

## Meaningful variation

1. **Seven families** covering counting, comparing, estimating, tracing, and memory versus seeing.
2. **Difficulty levels** that change what the picture demands (more items, smaller margins, fewer cues), not just how it looks.
3. **Answer-preserving variants** of every scene: restyled (colours, stroke width), reworded question, and mirrored where left and right do not matter. The report shows how often a model's verdict flips between them.
4. **Controls.** In the familiar-layout family, level 1 is the usual object and levels 2 and 3 change it, so the report can tell counting from recall.
5. **Fresh items on demand.** The breaking-point search draws new scenes from its own seed stream, so nothing depends on a fixed set that could be memorised.

## Run it

Python 3.12 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
sh run_all.sh
```

With no arguments this is a dry run with built-in simulated models: it needs no API key, takes about six minutes on a laptop, and writes to `demo_out/` so the committed results are untouched. It runs the tests, the mutation test, builds and verifies the dataset, evaluates, searches for breaking points and writes the report.

Or with Docker:

```bash
docker build -t breakpoint . && docker run --rm breakpoint
```

To test real models, copy `.env.example` to `.env`, add a key, and name the models as `provider:model-id`:

```bash
sh run_all.sh gemini:gemini-3.8-flash
```

Step by step:

```bash
python -m unittest discover -s tests                         # 67 tests
python -m vtf.mutate                                         # mutation test of the pixel checker
python -m vtf.dataset --seed 2026 --levels 6 --per-level 5   # writes dataset/
python -m vtf.evaluate --models gemini:<model-id> --limit 1  # cheap smoke run first
python -m vtf.evaluate --models gemini:<model-id>            # full run; resumes if interrupted
python -m vtf.adaptive --models gemini:<model-id>            # breaking-point search
python -m vtf.report                                         # writes report/
```

A full run is 1,035 calls per model (810 with the image, 225 without). The breaking-point search adds roughly 300 to 500 more, depending on how far the model climbs. Adapters for Anthropic, OpenAI and OpenRouter are included but have not been run against live APIs.

## What is in the repository

| Path | Contents |
|---|---|
| `dataset/manifest.jsonl`, `dataset/images/` | Every item: question, answer, level, seed, scene parameters, image hash |
| `dataset/verification.json` | Pixel-check agreement, rejected candidates, answer spread, fingerprint |
| `runs/<model>/responses.jsonl` | Every raw model reply with the parsed answer and verdict |
| `runs/<model>/adaptive.json` | Breaking point per family with every reply along the climb |
| `report/` | Scorecard (`index.html`, `REPORT.md`), `results.csv`, charts, sample images, failure cases |
| `logs/` | Unit test, mutation test, dataset build, evaluation and search logs |
| `vtf/` | `families` (generators), `verify` (pixel checker), `mutate`, `dataset`, `grading`, `models`, `evaluate`, `adaptive`, `report` |
| `tests/` | Grading, generation, determinism, sabotage and end-to-end tests |

`mock:*` models are offline stand-ins used by the tests and the dry run. They are handed the answer and are not vision models. None of the committed results come from them.

## Limitations

- Results describe clean synthetic graphics, not photographs or scans.
- Five scenes per family and level (15 for the familiar-layout family) show a difficulty curve but cannot separate two close models. Read the intervals. Raise `--per-level` for tighter ones.
- The breaking-point search uses 8 items per level, so it is a coarse estimate; per-level counts are shown beside it.
- Models from one vendor were tested, with default settings.
- No human audit of the images has been done. The margin filters and the mutation test stand in for it, and do not replace it.
- The pixel checker shares the renderer's colour table and layout constants. It catches pictures that do not match their labels; it is not an independent vision system.
- The Dockerfile has not been built on the development machine. The script it runs has been tested end to end.

## Tools and models used

Built with Claude Code (Claude Fable 5.2) for research, code and review. Models under test: `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-4-hydrogen` through the Gemini API. Libraries: Pillow, NumPy, Matplotlib. No third-party datasets or benchmark code are included.

MIT licence.

## Live demo

The demo at https://breakpoint-vision.vercel.app runs the same generator, checker and grader as the benchmark. Without a key, a visitor can replay the recorded breaking-point run behind the scorecard (`public/recorded.json`, written by `python -m vtf.recorded`; the images are redrawn from the recorded seed), generate a fresh verified image, corrupt it and watch the checker catch the mismatch. With a key, a visitor can ask a model with and without the image, and climb the difficulty ladder to find a model's breaking point, for one model or two side by side. Any vision model can be tested with the visitor's own key: Gemini, OpenAI, Anthropic, OpenRouter, or any OpenAI-compatible endpoint.

Run it locally with `python dev_server.py` and open http://localhost:8000. The demo needs only `requirements.txt`. Two optional environment variables set the per-visitor hourly limits: `REQUESTS_PER_HOUR` (default 3000, every request) and `ASKS_PER_HOUR` (default 600, model calls).

How it is built:

- `public/` is a static page with no third-party scripts. `api/index.py` is one serverless function. No image, question, key or reply is stored: every image is rebuilt from task, level and seed.
- `vtf/providers.py` holds each provider's request and reply format, shared by the benchmark and the demo. Adding a provider is one class and one entry.
- `vtf/web/` is the API: request handling (`app.py`), the outbound HTTPS client (`transport.py`), rate limits (`limits.py`), settings (`config.py`) and items (`items.py`). `tests/test_web.py` covers it, including a local TLS server for the network code.

Security:

- A visitor's key is held in the browser tab's memory, sent over HTTPS for one call, and never stored, logged or echoed; it is removed from any error text.
- The server holds no API key of its own. Every model call uses the key the visitor typed, so there is no shared key to steal or run up, and generating and checking images needs no key at all. Per-visitor hourly limits apply to every request.
- Custom endpoints must be public HTTPS on port 443. The server connects to the address it checked, verifies the certificate, follows no redirects, and enforces a 20-second deadline.
- Usage analytics are anonymous and optional. With `POSTHOG_KEY` set, the page reports a fixed list of events (page opened, image generated, model asked, ladder run) to this server, which forwards them to PostHog. An event carries a random per-page-load id, short labels (task, level, provider, model name, result) and the country and city the hosting platform reports: never a key, an image, a question, a reply or an address. No third-party script runs in the browser.
- A strict Content-Security-Policy, refusal of cross-site requests, and validation of every input field.

Known limits of the demo: rate limits are held in memory per server instance, so they slow abuse rather than cap it; visitors are identified by the address Vercel reports; a custom endpoint lets the server send one constrained POST to a public HTTPS host of the visitor's choice; a live run with 4 images per level is a coarser estimate than the scorecard's 8.
