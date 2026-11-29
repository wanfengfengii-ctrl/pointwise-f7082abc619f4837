from dataclasses import dataclass

from project import Problem, fields, identifier, members, text


@dataclass(frozen=True)
class FrozenQuestion:
    question: str
    prompt: str
    options: tuple
    accepted: frozenset

    def to_dict(self):
        return {'question': self.question, 'prompt': self.prompt,
                'options': [{'code': code, 'label': label} for code, label in self.options],
                'accepted': sorted(self.accepted)}


def validate_option_set(options, accepted):
    ordered = []
    codes = set()
    for option in members(options, '候选选项'):
        fields(option, 'code label', '候选选项')
        code = identifier(option['code'], '选项码')
        label = text(option['label'], '选项文字', 160)
        if code in codes:
            raise Problem(422, '同题候选码重复')
        ordered.append((code, label))
        codes.add(code)
    accepted_codes = frozenset(identifier(code, '可接受码') for code in members(accepted, '可接受选项'))
    if not accepted_codes <= codes:
        raise Problem(422, '可接受码须属于候选表')
    return tuple(ordered), accepted_codes


def freeze_rubric(questions):
    frozen = []
    seen = set()
    for entry in members(questions, '照片判读题'):
        fields(entry, 'question prompt options accepted', '判读题')
        question = identifier(entry['question'], '题号')
        if question in seen:
            raise Problem(422, '同片题号重复')
        prompt = text(entry['prompt'], '题目', 400)
        options, accepted = validate_option_set(entry['options'], entry['accepted'])
        frozen.append(FrozenQuestion(question, prompt, options, accepted))
        seen.add(question)
    return tuple(frozen)
