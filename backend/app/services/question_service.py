"""Builds discovery questions by checking ClientNeeds against a fixed checklist.

No AI here on purpose: the checklist is simple rules, so it's instant, free, and always predictable.
"""

from app.schemas.brief import ClientNeeds
from app.schemas.question import ClarifyingQuestion


# ---------------------------------------------------------------------------
# build_clarifying_questions
# How it works:
#   1. Looks at each checklist topic: budget, deadline, target users,
#      core features, integrations, success metrics.
#   2. If the extracted needs are missing that topic, it adds a question for it.
#   3. Success metrics are never part of ClientNeeds, so that question is always asked.
#   4. Returns the list (it can be short if the brief was already very complete).
#   Each question's `id` is the topic name, so answers can be matched back to it later.
# ---------------------------------------------------------------------------
def build_clarifying_questions(needs: ClientNeeds):
    questions = []

    if needs.budget is None:
        questions.append(ClarifyingQuestion(
            id="budget",
            question="What budget range do you have in mind for this project?",
            why_it_matters="Budget decides how many features fit in the first version and how polished they can be.",
        ))

    if needs.deadline is None:
        questions.append(ClarifyingQuestion(
            id="deadline",
            question="Is there a date you need this live by, or an event it has to be ready for?",
            why_it_matters="The deadline shapes the timeline and what has to be in the first release.",
        ))

    # `len(x) == 0` is how you check for an empty list (like arr.length === 0)
    if len(needs.target_users) == 0:
        questions.append(ClarifyingQuestion(
            id="target_users",
            question="Who will use this day to day? For example customers, staff, admins.",
            why_it_matters="Each type of user needs its own screens and permissions, which changes the effort.",
        ))

    if len(needs.must_have_features) == 0:
        questions.append(ClarifyingQuestion(
            id="core_features",
            question="What are the 3-5 things the product absolutely must do on day one?",
            why_it_matters="We can only estimate hours once we know the core features.",
        ))

    if len(needs.integrations) == 0:
        questions.append(ClarifyingQuestion(
            id="integrations",
            question="Does this need to connect to any tools you already use? For example payments, calendars, email, CRM.",
            why_it_matters="Integrations with outside services often add significant time and risk.",
        ))

    questions.append(ClarifyingQuestion(
        id="success_metrics",
        question="How will you measure whether this project is a success after launch?",
        why_it_matters="Clear success metrics tell us which features to prioritise and polish first.",
    ))

    return questions
