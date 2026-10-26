"""Part A: learn a tabular model from episodes, then plan with value iteration."""

from collections import defaultdict


class ModelBasedAgent:
    def __init__(self, states, actions, gamma: float = 0.9, seed=None):
        self.states = list(states)
        self.actions = list(actions)
        self.gamma = float(gamma)
        self.seed = seed
        if not self.states or not self.actions:
            raise ValueError("states and actions must be nonempty")
        self.visit_counts = {(s, a): 0 for s in self.states for a in self.actions}
        self._transitions = {}
        self._rewards = {}
        self._values = {s: 0.0 for s in self.states}
        self.iterations = 0
        self._set_unvisited_defaults()

    def _set_unvisited_defaults(self):
        uniform = 1.0 / len(self.states)
        for state in self.states:
            for action in self.actions:
                self._transitions[state, action] = {
                    next_state: uniform for next_state in self.states
                }
                self._rewards[state, action] = 0.0

    def learn_model(self, episodes: list):
        """Estimate P(s'|s,a) and mean R(s,a) from the supplied transitions."""
        next_counts = defaultdict(int)
        reward_sums = defaultdict(float)
        self.visit_counts = {(s, a): 0 for s in self.states for a in self.actions}
        self._set_unvisited_defaults()

        for episode in episodes:
            for state, action, reward, next_state, _done in episode:
                key = (state, action)
                self.visit_counts[key] += 1
                next_counts[state, action, next_state] += 1
                reward_sums[key] += reward

        for state in self.states:
            for action in self.actions:
                key = (state, action)
                count = self.visit_counts[key]
                if count:
                    self._transitions[key] = {
                        next_state: next_counts[state, action, next_state] / count
                        for next_state in self.states
                    }
                    self._rewards[key] = reward_sums[key] / count

        self._values = {s: 0.0 for s in self.states}
        self.iterations = 0

    def _action_value(self, state, action, values):
        distribution = self._transitions[state, action]
        expected_next_value = sum(
            probability * values[next_state]
            for next_state, probability in distribution.items()
            # Entering B1 ends the episode, so there is no next decision.
            # A time-limit done in the dataset does not make its state terminal.
            if next_state != "B1"
        )
        return self._rewards[state, action] + self.gamma * expected_next_value

    def run_value_iteration(self, theta: float = 1e-4, max_iterations: int = 1000):
        """Apply synchronous Bellman optimality backups to the learned model."""
        if theta <= 0 or max_iterations < 0:
            raise ValueError("theta must be positive and max_iterations nonnegative")
        values = {state: 0.0 for state in self.states}
        self.iterations = 0
        for iteration in range(max_iterations):
            updated = {
                state: max(
                    self._action_value(state, action, values)
                    for action in self.actions
                )
                for state in self.states
            }
            delta = max(abs(updated[s] - values[s]) for s in self.states)
            values = updated
            self.iterations = iteration + 1
            if delta < theta:
                break
        self._values = values

    def get_transition(self, state, action) -> dict:
        return dict(self._transitions[state, action])

    def get_reward(self, state, action) -> float:
        return float(self._rewards[state, action])

    def get_value(self, state) -> float:
        return float(self._values[state])

    def get_policy(self, state):
        # max() keeps the first action in the supplied order when values tie.
        return max(
            self.actions,
            key=lambda action: self._action_value(state, action, self._values),
        )
