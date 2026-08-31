# Puzzle Algorithm Documentation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a source-grounded engineering guide for detection, matching, localization, and rotation planning.

**Architecture:** One Chinese Markdown document follows the actual `run.py` data flow, pairing each stage with mathematical formulas, concrete interfaces, and source locations. A fixed-seed case and explicit simulation-to-hardware boundary make the guide actionable for future algorithm development.

**Tech Stack:** Markdown, Mermaid, LaTeX, Python, NumPy, OpenCV.

## Global Constraints

- Deliver to `docs/拼图识别与位姿规划原理.md`.
- Describe the current `plan_pieces.py` pipeline, not deprecated `match.py`.
- Distinguish image-derived values, template-derived values, and simulation truth.
- Do not modify algorithm code or JSON schemas.

---

### Task 1: Document the end-to-end algorithm

**Files:**
- Create: `docs/拼图识别与位姿规划原理.md`

**Interfaces:**
- Consumes: `run.py`, constants, geometry, cutter, scatter, detector, planner, and seed-7 JSON output.
- Produces: a developer-facing algorithm and extension guide.

- [ ] Write the coordinate-system, scene/template, and detection sections with formulas and source symbols.
- [ ] Write the pairwise cost, vertex ordering, global assignment, Kabsch/SVD, RMS, centroid, and angle sections.
- [ ] Explain the resulting move/rotate/place plan and every relevant JSON field.
- [ ] Add a seed-7 worked example, failure modes, hardware migration gaps, tuning guide, and source index.

### Task 2: Validate the document against code and runtime evidence

**Files:**
- Verify: `docs/拼图识别与位姿规划原理.md`

**Interfaces:**
- Consumes: symbols referenced by Task 1 and `output/piece_plan.json`.
- Produces: evidence that the guide matches the current repository.

- [ ] Search every referenced function name in source.
- [ ] Regenerate seed 7 in `poly` mode and compare documented values with JSON.
- [ ] Run `git diff --check` on the guide.
- [ ] Run the complete pytest suite to confirm no algorithm code was changed.
