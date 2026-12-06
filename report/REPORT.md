# Breakpoint: scorecard

## Overall

Every item counts once, all tasks together. The tasks differ a lot, so read this next to the per-task table below, not instead of it.

| Model | Correct with the picture | Correct with no picture |
|---|---|---|
| gemini:gemini-3.5-flash-lite | **55.6% (450 of 810)** | 8.9% (20 of 225) |
| gemini:gemini-3.8-flash | **82.2% (666 of 810)** | 10.2% (23 of 225) |
| gemini:gemini-4-hydrogen | **96.5% (782 of 810)** | 8.9% (20 of 225) |

## Results by model and task

| Model | Task | Items graded | Accuracy (95% interval) | No image | Chance | Gain from seeing | Scenes with every variant right | Scenes with the same verdict on every variant | Unparseable |
|---|---|---|---|---|---|---|---|---|---|
| gemini:gemini-3.5-flash-lite | Count overlapping circles | 120 | 12% (4%–20%) | 7% | 33% | +5 pts | 3% | 77% | 0% |
| gemini:gemini-3.5-flash-lite | Count line crossings | 120 | 67% (55%–79%) | 7% | 13% | +60 pts | 47% | 53% | 0% |
| gemini:gemini-3.5-flash-lite | Count grid rows and columns | 120 | 56% (38%–72%) | 0% | 11% | +56 pts | 50% | 87% | 0% |
| gemini:gemini-3.5-flash-lite | Compare bars in a chart | 90 | 100% (100%–100%) | 3% | 13% | +97 pts | 100% | 100% | 0% |
| gemini:gemini-3.5-flash-lite | Read an analogue gauge | 90 | 13% (4%–23%) | 0% | 6% | +13 pts | 3% | 80% | 0% |
| gemini:gemini-3.5-flash-lite | Follow a tangled path | 90 | 59% (44%–72%) | 10% | 27% | +49 pts | 40% | 67% | 0% |
| gemini:gemini-3.5-flash-lite | Familiar layout, one thing changed | 180 | 74% (61%–87%) | 27% | 21% | +48 pts | 73% | 98% | 0% |
| gemini:gemini-3.8-flash | Count overlapping circles | 120 | 54% (42%–68%) | 0% | 33% | +54 pts | 23% | 40% | 0% |
| gemini:gemini-3.8-flash | Count line crossings | 120 | 100% (100%–100%) | 7% | 13% | +93 pts | 100% | 100% | 0% |
| gemini:gemini-3.8-flash | Count grid rows and columns | 120 | 58% (43%–72%) | 7% | 11% | +52 pts | 47% | 67% | 0% |
| gemini:gemini-3.8-flash | Compare bars in a chart | 90 | 100% (100%–100%) | 3% | 13% | +97 pts | 100% | 100% | 0% |
| gemini:gemini-3.8-flash | Read an analogue gauge | 90 | 80% (68%–90%) | 0% | 6% | +80 pts | 70% | 80% | 0% |
| gemini:gemini-3.8-flash | Follow a tangled path | 90 | 84% (71%–97%) | 23% | 27% | +61 pts | 83% | 97% | 0% |
| gemini:gemini-3.8-flash | Familiar layout, one thing changed | 180 | 96% (92%–99%) | 24% | 21% | +72 pts | 91% | 91% | 0% |
| gemini:gemini-4-hydrogen | Count overlapping circles | 120 | 88% (76%–97%) | 3% | 33% | +84 pts | 83% | 90% | 0% |
| gemini:gemini-4-hydrogen | Count line crossings | 120 | 100% (100%–100%) | 7% | 13% | +93 pts | 100% | 100% | 0% |
| gemini:gemini-4-hydrogen | Count grid rows and columns | 120 | 100% (100%–100%) | 0% | 11% | +100 pts | 100% | 100% | 0% |
| gemini:gemini-4-hydrogen | Compare bars in a chart | 90 | 100% (100%–100%) | 3% | 13% | +97 pts | 100% | 100% | 0% |
| gemini:gemini-4-hydrogen | Read an analogue gauge | 90 | 89% (79%–97%) | 0% | 6% | +89 pts | 80% | 87% | 0% |
| gemini:gemini-4-hydrogen | Follow a tangled path | 90 | 97% (90%–100%) | 17% | 27% | +80 pts | 97% | 100% | 0% |
| gemini:gemini-4-hydrogen | Familiar layout, one thing changed | 180 | 100% (100%–100%) | 24% | 21% | +76 pts | 100% | 100% | 0% |

## Breaking point (adaptive search)

Each model climbs the difficulty ladder on freshly generated items, 8 per level. A level is passed at 60% correct and at least 25 points above chance. The climb stops after two failed levels in a row. With 8 items per level this is a coarse estimate.

| Model | Task | Highest level passed | Correct answers per level climbed |
|---|---|---|---|
| gemini:gemini-3.5-flash-lite | Count overlapping circles | level 0 of 12 | L1: 1/8  L2: 1/8 |
| gemini:gemini-3.5-flash-lite | Count line crossings | level 3 of 10 | L1: 7/8  L2: 7/8  L3: 5/8  L4: 3/8  L5: 4/8 |
| gemini:gemini-3.5-flash-lite | Count grid rows and columns | level 2 of 12 | L1: 8/8  L2: 8/8  L3: 4/8  L4: 0/8 |
| gemini:gemini-3.5-flash-lite | Compare bars in a chart | level 12 of 12 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 6/8  L9: 6/8  L10: 7/8  L11: 5/8  L12: 6/8 |
| gemini:gemini-3.5-flash-lite | Read an analogue gauge | level 2 of 6 | L1: 4/8  L2: 6/8  L3: 1/8  L4: 3/8 |
| gemini:gemini-3.5-flash-lite | Follow a tangled path | level 3 of 8 | L1: 7/8  L2: 7/8  L3: 6/8  L4: 3/8  L5: 2/8 |
| gemini:gemini-3.5-flash-lite | Familiar layout, one thing changed | level 3 of 3 (never failed) | L1: 8/8  L2: 6/8  L3: 7/8 |
| gemini:gemini-3.8-flash | Count overlapping circles | level 2 of 12 | L1: 6/8  L2: 7/8  L3: 4/8  L4: 2/8 |
| gemini:gemini-3.8-flash | Count line crossings | level 10 of 10 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 7/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 7/8  L9: 8/8  L10: 8/8 |
| gemini:gemini-3.8-flash | Count grid rows and columns | level 3 of 12 | L1: 8/8  L2: 8/8  L3: 5/8  L4: 2/8  L5: 3/8 |
| gemini:gemini-3.8-flash | Compare bars in a chart | level 12 of 12 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 8/8  L9: 8/8  L10: 8/8  L11: 8/8  L12: 8/8 |
| gemini:gemini-3.8-flash | Read an analogue gauge | level 5 of 6 | L1: 8/8  L2: 8/8  L3: 6/8  L4: 8/8  L5: 7/8  L6: 3/8 |
| gemini:gemini-3.8-flash | Follow a tangled path | level 7 of 8 | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 6/8  L6: 2/8  L7: 4/6  L8: 2/6 |
| gemini:gemini-3.8-flash | Familiar layout, one thing changed | level 3 of 3 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8 |
| gemini:gemini-4-hydrogen | Count overlapping circles | level 5 of 12 | L1: 8/8  L2: 8/8  L3: 7/8  L4: 7/8  L5: 5/8  L6: 4/8  L7: 1/8 |
| gemini:gemini-4-hydrogen | Count line crossings | level 10 of 10 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 8/8  L9: 8/8  L10: 8/8 |
| gemini:gemini-4-hydrogen | Count grid rows and columns | level 12 of 12 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 8/8  L9: 8/8  L10: 8/8  L11: 8/8  L12: 8/8 |
| gemini:gemini-4-hydrogen | Compare bars in a chart | level 12 of 12 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 8/8  L7: 8/8  L8: 8/8  L9: 8/8  L10: 8/8  L11: 8/8  L12: 8/8 |
| gemini:gemini-4-hydrogen | Read an analogue gauge | level 6 of 6 (never failed) | L1: 5/8  L2: 8/8  L3: 7/8  L4: 8/8  L5: 8/8  L6: 8/8 |
| gemini:gemini-4-hydrogen | Follow a tangled path | level 8 of 8 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8  L4: 8/8  L5: 8/8  L6: 7/8  L7: 7/8  L8: 6/8 |
| gemini:gemini-4-hydrogen | Familiar layout, one thing changed | level 3 of 3 (never failed) | L1: 8/8  L2: 8/8  L3: 8/8 |

## Gauge reading: how strict is the scoring?

| Model | Strict (within 1 to 1.5% of the scale) | Lenient (within 5% of the scale) |
|---|---|---|
| gemini:gemini-3.5-flash-lite | 13% of 90 | 60% of 90 |
| gemini:gemini-3.8-flash | 80% of 90 | 100% of 90 |
| gemini:gemini-4-hydrogen | 89% of 90 | 100% of 90 |

## Memory versus seeing

Familiar objects drawn with one thing changed: a chessboard with 9 columns, a star with 6 points, a clock with 13 marks. A model that answers from memory gives the usual value instead of counting.

| Model | Usual layout (control) | Changed layout | Wrong answers that gave the usual value |
|---|---|---|---|
| gemini:gemini-3.5-flash-lite | 100% of 60 | 62% of 120 | 36 of 46 |
| gemini:gemini-3.8-flash | 100% of 60 | 94% of 120 | 6 of 7 |
| gemini:gemini-4-hydrogen | 100% of 60 | 100% of 120 | no wrong answers |

![Accuracy by level](accuracy_by_level.png)

## Dataset validation

Seed 2026, 810 items, fingerprint `724cbb9feb705ac2`.

| Task | Base scenes | Items | Candidates rejected | Pixel re-check agrees | Distinct answers | Most common answer |
|---|---|---|---|---|---|---|
| Count overlapping circles | 30 | 120 | 0 | 120/120 | 13 | 13% of scenes |
| Count line crossings | 30 | 120 | 3 | 120/120 | 12 | 23% of scenes |
| Count grid rows and columns | 30 | 120 | 0 | 120/120 | 23 | 10% of scenes |
| Compare bars in a chart | 30 | 90 | 0 | 90/90 | 15 | 13% of scenes |
| Read an analogue gauge | 30 | 90 | 0 | 90/90 | 27 | 7% of scenes |
| Follow a tangled path | 30 | 90 | 0 | 90/90 | 5 | 33% of scenes |
| Familiar layout, one thing changed | 45 | 180 | 0 | 180/180 | 13 | 22% of scenes |
