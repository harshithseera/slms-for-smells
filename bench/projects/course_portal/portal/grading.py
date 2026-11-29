from portal.errors import IncompleteGrades, InvalidWeight

BANDS = [(90, "A", 4.0), (80, "B", 3.0), (70, "C", 2.0), (60, "D", 1.0), (0, "F", 0.0)]


class GradeScale:
    def letter(self, percent):
        return next(b[1] for b in BANDS if percent >= b[0])

    def points(self, letter):
        return next(b[2] for b in BANDS if b[1] == letter)


class GradeCalculator:
    def __init__(self, scale: GradeScale):
        self.scale = scale

    def course_percent(self, course, enrolment):
        if course.total_weight() != 100:
            raise InvalidWeight("weights must total 100")
        total = 0.0
        for a in course.assessments:
            if a.name not in enrolment.scores:
                raise IncompleteGrades(a.name)
            total += a.score(enrolment.scores[a.name]) * a.weight
        return round(total / 100, 2)

    def course_letter(self, course, enrolment):
        return self.scale.letter(self.course_percent(course, enrolment))
