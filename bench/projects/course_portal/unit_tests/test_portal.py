import pytest

from portal.errors import CourseFull, IncompleteGrades, InvalidWeight, PortalError, UnknownEntity


def test_error_hierarchy():
    for e in (UnknownEntity, CourseFull, InvalidWeight, IncompleteGrades):
        assert issubclass(e, PortalError)


def test_duplicates_rejected(portal):
    with pytest.raises(ValueError):
        portal.add_student("s1", "X", "x", "CS", 1, "Y")
    with pytest.raises(ValueError):
        portal.add_course("CS101", "X", 1, 1)


def test_add_assessment_rules(portal):
    with pytest.raises(InvalidWeight):
        portal.add_assessment("CS101", "lab", "L1", 1, 10)
    with pytest.raises(UnknownEntity):
        portal.add_assessment("NOPE", "lab", "L1", 10, 10)
    with pytest.raises(ValueError):
        portal.add_assessment("MA101", "workshop", "W", 10, 10)
    with pytest.raises(ValueError):
        portal.add_assessment("MA101", "lab", "L1", 10, 0)


def test_duplicate_assessment_name(portal):
    portal.add_course("PH101", "Physics", 3, 5)
    portal.add_assessment("PH101", "lab", "L1", 10, 10)
    with pytest.raises(PortalError):
        portal.add_assessment("PH101", "essay", "L1", 10, 10)


def test_enrol_errors(portal):
    portal.enrol("s1", "CS101")
    with pytest.raises(PortalError):
        portal.enrol("s1", "CS101")
    portal.add_student("s3", "Cy", "c", "CS", 1, "Z")
    portal.enrol("s2", "CS101")
    with pytest.raises(CourseFull):
        portal.enrol("s3", "CS101")
    with pytest.raises(UnknownEntity):
        portal.enrol("zz", "CS101")
    with pytest.raises(UnknownEntity):
        portal.enrol("s1", "zz")


def test_course_result(portal):
    portal.enrol("s1", "CS101")
    portal.record_score("s1", "CS101", "Q1", 18)
    portal.record_score("s1", "CS101", "Final", 80)
    assert portal.course_result("s1", "CS101") == (84.0, "B")


def test_overwrite_score(portal):
    portal.enrol("s1", "CS101")
    portal.record_score("s1", "CS101", "Q1", 0)
    portal.record_score("s1", "CS101", "Q1", 20)
    portal.record_score("s1", "CS101", "Final", 50)
    assert portal.course_result("s1", "CS101") == (70.0, "C")


def test_incomplete_grades(portal):
    portal.enrol("s1", "CS101")
    portal.record_score("s1", "CS101", "Q1", 10)
    with pytest.raises(IncompleteGrades):
        portal.course_result("s1", "CS101")


def test_weights_must_total_100(portal):
    portal.add_course("PH101", "Physics", 3, 5)
    portal.add_assessment("PH101", "lab", "L1", 50, 10)
    portal.enrol("s1", "PH101")
    portal.record_score("s1", "PH101", "L1", 10)
    with pytest.raises(InvalidWeight):
        portal.course_result("s1", "PH101")


def test_record_score_errors(portal):
    with pytest.raises(UnknownEntity):
        portal.record_score("s1", "CS101", "Q1", 5)
    portal.enrol("s1", "CS101")
    with pytest.raises(UnknownEntity):
        portal.record_score("s1", "CS101", "Nope", 5)
    with pytest.raises(ValueError):
        portal.record_score("s1", "CS101", "Q1", 21)
    with pytest.raises(ValueError):
        portal.record_score("s1", "CS101", "Q1", -1)


def test_participation_bonus(portal):
    portal.enrol("s1", "MA101")
    portal.record_score("s1", "MA101", "Part", 8)
    assert portal.course_result("s1", "MA101") == (100.0, "A")
    portal.record_score("s1", "MA101", "Part", 7)
    assert portal.course_result("s1", "MA101") == (70.0, "C")


@pytest.mark.parametrize("raw,letter", [(95, "A"), (80, "B"), (79.5, "C"), (60, "D"), (59, "F")])
def test_letter_bands(portal, raw, letter):
    portal.add_course("XX1", "X", 1, 5)
    portal.add_assessment("XX1", "essay", "E", 100, 100)
    portal.enrol("s1", "XX1")
    portal.record_score("s1", "XX1", "E", raw)
    assert portal.course_result("s1", "XX1")[1] == letter


def test_rounding(portal):
    portal.add_course("XX1", "X", 1, 5)
    portal.add_assessment("XX1", "project", "P", 100, 3)
    portal.enrol("s1", "XX1")
    portal.record_score("s1", "XX1", "P", 1)
    assert portal.course_result("s1", "XX1") == (33.33, "F")


def test_gpa_and_transcript(portal):
    portal.enrol("s1", "MA101")
    portal.enrol("s1", "CS101")
    portal.record_score("s1", "MA101", "Part", 9)
    portal.record_score("s1", "CS101", "Q1", 18)
    portal.record_score("s1", "CS101", "Final", 80)
    assert portal.gpa("s1") == pytest.approx(3.33)
    assert portal.transcript("s1") == (
        "Transcript: s1 Ada\nCS101 Intro 4 84.00 B\nMA101 Calculus 2 100.00 A\nGPA: 3.33"
    )


def test_transcript_skips_incomplete_courses(portal):
    portal.enrol("s1", "CS101")
    portal.record_score("s1", "CS101", "Q1", 18)
    assert portal.gpa("s1") == 0.0
    assert portal.transcript("s1") == "Transcript: s1 Ada\nGPA: 0.00"


def test_unknown_student_queries(portal):
    with pytest.raises(UnknownEntity):
        portal.transcript("zz")
    with pytest.raises(UnknownEntity):
        portal.gpa("zz")
    with pytest.raises(UnknownEntity):
        portal.course_result("s2", "CS101")
