"""Part B: tabular Q-Learning from an ordered, offline episode dataset."""

import random


class QLearningAgent:
    def __init__(self, states, actions, gamma: float = 0.9, alpha: float = 0.5,
                 epsilon: float = 0.3, epsilon_decay: float = 0.995,
                 epsilon_min: float = 0.05, seed=None):
        self.states = list(states)
        self.actions = list(actions)
        self.gamma = float(gamma)
        self.alpha = float(alpha)
        self.epsilon = float(epsilon)
        self.epsilon_decay = float(epsilon_decay)
        self.epsilon_min = float(epsilon_min)
        self._rng = random.Random(seed)
        if not self.states or not self.actions:
            raise ValueError("states and actions must be nonempty")
        if not 0 < self.alpha <= 1:
            raise ValueError("alpha must be in (0, 1]")
        self._q = {(state, action): 0.0
                   for state in self.states for action in self.actions}

    def learn(self, episodes: list, mode: str = "fixed"):
        """Replay the supplied transitions in order; mode does not affect replay."""
        for episode in episodes:
            for state, action, reward, next_state, done in episode:
                self.update(state, action, reward, next_state, done)

    def update(self, state, action, reward, next_state, done: bool):
        future = 0.0 if done else self.gamma * max(
            self._q[next_state, next_action] for next_action in self.actions
        )
        key = (state, action)
        target = float(reward) + future
        self._q[key] = (1.0 - self.alpha) * self._q[key] + self.alpha * target

    def get_q_value(self, state, action) -> float:
        return float(self._q[state, action])

    def get_policy(self, state):
        # max() preserves the first action in the supplied order on a tie.
        return max(self.actions, key=lambda action: self._q[state, action])

    def select_action(self, state):
        """Choose an action for the optional online epsilon-greedy experiment."""
        if self._rng.random() < self.epsilon:
            return self._rng.choice(self.actions)
        return self.get_policy(state)

    def decay_exploration(self):
        """Apply one episode of epsilon decay for the online experiment."""
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)
