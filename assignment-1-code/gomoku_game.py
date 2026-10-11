"""五子棋规则层：保存棋盘、执行落子并判断胜负。"""


class GomokuGame:
    DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))

    def __init__(self, board_size=15, win_length=5):
        if board_size < 3:
            raise ValueError("board_size must be at least 3")
        if not 3 <= win_length <= board_size:
            raise ValueError("win_length must satisfy 3 <= win_length <= board_size")
        self.board_size = board_size
        self.win_length = win_length
        self.board = [[0] * board_size for _ in range(board_size)]
        self.current_player = 1
        self.last_move = None
        self.moves = 0

    def is_valid_move(self, row, col):
        return (
            isinstance(row, int) and not isinstance(row, bool)
            and isinstance(col, int) and not isinstance(col, bool)
            and 0 <= row < self.board_size
            and 0 <= col < self.board_size
            and self.board[row][col] == 0
        )

    def make_move(self, row, col):
        if not self.is_valid_move(row, col):
            raise ValueError(f"illegal move: ({row}, {col})")
        player = self.current_player
        self.board[row][col] = player
        self.last_move = (row, col)
        self.moves += 1
        won = self.check_win(row, col, player)
        self.current_player = 3 - player
        return won

    def check_win(self, row, col, player=None):
        if player is None:
            player = self.board[row][col]
        if player == 0:
            return False
        for dr, dc in self.DIRECTIONS:
            count = 1
            count += self._count(row, col, dr, dc, player)
            count += self._count(row, col, -dr, -dc, player)
            if count >= self.win_length:
                return True
        return False

    def _count(self, row, col, dr, dc, player):
        count = 0
        r, c = row + dr, col + dc
        while (0 <= r < self.board_size
               and 0 <= c < self.board_size
               and self.board[r][c] == player):
            count += 1
            r += dr
            c += dc
        return count

    def is_draw(self):
        return self.moves == self.board_size * self.board_size

    def display(self):
        chars = {0: ".", 1: "X", 2: "O"}
        print("    " + " ".join(f"{c:2}" for c in range(self.board_size)))
        for r, row in enumerate(self.board):
            print(f"{r:2}  " + " ".join(chars[x] for x in row))
