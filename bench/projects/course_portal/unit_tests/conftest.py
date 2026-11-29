import pytest

from portal.service import CoursePortal


@pytest.fixture
def portal():
    p = CoursePortal()
    p.add_student("s1", "Ada", "ada@uni.edu", "CS", 2, "Dr Lee")
    p.add_student("s2", "Bob", "bob@uni.edu", "Math", 1, "Dr Kim")
    p.add_course("CS101", "Intro", 4, 2)
    p.add_course("MA101", "Calculus", 2, 5)
    p.add_assessment("CS101", "quiz", "Q1", 40, 20)
    p.add_assessment("CS101", "final_exam", "Final", 60, 100)
    p.add_assessment("MA101", "participation", "Part", 100, 10)
    return p
