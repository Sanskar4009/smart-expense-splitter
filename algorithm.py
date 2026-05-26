"""
Cash Flow Minimizer Algorithm (Graph + Greedy)

Goal:
Given a set of debts (directed edges), minimize the number of transactions
needed to settle all balances.

Approach:
1) Convert directed debts into net balances per member.
2) Greedy settlement:
   - Match the biggest debtor (most negative balance) with the biggest creditor
     (most positive balance).
   - Create a transfer for the minimum remaining amount.
   - Repeat until all balances become ~0.

This produces a transaction set that settles the same net balances using
fewer (or equal) transfers compared to naive pairwise debts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Tuple


@dataclass(frozen=True)
class DebtEdge:
    """
    Represents: `from_member_id` owes `to_member_id` amount.
    """

    from_member_id: int
    to_member_id: int
    amount: float


def compute_net_balances(member_ids: Sequence[int], debts: Iterable[DebtEdge]) -> Dict[int, float]:
    """
    Compute net balance for each member.

    Convention:
    - If i owes j an amount A, then:
      balance[i] -= A (i is a net debtor)
      balance[j] += A (j is a net creditor)
    """

    balances: Dict[int, float] = {mid: 0.0 for mid in member_ids}
    for e in debts:
        balances[e.from_member_id] = balances.get(e.from_member_id, 0.0) - float(e.amount)
        balances[e.to_member_id] = balances.get(e.to_member_id, 0.0) + float(e.amount)
    return balances


def minimize_cash_flow(
    member_ids: Sequence[int],
    debts: Iterable[DebtEdge],
    *,
    epsilon: float = 1e-9,
) -> List[Tuple[int, int, float]]:
    """
    Minimize transactions using netting + greedy matching.

    Returns:
        List of optimized transfers:
            (debtor_member_id, creditor_member_id, amount)
    """

    balances = compute_net_balances(member_ids, debts)

    # Split into debtors and creditors based on net balance.
    debtors: List[Tuple[int, float]] = []    # (member_id, negative_balance)
    creditors: List[Tuple[int, float]] = []  # (member_id, positive_balance)
    for mid, bal in balances.items():
        if bal < -epsilon:
            debtors.append((mid, bal))
        elif bal > epsilon:
            creditors.append((mid, bal))

    # Sort so we always pick the biggest magnitude remaining.
    # debtors: most negative first (e.g. -500 then -200)
    debtors.sort(key=lambda x: x[1])  # ascending by negative value
    # creditors: most positive first
    creditors.sort(key=lambda x: x[1], reverse=True)

    i, j = 0, 0
    transfers: List[Tuple[int, int, float]] = []

    while i < len(debtors) and j < len(creditors):
        debtor_id, debtor_bal = debtors[i]  # debtor_bal is negative
        creditor_id, creditor_bal = creditors[j]  # positive

        debtor_remaining = -debtor_bal
        creditor_remaining = creditor_bal
        amount = min(debtor_remaining, creditor_remaining)

        if amount > epsilon:
            transfers.append((debtor_id, creditor_id, float(amount)))

        debtor_remaining -= amount
        creditor_remaining -= amount

        # Update current pointers by rewriting balances in-place.
        new_debtor_bal = -debtor_remaining
        new_creditor_bal = creditor_remaining

        if new_debtor_bal < -epsilon:
            debtors[i] = (debtor_id, new_debtor_bal)
            i += 0  # keep i
        else:
            i += 1

        if new_creditor_bal > epsilon:
            creditors[j] = (creditor_id, new_creditor_bal)
            j += 0
        else:
            j += 1

    return transfers


def format_transfers(transfers: Sequence[Tuple[int, int, float]]) -> List[dict]:
    """
    Helper for JSON responses.
    """

    out: List[dict] = []
    for debtor_id, creditor_id, amount in transfers:
        out.append(
            {
                "debtor_member_id": int(debtor_id),
                "creditor_member_id": int(creditor_id),
                "amount": round(float(amount), 2),
            }
        )
    return out


def time_space_complexity_note(n_members: int, n_debts: int) -> dict:
    """
    Not used at runtime. Kept as documentation helper.
    """

    # Time:
    # - Netting: O(n_debts)
    # - Sorting debtors/creditors: O(n_members log n_members)
    # - Greedy: each member pointer advances at most once => O(n_members)
    # Total: O(n_debts + n_members log n_members)
    #
    # Space:
    # - Balances: O(n_members)
    # - Debtors/Creditors lists: O(n_members)
    # - Output transfers: up to O(n_members)
    # Total: O(n_members)
    return {
        "time_complexity": f"O(n_debts + n_members log n_members)",
        "space_complexity": "O(n_members)",
    }

