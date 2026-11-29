# Architecture Design

File tree:
```bash
├── portal
│   ├── __init__.py
│   ├── errors.py
│   ├── assessments.py
│   ├── records.py
│   ├── grading.py
│   ├── transcripts.py
│   └── service.py
```

Layering (a module only imports modules listed before it):
`errors` -> `assessments` -> `records` -> `grading` -> `transcripts` -> `service`.

`errors.py`: `PortalError` and its subclasses `UnknownEntity`, `CourseFull`, `InvalidWeight`, `IncompleteGrades`.

`assessments.py`: `Assessment(name, weight, max_score)` with `score(raw)` and one subclass per assessment kind (see the class diagram); `make_assessment(kind, name, weight, max_score)`.

`records.py`: `StudentRecord` and `Enrolment` (dataclasses); `Course(code, title, credits, capacity)`.

`grading.py`: `GradeScale`, `GradeCalculator(scale)`.

`transcripts.py`: `TranscriptBuilder(calculator)`.

`service.py`: `CoursePortal()`, the facade used by clients.

Usage example:
```python
from portal.service import CoursePortal

p = CoursePortal()
p.add_student("s1", "Ada", "ada@uni.edu", "CS", 2, "Dr Lee")
p.add_course("CS101", "Intro", 4, 30)
p.add_assessment("CS101", "quiz", "Q1", 40, 20)
p.add_assessment("CS101", "final_exam", "Final", 60, 100)
p.enrol("s1", "CS101")
p.record_score("s1", "CS101", "Q1", 18)
p.record_score("s1", "CS101", "Final", 80)
print(p.course_result("s1", "CS101"))   # (84.0, 'B')
```
