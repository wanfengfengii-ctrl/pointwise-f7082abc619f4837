from dataclasses import dataclass

from course.manifest import expected_items


@dataclass(frozen=True)
class Completeness:
    received: int
    missing: tuple

    @property
    def complete(self):
        return not self.missing

    def to_dict(self):
        return {'received': self.received, 'complete': self.complete,
                'missing': [assignment.to_dict() for assignment in self.missing]}


def list_missing_items(manifest, covered):
    covered_keys = set(covered)
    return tuple(item for item in expected_items(manifest) if item.key not in covered_keys)


def reconcile_receipts(manifest, receipts):
    covered = {(receipt.role, receipt.packet_id, receipt.item) for receipt in receipts}
    missing = list_missing_items(manifest, covered)
    return Completeness(len(expected_items(manifest)) - len(missing), missing)
