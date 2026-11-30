# Benchmark Results — Interim Tabulated Summary (388 / 600 Conditions)

> **Status:** 388 of 600 conditions scored (`nim`: 300/300 across r1–r3; `vertex`: 88/300 — 81 in r1, 7 in r2, 0 in r3).
> Remaining 212 `vertex` conditions are pending judge scoring.

---

## 1. Data Coverage

| Writer | Repeat 1 | Repeat 2 | Repeat 3 | Scored | Generated |
|--------|----------|----------|----------|--------|-----------|
| **nim** (`nvidia/nemotron-3.5-lightning-30b-a3b`) | 100 | 100 | 100 | **300** | 300 |
| **vertex** (`gemini-3.5-flash-lite`) | 81 | 7 | 0 | **88** | 300 |
| **Total** | **181** | **107** | **100** | **388** | **600** |

---

## 2. Per-Condition Averages (All 388 Scored Conditions)

| Condition | N | PassRate | Judge (All) | Judge (Med+High) | PyExamine | Rules A | Rules B | LOC |
|-----------|---|----------|-------------|------------------|-----------|---------|---------|-----|
| `baseline` | 39 | 0.360 | 15.9 | 6.3 | 12.7 | 13.7 | 10.0 | 299 |
| `nudge` | 38 | 0.348 | 15.6 | 6.1 | 13.0 | 12.8 | 9.9 | 324 |
| `A` | 40 | 0.347 | 14.9 | 6.2 | 13.8 | 13.4 | 10.2 | 299 |
| `llm_dad` | 39 | 0.299 | 14.9 | 6.0 | 15.0 | 13.3 | 10.5 | 313 |
| `rules_dad` | 38 | 0.309 | 14.9 | 5.8 | 13.2 | 13.3 | 10.6 | 292 |
| `B` | 39 | 0.342 | 16.2 | 6.0 | 13.1 | 11.7 | 8.7 | 320 |
| `llm_review` | 39 | 0.371 | 16.5 | 6.2 | 13.5 | 10.5 | 9.8 | 322 |
| `rules_repair` | 37 | 0.292 | 15.9 | 6.3 | 12.9 | 10.2 | 6.2 | 326 |
| `AB` | 40 | 0.362 | 15.2 | 5.8 | 14.1 | 11.7 | 8.5 | 322 |
| `ABi` | 39 | 0.364 | 15.6 | 5.7 | 13.9 | 11.5 | 8.8 | 328 |

---

## 3. Per-Writer Breakdown

### `nim` (Nemotron 3.5 Lightning 30B-A3B, N = 300)

| Condition | N | PassRate | Judge (All) | Judge (Med+High) |
|-----------|---|----------|-------------|------------------|
| `baseline` | 30 | 0.226 | 15.6 | 6.3 |
| `nudge` | 30 | 0.242 | 15.1 | 6.1 |
| `A` | 30 | 0.259 | 14.6 | 6.2 |
| `llm_dad` | 30 | 0.179 | 14.6 | 5.8 |
| `rules_dad` | 30 | 0.234 | 14.9 | 5.9 |
| `B` | 30 | 0.231 | 15.9 | 5.9 |
| `llm_review` | 30 | 0.247 | 16.5 | 6.3 |
| `rules_repair` | 30 | 0.197 | 16.1 | 6.3 |
| `AB` | 30 | 0.218 | 15.2 | 5.7 |
| `ABi` | 30 | 0.243 | 15.3 | 5.7 |

### `vertex` (Gemini 3.5 Flash-Lite, N = 88)

| Condition | N | PassRate | Judge (All) | Judge (Med+High) |
|-----------|---|----------|-------------|------------------|
| `baseline` | 9 | 0.806 | 16.9 | 6.3 |
| `nudge` | 8 | 0.743 | 17.2 | 6.0 |
| `A` | 10 | 0.614 | 15.7 | 6.2 |
| `llm_dad` | 9 | 0.698 | 16.0 | 6.6 |
| `rules_dad` | 8 | 0.593 | 15.0 | 5.4 |
| `B` | 9 | 0.712 | 17.1 | 6.4 |
| `llm_review` | 9 | 0.784 | 16.4 | 5.9 |
| `rules_repair` | 7 | 0.699 | 14.9 | 6.6 |
| `AB` | 10 | 0.794 | 15.3 | 6.3 |
| `ABi` | 9 | 0.766 | 16.7 | 5.8 |

---

## 4. Paired Differences vs Baseline (Per-Project Means Averaged)

*Negative ΔJudge = fewer smells (better). Positive ΔPassRate = higher test pass rate (better).*

| Condition | N (writer-project pairs) | ΔJudge (All) | ΔJudge (Med+High) | ΔPassRate |
|-----------|--------------------------|--------------|-------------------|-----------|
| `nudge` | 18 | +0.02 | −0.18 | −0.009 |
| `A` | 18 | −0.54 | +0.20 | −0.098 |
| `llm_dad` | 18 | −1.08 | −0.19 | −0.080 |
| `rules_dad` | 18 | −1.09 | −0.55 | −0.080 |
| `B` | 18 | +0.24 | −0.16 | −0.045 |
| `llm_review` | 18 | +0.34 | −0.19 | +0.000 |
| `rules_repair` | 17 | +0.08 | +0.46 | −0.052 |
| `AB` | 18 | −0.46 | −0.12 | −0.010 |
| `ABi` | 17 | +0.49 | −0.18 | −0.024 |

---

## 5. Rule-Based Smell Counts

### Method B Rules (Code Smells Targeted by Repair)

| Condition | Mean B-Rules | Median B-Rules |
|-----------|--------------|----------------|
| `baseline` | 10.0 | 9.0 |
| `B` | 8.7 | 7.0 |
| `rules_repair` | 6.2 | 5.0 |
| `llm_review` | 9.8 | 9.0 |
| `AB` | 8.5 | 7.0 |
| `ABi` | 8.8 | 7.0 |

### Method A Rules (AST/Design Smells on Generated Code)

| Condition | Mean A-Rules | Median A-Rules |
|-----------|--------------|----------------|
| `baseline` | 13.7 | 12.0 |
| `nudge` | 12.8 | 12.5 |
| `A` | 13.4 | 14.0 |
| `llm_dad` | 13.3 | 13.0 |
| `rules_dad` | 13.3 | 13.0 |
| `B` | 11.7 | 11.0 |
| `llm_review` | 10.5 | 9.0 |
| `rules_repair` | 10.2 | 9.0 |
| `AB` | 11.7 | 11.5 |
| `ABi` | 11.5 | 12.0 |

---

## 6. Judge Severity Distribution & Top Smells

### Severity Distribution by Condition

| Condition | Low | Medium | High | Total |
|-----------|-----|--------|------|-------|
| `baseline` | 372 | 221 | 26 | 619 |
| `nudge` | 346 | 204 | 26 | 591 |
| `A` | 347 | 225 | 23 | 595 |
| `llm_dad` | 347 | 206 | 28 | 581 |
| `rules_dad` | 347 | 199 | 21 | 567 |
| `B` | 396 | 215 | 20 | 631 |
| `llm_review` | 402 | 219 | 23 | 644 |
| `rules_repair` | 353 | 206 | 28 | 587 |
| `AB` | 377 | 213 | 20 | 610 |
| `ABi` | 385 | 210 | 14 | 609 |

### Most Common Smells Found by Judge (All 388 Conditions)

| Rank | Smell | Count |
|------|-------|-------|
| 1 | `duplicated_logic` | 1,565 |
| 2 | `magic_numbers` | 812 |
| 3 | `primitive_obsession` | 606 |
| 4 | `data_clumps` | 520 |
| 5 | `long_method` | 507 |
| 6 | `message_chains` | 417 |
| 7 | `flag_argument` | 380 |
| 8 | `data_class` | 337 |
| 9 | `cyclic_dependency` | 308 |
| 10 | `long_parameter_list` | 273 |
| 11 | `god_class` | 145 |
| 12 | `hub_like_modularization` | 97 |
| 13 | `deep_hierarchy` | 34 |
| 14 | `wide_hierarchy` | 33 |

---

## 7. Per-Project Baseline (Both Writers)

| Project | N | Baseline PassRate | Baseline Judge Smells |
|---------|---|-------------------|-----------------------|
| `event_scheduler` | 4 | 0.898 | 15.5 |
| `particle-swarm-optimization` | 3 | 0.867 | 5.3 |
| `clinic_scheduling` | 5 | 0.484 | 20.8 |
| `fleet_dispatch` | 4 | 0.294 | 20.2 |
| `course_portal` | 4 | 0.287 | 19.5 |
| `expense_ledger` | 4 | 0.263 | 17.8 |
| `shop_orders` | 4 | 0.250 | 16.0 |
| `readtime` | 3 | 0.167 | 8.7 |
| `warehouse_ops` | 4 | 0.100 | 20.8 |
| `hone` | 4 | 0.036 | 8.5 |

---

## 8. Key Takeaways

1. **Pre-generation advice** (`A`, `llm_dad`, `rules_dad`) reduces total judge-detected smells (~0.5–1.1 fewer smells) at the expense of test pass rate (−8% to −10%).
2. **Post-generation repair** (`B`, `llm_review`, `rules_repair`) lowers rule-based smell counts (`rules_b`: 10.0 → 6.2–8.7; `rules_a`: 13.7 → 10.2–11.7), but does not reduce total judge-detected smells (+0.08 to +0.34).
3. **Stacked `AB`** retains a modest smell reduction (−0.46) with minimal correctness loss (−1.0%).
4. **`nudge`** has no meaningful effect on smells (+0.02) or pass rate (−0.009).
5. **Writer gap**: `vertex` (Gemini) passes 80.6% of baseline tests vs `nim` (Nemotron) at 22.6%, while both produce similar smell counts (16.9 vs 15.6).
