from dataclasses import dataclass, field

from portal.assessments import Assessment
from portal.errors import CourseFull, InvalidWeight, PortalError


@dataclass
class StudentRecord:
    student_id: str
    name: str
    email: str
    program: str
    year: int
    advisor: str


@dataclass
class Enrolment:
    student_id: str
    code: str
    scores: dict = field(default_factory=dict)


class Course:
    def __init__(self, code, title, credits, capacity):
        self.code = code
        self.title = title
        self.credits = credits
        self.capacity = capacity
        self.assessments = []
        self.enrolments = []

    def add_assessment(self, assessment: Assessment):
        if any(a.name == assessment.name for a in self.assessments):
            raise PortalError("duplicate assessment name")
        if self.total_weight() + assessment.weight > 100:
            raise InvalidWeight("weights exceed 100")
        self.assessments.append(assessment)

    def total_weight(self):
        return sum(a.weight for a in self.assessments)

    def enrol(self, student_id):
        if any(e.student_id == student_id for e in self.enrolments):
            raise PortalError("already enrolled")
        if len(self.enrolments) >= self.capacity:
            raise CourseFull(self.code)
        enrolment = Enrolment(student_id, self.code)
        self.enrolments.append(enrolment)
        return enrolment
