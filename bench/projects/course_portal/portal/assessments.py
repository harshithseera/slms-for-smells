class Assessment:
    def __init__(self, name, weight, max_score):
        if max_score <= 0:
            raise ValueError("max_score must be positive")
        if weight <= 0:
            raise ValueError("weight must be positive")
        self.name = name
        self.weight = weight
        self.max_score = max_score

    def score(self, raw):
        if raw < 0 or raw > self.max_score:
            raise ValueError("score out of range")
        return round(raw / self.max_score * 100, 2)


class Quiz(Assessment):
    pass


class Exam(Assessment):
    pass


class TimedExam(Exam):
    pass


class ProctoredExam(TimedExam):
    pass


class FinalExam(ProctoredExam):
    pass


class Lab(Assessment):
    pass


class Essay(Assessment):
    pass


class Project(Assessment):
    pass


class Presentation(Assessment):
    pass


class PeerReview(Assessment):
    pass


class Participation(Assessment):
    def score(self, raw):
        pct = super().score(raw)
        return 100.0 if pct >= 80 else pct


KINDS = {
    "quiz": Quiz, "exam": Exam, "timed_exam": TimedExam, "proctored_exam": ProctoredExam,
    "final_exam": FinalExam, "lab": Lab, "essay": Essay, "project": Project,
    "presentation": Presentation, "peer_review": PeerReview, "participation": Participation,
}


def make_assessment(kind, name, weight, max_score):
    if kind not in KINDS:
        raise ValueError(f"unknown assessment kind: {kind}")
    return KINDS[kind](name, weight, max_score)
