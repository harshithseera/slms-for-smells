from portal.grading import GradeCalculator


class TranscriptBuilder:
    def __init__(self, calculator: GradeCalculator):
        self.calculator = calculator

    def entries(self, courses, enrolments):
        """(course, percent, letter) for every completed course, sorted by code."""
        rows = []
        for e in enrolments:
            c = courses[e.code]
            try:
                p = self.calculator.course_percent(c, e)
            except Exception:
                continue
            rows.append((c, p, self.calculator.scale.letter(p)))
        return sorted(rows, key=lambda r: r[0].code)

    def gpa(self, rows):
        credits = sum(c.credits for c, _, _ in rows)
        if not credits:
            return 0.0
        pts = sum(self.calculator.scale.points(l) * c.credits for c, _, l in rows)
        return round(pts / credits, 2)

    def render(self, student, rows):
        lines = [f"Transcript: {student.student_id} {student.name}"]
        lines += [f"{c.code} {c.title} {c.credits} {p:.2f} {l}" for c, p, l in rows]
        lines.append(f"GPA: {self.gpa(rows):.2f}")
        return "\n".join(lines)
