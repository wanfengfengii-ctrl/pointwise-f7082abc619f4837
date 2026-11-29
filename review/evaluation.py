from dataclasses import asdict, dataclass

from project import Problem


@dataclass(frozen=True)
class QuestionResult:
    question: str
    answer: str
    correct: bool

    def to_dict(self):
        return asdict(self)


def normalize_answers(rubric, answers):
    if not isinstance(answers, (list, tuple)):
        raise Problem(422, '作答须为逐题选项对')
    choices = {}
    candidates = {question.question: {code for code, _ in question.options} for question in rubric}
    for pair in answers:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise Problem(422, '作答须为逐题选项对')
        question, code = pair
        if (not isinstance(question, str) or not isinstance(code, str) or
                question in choices or question not in candidates or code not in candidates[question]):
            raise Problem(422, '作答含重复题、题外题或无效选项码')
        choices[question] = code
    if choices.keys() != candidates.keys():
        raise Problem(422, '每道题须恰答一次')
    return tuple((question.question, choices[question.question]) for question in rubric)


def evaluate_answers(rubric, answers):
    ordered = normalize_answers(rubric, answers)
    return tuple(QuestionResult(question, answer, answer in rule.accepted)
                 for rule, (question, answer) in zip(rubric, ordered))
