from wiederholen.school.tutoring.ability import estimate_ability


def test_without_results_the_ability_is_in_the_middle() -> None:
    assert estimate_ability([], 0.5, 4.5) == 2.5


def test_right_answers_raise_the_ability() -> None:
    right = estimate_ability([(2.0, True)] * 10, 0.5, 4.5)
    wrong = estimate_ability([(2.0, False)] * 10, 0.5, 4.5)

    assert wrong < 2.5 < right


def test_the_ability_stays_in_the_range() -> None:
    assert estimate_ability([(4.0, True)] * 200, 0.5, 4.5) <= 4.5
    assert estimate_ability([(1.0, False)] * 200, 0.5, 4.5) >= 0.5


def test_right_answers_on_harder_exercises_raise_the_ability_more() -> None:
    easy = estimate_ability([(1.0, True), (1.0, False)] * 10, 0.5, 4.5)
    hard = estimate_ability([(3.0, True), (3.0, False)] * 10, 0.5, 4.5)

    assert hard > easy
