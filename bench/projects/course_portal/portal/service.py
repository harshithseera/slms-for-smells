from portal.assessments import make_assessment
from portal.errors import UnknownEntity
from portal.grading import GradeCalculator, GradeScale
from portal.records import Course, StudentRecord
from portal.transcripts import TranscriptBuilder


class CoursePortal:
    def __init__(self):
        self.students = {}
        self.courses = {}
        self.calculator = GradeCalculator(GradeScale())
        self.builder = TranscriptBuilder(self.calculator)

    def _student(self, student_id):
        if student_id not in self.students:
            raise UnknownEntity(student_id)
        return self.students[student_id]

    def _course(self, code):
        if code not in self.courses:
            raise UnknownEntity(code)
        return self.courses[code]

    def add_student(self, student_id, name, email, program, year, advisor):
        if student_id in self.students:
            raise ValueError("duplicate student")
        self.students[student_id] = (StudentRecord(student_id, name, email, program, year, advisor), [])

    def add_course(self, code, title, credits, capacity):
        if code in self.courses:
            raise ValueError("duplicate course")
        self.courses[code] = Course(code, title, credits, capacity)

    def add_assessment(self, code, kind, name, weight, max_score):
        self._course(code).add_assessment(make_assessment(kind, name, weight, max_score))

    def enrol(self, student_id, code):
        self._student(student_id)
        self.students[student_id][1].append(self._course(code).enrol(student_id))

    def _enrolment(self, student_id, code):
        self._student(student_id)
        for e in self.students[student_id][1]:
            if e.code == code:
                return e
        raise UnknownEntity(f"{student_id} not enrolled in {code}")

    def record_score(self, student_id, code, assessment, raw):
        e = self._enrolment(student_id, code)
        match = [a for a in self._course(code).assessments if a.name == assessment]
        if not match:
            raise UnknownEntity(assessment)
        match[0].score(raw)
        e.scores[assessment] = raw

    def course_result(self, student_id, code):
        e = self._enrolment(student_id, code)
        p = self.calculator.course_percent(self._course(code), e)
        return p, self.calculator.scale.letter(p)

    def gpa(self, student_id):
        return self.builder.gpa(self._rows(student_id))

    def transcript(self, student_id):
        return self.builder.render(self._student(student_id)[0], self._rows(student_id))

    def _rows(self, student_id):
        self._student(student_id)
        return self.builder.entries(self.courses, self.students[student_id][1])
