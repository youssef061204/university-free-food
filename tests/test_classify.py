import pytest

from freefood.classify import classify, looks_on_campus


@pytest.mark.parametrize("title,text", [
    ("Free pizza at the JDUC", ""),
    ("Exam study break", "Snacks and coffee will be provided!"),
    ("Welcome back BBQ", "Burgers are free for all students, first 50 people"),
    ("Community Soup Lunch", "Join us at QUIC"),
    ("Info session", "Lunch provided. RSVP required."),
    ("Career night", "Light refreshments will be served"),
    ("Holiday social", "Complimentary hot chocolate and cookies"),
    ("Free Timbits", "outside Stauffer"),
    ("Club social", "Hospitality Services will be providing the meal"),
    ("Wrap, Craft and Celebrate!", "Enjoy some delicious hot chocolate and a holiday movie"),
    ("Free Student Dinner", "free, buffet-style dinner during the exam period"),
])
def test_detects_free_food(title, text):
    v = classify(title, text)
    assert v.kind == "free_food", v


@pytest.mark.parametrize("title,text", [
    ("Gluten-free baking tips", "our favourite gluten-free cookies recipe"),
    ("Annual Food Drive", "Donate non-perishable food to the food bank"),
    ("Potluck night", "Bring a snack to share!"),
    ("Free workshop: resume writing", "Feel free to bring your laptop"),
    ("Bake sale fundraiser", "Cookies $2 each"),
    ("Chess club", "All welcome"),
    ("Now hiring line cook", "free staff meals"),
    ("Free admission to the gallery", "Visit the Agnes this weekend"),
    ("Queen's Employee Holiday Reception 2026",
     "The annual holiday gathering for Queen's staff and faculty. Hospitality Services will be providing the meal"),
    ("Drop-in Advising with the ISAs", "Talk to an advisor about study permits"),
    ("Research Ethics Education Nexus", "Free and open to all. No registration is required."),
])
def test_rejects_non_free_food(title, text):
    assert classify(title, text).kind != "free_food"


@pytest.mark.parametrize("title,text", [
    ("Wing night", "50% off wings with student ID every Thursday"),
    ("BOGO burritos", "Buy one get one burritos this week"),
    ("Lunch special", "Shawarma plate for just $9.99 with student card"),
])
def test_detects_deals(title, text):
    assert classify(title, text).kind == "deal"


def test_reasons_and_foods_are_reported():
    v = classify("Free pizza and donuts", "while supplies last")
    assert "pizza" in v.foods and "donuts" in v.foods
    assert any("free" in r for r in v.reasons)


def test_on_campus():
    assert looks_on_campus("Goodes Hall room 108")
    assert looks_on_campus("JDUC")
    assert not looks_on_campus("Princess St, downtown")
