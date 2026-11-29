# UML sequence

```mermaid
sequenceDiagram
    participant Client
    participant CP as CoursePortal
    participant C as Course
    participant GC as GradeCalculator
    participant TB as TranscriptBuilder

    Client->>CP: enrol(student_id, code)
    CP->>C: enrol(student_id)
    alt duplicate or full
        C-->>Client: raise PortalError / CourseFull
    end
    Client->>CP: record_score(student_id, code, assessment, raw)
    CP->>CP: validate raw against the assessment
    Client->>CP: course_result(student_id, code)
    CP->>GC: course_percent(course, enrolment)
    GC-->>CP: percent
    CP-->>Client: (percent, letter)
    Client->>CP: transcript(student_id)
    CP->>TB: entries(courses, enrolments)
    TB->>GC: course_percent(...) per enrolment
    CP->>TB: render(student, rows)
    TB-->>Client: text
```
