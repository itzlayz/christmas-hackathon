"""жеребьевка"""

from collections import deque
from secrets import SystemRandom

from app.db.pairs import save_pairs
from app.db.types import Exclusion, GroupDocument
from app.i18n import LocalizedError


def draw_pairs(members: list[str], exclusions: list[Exclusion]) -> list[dict[str, str]]:
    if len(members) < 3:
        raise LocalizedError("err.draw_min")

    # мб перебор с рандомностью но мне кажется идеально подходит
    random = SystemRandom()
    givers = random.sample(members, len(members))

    blocked = {frozenset((e["a"], e["b"])) for e in exclusions}
    allowed = {}

    for giver in givers:
        receivers = [
            member
            for member in members
            if member != giver and frozenset((giver, member)) not in blocked
        ]

        random.shuffle(receivers)
        allowed[giver] = receivers

    assigned = {}

    for giver in givers:
        queue = deque([giver])
        previous: dict[str, tuple[str, str] | None] = {giver: None}

        # TODO: заменить bfs на ченибудь
        while queue:
            current = queue.popleft()

            for receiver in allowed[current]:
                other = assigned.get(receiver)

                if other is None:
                    break

                if other not in previous:
                    previous[other] = (current, receiver)
                    queue.append(other)
            else:
                continue

            assigned[receiver] = current

            while step := previous[current]:
                current, receiver = step
                assigned[receiver] = current

            break
        else:
            raise LocalizedError("err.draw_impossible")

    return [
        {"giver_id": giver, "receiver_id": receiver}
        for receiver, giver in assigned.items()
    ]


async def run_draw(group: GroupDocument):
    if group["status"] != "open":
        raise LocalizedError("err.draw_done")

    members, exclusions = group["members"], group["exclusions"]
    pairs = draw_pairs(members, exclusions)

    if not await save_pairs(group["_id"], members, exclusions, pairs):
        raise LocalizedError("err.draw_changed")
