from dataclasses import dataclass

from course.manifest import expected_items
from course.sameframe import guard_for, parse_time, utcnow


@dataclass(frozen=True)
class Completeness:
    received: int
    missing: tuple
    pending: tuple = ()
    closed_unsubmitted: tuple = ()

    @property
    def complete(self):
        return not self.missing and not self.pending

    def to_dict(self):
        return {'received': self.received, 'complete': self.complete,
                'missing': [assignment.to_dict() for assignment in self.missing],
                'pending': [assignment.to_dict() for assignment in self.pending],
                'closed_unsubmitted': [assignment.to_dict() for assignment in self.closed_unsubmitted]}


def _revealed_frames(manifest, receipts):
    """Frames whose demonstration was already shown -- proof the guard closed."""
    by_key = {(assignment.role, assignment.packet_id, assignment.item): assignment
              for assignment in expected_items(manifest)}
    revealed = set()
    for receipt in receipts:
        if receipt.role != 'demo':
            continue
        assignment = by_key.get(('demo', receipt.packet_id, receipt.item))
        if assignment is not None:
            revealed.add((assignment.participant, assignment.photo_id))
    return revealed


def reconcile_receipts(manifest, receipts, reports=(), when=None):
    """Classify every expected item from what the desk actually holds.

    * a receipt covers its item;
    * a guarded review item whose closure report says "not submitted" is closed-unsubmitted;
    * a guarded review item whose answer is not yet in hand is pending (待核) once there is
      evidence its first submission closed -- a reveal for the same frame or a dealt closure
      report -- so a legitimately late answer can still be reconciled;
    * everything else is missing.
    """
    when = when or utcnow()
    covered = {(receipt.role, receipt.packet_id, receipt.item) for receipt in receipts}
    reports_by_item = {(report['packet_id'], report['item']): report for report in reports}
    revealed = _revealed_frames(manifest, receipts)
    missing = []
    pending = []
    closed = []
    for assignment in expected_items(manifest):
        if assignment.key in covered:
            continue
        guard = guard_for(manifest.guards, assignment.participant, assignment.photo_id)
        if assignment.role != 'review' or guard is None:
            missing.append(assignment)
            continue
        report = reports_by_item.get((assignment.packet_id, assignment.item))
        if report is not None and not report['submitted']:
            closed.append(assignment)
            continue
        if report is not None and report['submitted']:
            pending.append(assignment)
            continue
        if guard.key in revealed:
            pending.append(assignment)
            continue
        if guard.closes_at is not None and parse_time(guard.closes_at) <= when:
            pending.append(assignment)
            continue
        missing.append(assignment)
    received = sum(1 for assignment in expected_items(manifest) if assignment.key in covered)
    return Completeness(received, tuple(missing), tuple(pending), tuple(closed))
