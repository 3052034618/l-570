from datetime import date


def calculate_composite_score(
    daily_living_score: int,
    mental_status_score: int,
    mobility_score: int,
    sensory_score: int,
    social_participation_score: int,
    income_level: str,
    birth_date: date,
    disability_level: int,
) -> float:
    assessment_total = daily_living_score + mental_status_score + mobility_score + sensory_score + social_participation_score
    assessment_weight = 0.4
    assessment_component = (assessment_total / 50.0) * 100.0 * assessment_weight

    disability_map = {0: 0, 1: 30, 2: 60, 3: 100}
    disability_component = disability_map.get(disability_level, 0) * 0.35

    income_map = {"low": 100, "medium_low": 70, "medium": 40, "high": 10}
    income_component = income_map.get(income_level, 40) * 0.15

    age = (date.today() - birth_date).days / 365.25
    age_bonus = 0
    if age >= 90:
        age_bonus = 20
    elif age >= 80:
        age_bonus = 15
    elif age >= 70:
        age_bonus = 10
    elif age >= 60:
        age_bonus = 5

    priority_bonus = 0
    if disability_level >= 2 and income_level in ("low", "medium_low"):
        priority_bonus = 10

    composite_score = assessment_component + disability_component + income_component + age_bonus + priority_bonus
    return round(min(composite_score, 150.0), 2)
