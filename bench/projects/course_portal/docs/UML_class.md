# UML class

```mermaid
classDiagram
    class PortalError {
    }
    class UnknownEntity {
    }
    class CourseFull {
    }
    class InvalidWeight {
    }
    class IncompleteGrades {
    }
    PortalError <|-- UnknownEntity
    PortalError <|-- CourseFull
    PortalError <|-- InvalidWeight
    PortalError <|-- IncompleteGrades

    class Assessment {
        +name str
        +weight float
        +max_score float
        +score(raw float) float
    }
    class Quiz {
    }
    class Exam {
    }
    class TimedExam {
    }
    class ProctoredExam {
    }
    class FinalExam {
    }
    class Lab {
    }
    class Essay {
    }
    class Project {
    }
    class Presentation {
    }
    class PeerReview {
    }
    class Participation {
        +score(raw float) float
    }
    Assessment <|-- Quiz
    Assessment <|-- Exam
    Exam <|-- TimedExam
    TimedExam <|-- ProctoredExam
    ProctoredExam <|-- FinalExam
    Assessment <|-- Lab
    Assessment <|-- Essay
    Assessment <|-- Project
    Assessment <|-- Presentation
    Assessment <|-- PeerReview
    Assessment <|-- Participation

    class StudentRecord {
        +student_id str
        +name str
        +email str
        +program str
        +year int
        +advisor str
    }
    class Enrolment {
        +student_id str
        +code str
        +scores dict
    }
    class Course {
        +code str
        +title str
        +credits int
        +capacity int
        +assessments list
        +enrolments list
        +add_assessment(assessment Assessment)
        +total_weight() float
        +enrol(student_id str) Enrolment
    }
    class GradeScale {
        +letter(percent float) str
        +points(letter str) float
    }
    class GradeCalculator {
        +scale GradeScale
        +course_percent(course Course, enrolment Enrolment) float
        +course_letter(course Course, enrolment Enrolment) str
    }
    class TranscriptBuilder {
        +calculator GradeCalculator
        +entries(courses dict, enrolments list) list
        +gpa(rows list) float
        +render(student StudentRecord, rows list) str
    }
    class CoursePortal {
        +students dict
        +courses dict
        +add_student(student_id str, name str, email str, program str, year int, advisor str)
        +add_course(code str, title str, credits int, capacity int)
        +add_assessment(code str, kind str, name str, weight float, max_score float)
        +enrol(student_id str, code str)
        +record_score(student_id str, code str, assessment str, raw float)
        +course_result(student_id str, code str) tuple
        +gpa(student_id str) float
        +transcript(student_id str) str
    }

    Course o-- Assessment
    Course o-- Enrolment
    GradeCalculator --> GradeScale
    GradeCalculator ..> Course
    GradeCalculator ..> Enrolment
    TranscriptBuilder --> GradeCalculator
    TranscriptBuilder ..> StudentRecord
    CoursePortal o-- StudentRecord
    CoursePortal o-- Course
    CoursePortal --> GradeCalculator
    CoursePortal --> TranscriptBuilder
```
