"""Reproduce the Part A, Part B, and online exploration experiments.

Run from the directory containing both glucose_env.py and assignment3/:
    python assignment3/main.py
"""

import argparse
from html import escape
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from glucose_env import GlucoseEnv, collect_random_episodes  # noqa: E402
from model_based import ModelBasedAgent  # noqa: E402
from q_learning import QLearningAgent  # noqa: E402


STATES = [f"B{i}" for i in range(1, 10)]
EPISODE_COUNTS = (500, 1000, 2000)
TRAIN_SEED = 2026
EVAL_SEED = 10000
EVAL_EPISODES = 500
ONLINE_EPISODES = 800
ONLINE_SEEDS = 5
ROLLING_WINDOW = 50


def evaluate(agent, n_episodes=EVAL_EPISODES, seed=EVAL_SEED):
    total_return = 0.0
    b3_steps = 0
    total_steps = 0
    b1_terminations = 0
    for index in range(n_episodes):
        env = GlucoseEnv(seed=seed + index)
        state = env.reset()
        done = False
        while not done:
            action = agent.get_policy(state)
            next_state, reward, done, _info = env.step(action)
            total_return += reward
            total_steps += 1
            b3_steps += next_state == "B3"
            b1_terminations += done and next_state == "B1"
            state = next_state
    return {
        "mean_return": total_return / n_episodes,
        "b3_fraction": b3_steps / total_steps,
        "b1_termination_rate": b1_terminations / n_episodes,
        "steps": total_steps,
    }


def write_visit_chart(agent, path):
    """Create a dependency-free SVG histogram of all 36 (state, action) counts."""
    pairs = [(s, a) for s in agent.states for a in agent.actions]
    counts = [agent.visit_counts[pair] for pair in pairs]
    width, height = 1280, 560
    left, top, bottom = 72, 65, 110
    plot_width, plot_height = width - left - 25, height - top - bottom
    maximum = max(counts) or 1
    slot = plot_width / len(pairs)
    bar_width = slot * 0.72
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="72" y="34" font-family="Arial" font-size="23" font-weight="bold">Part A: state-action visit counts (2000 episodes)</text>',
    ]
    for fraction in (0, 0.25, 0.5, 0.75, 1):
        y = top + plot_height * (1 - fraction)
        pieces.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_width:.1f}" y2="{y:.1f}" stroke="#d8e0e7"/>')
        pieces.append(f'<text x="{left - 8}" y="{y + 5:.1f}" text-anchor="end" font-family="Arial" font-size="12">{round(maximum * fraction)}</text>')
    for i, ((state, action), count) in enumerate(zip(pairs, counts)):
        x = left + i * slot + (slot - bar_width) / 2
        bar_height = plot_height * count / maximum
        y = top + plot_height - bar_height
        color = "#d9783d" if state == "B1" else "#2f78ad"
        pieces.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" height="{bar_height:.1f}" fill="{color}"/>')
        pieces.append(f'<text x="{x + bar_width / 2:.1f}" y="{height - bottom + 17}" text-anchor="middle" font-family="Arial" font-size="10">{escape(action)}</text>')
        if i % len(agent.actions) == 0:
            group_center = left + (i + len(agent.actions) / 2) * slot
            pieces.append(f'<text x="{group_center:.1f}" y="{height - 52}" text-anchor="middle" font-family="Arial" font-size="13" font-weight="bold">{escape(state)}</text>')
    pieces.append('<text x="72" y="545" font-family="Arial" font-size="12" fill="#555">Orange: B1 (severe hypoglycemia). The highest states may have few or no visits.</text>')
    pieces.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(pieces), encoding="utf-8")


def online_learning_curve(actions, mode, seed, n_episodes=ONLINE_EPISODES):
    """Return undiscounted training returns from one online Q-Learning run."""
    agent = QLearningAgent(states=STATES, actions=actions, gamma=0.9,
                           alpha=0.5, epsilon=0.3, epsilon_decay=0.995,
                           epsilon_min=0.05, seed=seed)
    returns = []
    for episode in range(n_episodes):
        env = GlucoseEnv(seed=20000 + seed * 1000 + episode)
        state = env.reset()
        done = False
        episode_return = 0.0
        while not done:
            action = agent.select_action(state)
            next_state, reward, done, _info = env.step(action)
            agent.update(state, action, reward, next_state, done)
            episode_return += reward
            state = next_state
        returns.append(episode_return)
        if mode == "decay":
            agent.decay_exploration()
    return returns


def rolling_mean(values, window=ROLLING_WINDOW):
    result = []
    total = 0.0
    for index, value in enumerate(values):
        total += value
        if index >= window:
            total -= values[index - window]
        result.append(total / window if index >= window - 1 else None)
    return result


def write_online_chart(curves, path):
    """Create a dependency-free SVG of the five-seed online learning curves."""
    width, height = 1040, 560
    left, right, top, bottom = 82, 35, 74, 70
    plot_width = width - left - right
    plot_height = height - top - bottom
    all_values = [value for curve in curves.values() for value in curve if value is not None]
    low, high = min(all_values), max(all_values)
    padding = max(5.0, (high - low) * 0.1)
    low -= padding
    high += padding

    def point(episode, value):
        x = left + (episode - 1) / (ONLINE_EPISODES - 1) * plot_width
        y = top + (high - value) / (high - low) * plot_height
        return f"{x:.1f},{y:.1f}"

    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="82" y="34" font-family="Arial" font-size="22" font-weight="bold">Online Q-Learning: exploration schedules</text>',
        '<text x="82" y="54" font-family="Arial" font-size="13" fill="#555">Mean 50-episode rolling training return across 5 seeds</text>',
    ]
    for fraction in (0, 0.25, 0.5, 0.75, 1):
        y = top + plot_height * (1 - fraction)
        label = low + (high - low) * fraction
        pieces.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_width}" y2="{y:.1f}" stroke="#d8e0e7"/>')
        pieces.append(f'<text x="{left - 10}" y="{y + 5:.1f}" text-anchor="end" font-family="Arial" font-size="12">{label:.0f}</text>')
    for episode in (1, 200, 400, 600, 800):
        x = left + (episode - 1) / (ONLINE_EPISODES - 1) * plot_width
        pieces.append(f'<text x="{x:.1f}" y="{height - bottom + 24}" text-anchor="middle" font-family="Arial" font-size="12">{episode}</text>')
    for mode, color in (("fixed", "#2f78ad"), ("decay", "#d9783d")):
        points = " ".join(point(index + 1, value)
                          for index, value in enumerate(curves[mode]) if value is not None)
        pieces.append(f'<polyline fill="none" stroke="{color}" stroke-width="3" points="{points}"/>')
    pieces.extend([
        '<text x="520" y="540" text-anchor="middle" font-family="Arial" font-size="13">Training episode</text>',
        '<text x="752" y="91" font-family="Arial" font-size="13" fill="#2f78ad">Fixed epsilon = 0.3</text>',
        '<text x="752" y="110" font-family="Arial" font-size="13" fill="#d9783d">Decay 0.3 to 0.05</text>',
        '</svg>',
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(pieces), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-seed", type=int, default=TRAIN_SEED)
    parser.add_argument("--eval-seed", type=int, default=EVAL_SEED)
    args = parser.parse_args()

    actions = list(GlucoseEnv().actions)
    episodes = collect_random_episodes(n_episodes=max(EPISODE_COUNTS), seed=args.train_seed)
    results = {}
    for amount in EPISODE_COUNTS:
        agent = ModelBasedAgent(states=STATES, actions=actions, gamma=0.9)
        agent.learn_model(episodes[:amount])
        agent.run_value_iteration()
        results[amount] = (agent, evaluate(agent, seed=args.eval_seed))

    full_agent, _ = results[max(EPISODE_COUNTS)]
    write_visit_chart(full_agent, Path(__file__).parent / "figures" / "part_a_visits.svg")

    print("Ablation (same 500 evaluation seeds for every row):")
    print("episodes,mean_return,b3_fraction,b1_termination_rate,value_iterations")
    for amount, (agent, metrics) in results.items():
        print(f"{amount},{metrics['mean_return']:.4f},{metrics['b3_fraction']:.4f},{metrics['b1_termination_rate']:.4f},{agent.iterations}")
    print("\nAblation policies and one sparse model estimate:")
    print("episodes,policy_B2_to_B9,reward_B9_w,prob_B9_to_B9_given_w")
    for amount, (agent, _metrics) in results.items():
        policy = " ".join(agent.get_policy(s) for s in agent.states[1:])
        print(f"{amount},{policy},{agent.get_reward('B9', 'w'):.4f},{agent.get_transition('B9', 'w')['B9']:.4f}")
    print("\nFull-data policy and values:")
    print("state,policy,value,visits")
    for state in full_agent.states:
        visits = sum(full_agent.visit_counts[state, a] for a in full_agent.actions)
        print(f"{state},{full_agent.get_policy(state)},{full_agent.get_value(state):.4f},{visits}")
    print("\nB4 action values:")
    for action in full_agent.actions:
        print(f"{action},{full_agent._action_value('B4', action, full_agent._values):.4f}")
    print("\nSparse state-action pairs:")
    for (state, action), count in sorted(full_agent.visit_counts.items(), key=lambda item: item[1])[:8]:
        print(f"{state},{action},{count}")

    q_agent = QLearningAgent(states=STATES, actions=actions, gamma=0.9, alpha=0.5)
    q_agent.learn(episodes, mode="fixed")
    q_metrics = evaluate(q_agent, seed=args.eval_seed)
    print("\nOffline Q-Learning table and policy:")
    print("state," + ",".join(actions) + ",policy")
    for state in STATES:
        values = ",".join(f"{q_agent.get_q_value(state, action):.4f}" for action in actions)
        print(f"{state},{values},{q_agent.get_policy(state)}")
    agreements = sum(full_agent.get_policy(s) == q_agent.get_policy(s) for s in STATES[1:])
    print("\nOffline comparison:")
    print(f"agreement_B2_to_B9,{agreements}/8,{agreements / 8:.4f}")
    for label, metrics in (("model_based", results[2000][1]), ("q_learning", q_metrics)):
        print(f"{label},{metrics['mean_return']:.4f},{metrics['b3_fraction']:.4f},{metrics['b1_termination_rate']:.4f}")

    supplemental = collect_random_episodes(n_episodes=2000, seed=2027)
    supplemental_model = ModelBasedAgent(states=STATES, actions=actions, gamma=0.9)
    supplemental_model.learn_model(supplemental)
    supplemental_model.run_value_iteration()
    supplemental_q = QLearningAgent(states=STATES, actions=actions, gamma=0.9, alpha=0.5)
    supplemental_q.learn(supplemental)
    print("\nSupplemental seed 2027, same 2000-episode budget:")
    print("state,model_policy,q_policy,q_i1,q_i2")
    print(f"B4,{supplemental_model.get_policy('B4')},{supplemental_q.get_policy('B4')},"
          f"{supplemental_q.get_q_value('B4', 'i1'):.4f},"
          f"{supplemental_q.get_q_value('B4', 'i2'):.4f}")

    online_by_mode = {
        mode: [online_learning_curve(actions, mode, seed) for seed in range(ONLINE_SEEDS)]
        for mode in ("fixed", "decay")
    }
    smoothed = {
        mode: [rolling_mean(run) for run in runs]
        for mode, runs in online_by_mode.items()
    }
    curves = {
        mode: [None] * (ROLLING_WINDOW - 1) + [
            sum(run[i] for run in runs) / ONLINE_SEEDS
            for i in range(ROLLING_WINDOW - 1, ONLINE_EPISODES)
        ]
        for mode, runs in smoothed.items()
    }
    write_online_chart(curves, Path(__file__).parent / "figures" / "part_b_online_exploration.svg")
    print("\nOnline training, mean rolling return across five seeds:")
    print("episode,fixed_epsilon,decaying_epsilon")
    for episode in (100, 200, 400, 600, 800):
        print(f"{episode},{curves['fixed'][episode - 1]:.4f},{curves['decay'][episode - 1]:.4f}")


if __name__ == "__main__":
    main()
