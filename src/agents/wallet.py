"""Цифровой кошелёк агента и микроплатежи в колонне."""

from __future__ import annotations


class WalletModule:
    def __init__(self, initial_balance: float = 100.0) -> None:
        self.balance = initial_balance
        self.total_earned = 0.0
        self.total_spent = 0.0

    def credit(self, amount: float) -> None:
        self.balance += amount
        self.total_earned += amount

    def debit(self, amount: float) -> bool:
        if self.balance < amount:
            return False
        self.balance -= amount
        self.total_spent += amount
        return True

    def execute_platoon_microtransaction(
        self, follower_wallet: WalletModule, leader_wallet: WalletModule, amount: float
    ) -> bool:
        """TAIL платит HEAD за аэродинамическую экономию."""
        if follower_wallet.debit(amount):
            leader_wallet.credit(amount)
            return True
        return False
