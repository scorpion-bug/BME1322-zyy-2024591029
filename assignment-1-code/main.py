"""命令行广义五子棋入口，支持人人、人机和机器对战。"""

import argparse
import importlib.util
from pathlib import Path

from gomoku_game import GomokuGame


def load_ai_class(path):
    """从文件中加载符合统一协议的 GomokuAI 类。"""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"AI 文件不存在：{path}")

    spec = importlib.util.spec_from_file_location("user_gomoku_ai", file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 AI 文件：{path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "GomokuAI"):
        raise AttributeError(f"{path} 中没有 GomokuAI 类")
    return module.GomokuAI


def read_move():
    """读取并解析人类玩家输入的坐标。"""
    while True:
        try:
            text = input("请输入行和列，例如 7 7：").strip()
            row, col = map(int, text.split())
            return row, col
        except (ValueError, EOFError):
            print("输入格式错误，请输入两个整数，例如：7 7")


def run_game(mode, board_size, win_length, time_limit,
             ai_black_path, ai_white_path, human_player):
    """按指定模式运行一局广义五子棋。"""
    game = GomokuGame(board_size, win_length)
    ai_players = {}

    if mode == "human-ai":
        ai_player = 3 - human_player
        ai_path = ai_black_path if ai_player == 1 else ai_white_path
        ai_class = load_ai_class(ai_path)
        ai_players[ai_player] = ai_class(ai_player, board_size, win_length)
    elif mode == "ai-ai":
        black_class = load_ai_class(ai_black_path)
        white_class = load_ai_class(ai_white_path)
        ai_players[1] = black_class(1, board_size, win_length)
        ai_players[2] = white_class(2, board_size, win_length)

    while True:
        game.display()
        player = game.current_player

        if player in ai_players:
            try:
                move = ai_players[player].get_move(
                    [row[:] for row in game.board],
                    game.last_move,
                    time_limit,
                )
                print(f"玩家 {player} AI 落子：{move}")
            except Exception as exc:  # noqa: BLE001
                print(f"AI 运行失败：{exc}")
                return
        else:
            move = read_move()

        try:
            won = game.make_move(*move)
        except (TypeError, ValueError):
            print("非法落子，请重新选择空位置。")
            continue

        if won:
            game.display()
            print(f"玩家 {player} 获胜！")
            return
        if game.is_draw():
            game.display()
            print("和棋！")
            return


def main():
    parser = argparse.ArgumentParser(description="命令行广义五子棋")
    parser.add_argument(
        "--mode",
        choices=("human-human", "human-ai", "ai-ai"),
        default="human-ai",
        help="对战模式：人人、人机或机机",
    )
    parser.add_argument("--board", type=int, default=15,
                        help="棋盘边长，默认 15")
    parser.add_argument("--win", type=int, default=5,
                        help="连珠数，默认 5")
    parser.add_argument("--time", type=float, default=5.0,
                        help="AI 每步时间限制，默认 5 秒")
    parser.add_argument("--human-player", type=int, choices=(1, 2), default=1,
                        help="人机模式中人类执黑(1)或白(2)")
    parser.add_argument("--ai-black", default="gomoku_ai.py",
                        help="黑棋 AI 文件")
    parser.add_argument("--ai-white", default="random_ai.py",
                        help="白棋 AI 文件")
    args = parser.parse_args()

    if args.board < 3:
        parser.error("--board 必须至少为 3")
    if not 3 <= args.win <= args.board:
        parser.error("--win 必须满足 3 <= win <= board")
    if args.time <= 0:
        parser.error("--time 必须大于 0")

    try:
        run_game(
            args.mode,
            args.board,
            args.win,
            args.time,
            args.ai_black,
            args.ai_white,
            args.human_player,
        )
    except (FileNotFoundError, ImportError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
