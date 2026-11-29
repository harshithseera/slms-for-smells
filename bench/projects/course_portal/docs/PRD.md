# Product Requirements Document: University Course Portal

## 1. Overview
A Python package (`portal`) for a university course portal. It manages students and courses,
enrols students, defines many kinds of weighted assessments per course (quizzes, exams, labs,
essays, projects, presentations, peer reviews, participation, ...), records scores, computes
course grades and produces transcripts with a GPA. Everything is in memory; no UI, network
or database.

## 2. Goals
- Compute course grades predictably from weighted assessment scores.
- Never over-enrol a course or double-enrol a student.
- Produce a readable transcript per student.

## 3. Constraints
- Python 3.12, standard library only.
- Percentages and GPAs are floats rounded to 2 decimals.

## 4. Functional requirements

### 4.1 Errors (`portal/errors.py`)
`PortalError` is the base class of `UnknownEntity`, `CourseFull`, `InvalidWeight` and `IncompleteGrades`.

### 4.2 Assessments (`portal/assessments.py`)
Every assessment has a `name`, a `weight` (percent of the course grade) and a `max_score`.
A non-positive weight or max_score raises `ValueError`. `score(raw)` converts a raw score to a
percentage `raw / max_score * 100` rounded to 2 decimals; `raw` below 0 or above `max_score`
raises `ValueError`. Kinds: `quiz`, `exam`, `timed_exam`, `proctored_exam`, `final_exam`, `lab`,
`essay`, `project`, `presentation`, `peer_review`, `participation`. All kinds score as above,
except `participation`: a percentage of 80 or more counts as `100.0`.
`make_assessment(kind, name, weight, max_score)`; an unknown kind raises `ValueError`.

### 4.3 Courses and enrolments (`portal/records.py`)
- **StudentRecord** (dataclass): `student_id`, `name`, `email`, `program`, `year`, `advisor`.
- **Enrolment** (dataclass): `student_id`, `code`, `scores` (dict assessment name -> raw score).
- **Course(code, title, credits, capacity)**: `add_assessment` rejects a duplicate assessment
  name with `PortalError` and a total weight above 100 with `InvalidWeight`; `total_weight()`;
  `enrol(student_id)` raises `PortalError` if already enrolled and `CourseFull` when
  `capacity` enrolments exist.

### 4.4 Grading (`portal/grading.py`)
Letter bands on the percentage: >= 90 `A`, >= 80 `B`, >= 70 `C`, >= 60 `D`, otherwise `F`.
Grade points: A 4.0, B 3.0, C 2.0, D 1.0, F 0.0. The course percentage is the sum of
`assessment.score(raw) * weight` divided by 100, rounded to 2 decimals. It requires the course's
weights to total exactly 100 (otherwise `InvalidWeight`) and a score for every assessment
(otherwise `IncompleteGrades`).

### 4.5 Transcripts (`portal/transcripts.py`)
Only courses whose percentage can be computed appear, sorted by course code. GPA = credit-weighted
mean of grade points over those courses, rounded to 2 decimals; `0.0` when there are none.
Text format, lines joined with `"\n"`, no trailing newline:
```
Transcript: <student_id> <name>
<code> <title> <credits> <percent with 2 decimals> <letter>     (one per course)
GPA: <gpa with 2 decimals>
```

### 4.6 Facade (`portal/service.py`)
`CoursePortal()`:
- `add_student(student_id, name, email, program, year, advisor)`; `add_course(code, title, credits, capacity)`;
  a duplicate id or code raises `ValueError`.
- `add_assessment(code, kind, name, weight, max_score)`: unknown course -> `UnknownEntity`;
  other rules as in 4.2 and 4.3.
- `enrol(student_id, code)`: unknown student or course -> `UnknownEntity`; other rules as in 4.3.
- `record_score(student_id, code, assessment, raw)`: not enrolled, or unknown assessment ->
  `UnknownEntity`; invalid `raw` -> `ValueError`. Recording again overwrites.
- `course_result(student_id, code)` -> `(percent, letter)`; not enrolled -> `UnknownEntity`;
  rules in 4.4.
- `gpa(student_id)` -> float and `transcript(student_id)` -> str as in 4.5; unknown student ->
  `UnknownEntity`.

## 5. Non-functional requirements
- No global mutable state.
- Adding a new assessment kind must not require changing grading code.

## Public API
`portal.service`, `CoursePortal`, `portal.errors`, `PortalError`, `UnknownEntity`, `CourseFull`,
`InvalidWeight`, `IncompleteGrades`.
