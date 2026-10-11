"""基于启发式评估和 Minimax + Alpha-Beta 剪枝的五子棋 AI。"""

import time


class _SearchTimeout(Exception):
    """Abort the current iterative-deepening layer when its budget expires."""


class GomokuAI:
    FORCED_LOSS_SCORE = -1_000_000_000_000
    TERMINAL_SCORE = 1_000_000_000
    # 攻势优先：提高己方进攻棋型权重，同时保留足够的防守价值。
    ATTACK_WEIGHT = 1.45
    DEFENSE_WEIGHT = 0.80
    BOARD_ATTACK_WEIGHT = 1.25
    BOARD_DEFENSE_WEIGHT = 0.90
    BLOCKABLE_SINGLE_THREAT_DISCOUNT = 5_000
    SEARCH_TIME_FRACTION = 0.80

    def __init__(self, player_id: int, board_size: int, win_length: int):
        """
        构造函数。每局⽐赛开始时，裁判会为新的⼀局重新创建⼀个GomokuAI实例。
        :param player_id: 你在本局中的棋⾊，1 = ⿊棋（先⼿），2 = ⽩棋（后⼿）。
        :param board_size: 棋盘边⻓N（本作业中 5 ≤ N ≤ 15，但不排除其他取值）。
        :param win_length: 连珠数 K（3 ≤ K ≤ N）。
        """
        self.player_id = player_id
        self.board_size = board_size
        self.win_length = win_length
        self._line_coords = self._build_line_coords()
        self._cell_lines = {(r, c): [] for r in range(board_size)
                            for c in range(board_size)}
        for line_id, coords in enumerate(self._line_coords):
            for offset, point in enumerate(coords):
                self._cell_lines[point].append((line_id, offset))

    def get_move(self, board, last_opponent_move, time_limit):
        """按协议读取当前局面，并在时限内返回一个合法落子。"""
        # Keep the referee board untouched; descendants use make/undo moves.
        board = self._copy_board(board)
        # 仅诊断时启用 trace_enabled；正式对战不额外保存搜索明细。
        tracing = getattr(self, "trace_enabled", False)
        self.search_trace = []
        self.root_review_trace = []
        self.completed_depth = 0
        self._last_root_scores = []
        self._candidate_cache = {}
        self._move_eval_cache = {}
        self._board_eval_cache = {}
        self._line_feature_cache = {}
        total_stones = sum(value != 0 for row in board for value in row)
        self._center_weight = max(
            0.0, 1.0 - total_stones / max(1, 4 * self.board_size)
        )
        # 留出少量安全时间，避免刚好超过裁判的时限。
        # The search fraction leaves runtime and referee overhead before T.
        start_time = time.perf_counter()
        self._deadline = start_time + max(
            0.01, time_limit * self.SEARCH_TIME_FRACTION)
        review_deadline = start_time + max(
            0.01, time_limit * min(0.93, self.SEARCH_TIME_FRACTION + 0.08))
        candidates = self._generate_candidates(board)
        if not candidates:
            return (self.board_size // 2, self.board_size // 2)

        # 如果自己有一步可以立即获胜，优先选择它。
        own_wins = [move for move in candidates if self._would_win(board, move)]
        if own_wins:
            return own_wins[0]

        # 对手只有一个即时胜点时，封堵它；多个胜点时交给搜索找反制。
        opponent = 3 - self.player_id
        opponent_wins = [
            move for move in candidates
            if self._would_win_for_player(board, move, opponent)
        ]
        if len(opponent_wins) == 1:
            return opponent_wins[0]

        # 提前纳入对手可能形成的双端威胁及其应对点，但不把其他
        # 合法候选排除在根搜索之外：此时威胁尚未成为一步必胜。
        fallback_move = candidates[0]
        double_threat_defenses = set()
        self._root_forced_loss_moves = set()
        self._root_has_safe_move = False
        try:
            opponent_forks = self._find_double_ended_threats(
                board, candidates, opponent
            )
            responses, double_threat_defenses = (
                self._rank_double_ended_responses(board, opponent_forks)
            )
            if double_threat_defenses:
                # 原候选集可能没有两格外的胜点；这些点仍需进入根搜索。
                candidates = sorted(set(candidates) | set(responses))
                fallback_move = min(double_threat_defenses)
                self._root_forced_loss_moves = (
                    self._find_root_forced_loss_moves(
                        board, candidates, opponent_forks
                    )
                )
                self._root_has_safe_move = any(
                    move not in self._root_forced_loss_moves
                    for move in candidates
                )
        except _SearchTimeout:
            return fallback_move

        # 开局只有很少棋子时，优先与自己的首子形成相邻布局，
        # 避免窗口评分把分散棋子误判成有价值的远跳。
        own_count = sum(row.count(self.player_id) for row in board)
        if own_count <= 1 and total_stones <= 2:
            return max(
                candidates,
                key=lambda move: (
                    self._connection_score(board, move[0], move[1], self.player_id),
                    -abs(move[0] - self.board_size // 2)
                    -abs(move[1] - self.board_size // 2),
                ),
            )

        # 先用启发式结果作为保底答案，即使搜索时间很短也能返回合法落子。
        # 时间耗尽时先保留一个威胁应对点；时间允许时让所有候选公平比较。
        best_move = next(
            (move for move in candidates
             if move not in self._root_forced_loss_moves),
            fallback_move,
        ) if self._root_has_safe_move else fallback_move
        best_score = float("-inf")
        try:
            for move in candidates:
                self._check_time()
                if (self._root_has_safe_move
                        and move in self._root_forced_loss_moves):
                    score = self.FORCED_LOSS_SCORE
                else:
                    score = self._evaluate_move(board, move)
                if score > best_score:
                    best_score, best_move = score, move
        except _SearchTimeout:
            return best_move

        # 迭代加深：先搜索浅层，再尝试更深一层；超时就保留上一层结果。
        for depth in range(1, getattr(self, "MAX_DEPTH", 8) + 1):
            try:
                move, score = self._find_best_move(board, candidates, depth)
            except _SearchTimeout:
                break
            best_move = move
            self.completed_depth = depth
            if tracing:
                self.search_trace.append({
                    "completed_depth": depth,
                    "best_move": move,
                    "best_score": score,
                    "candidates": self._last_root_details,
                })

        # A short, bounded review of preparatory threats uses the reserved
        # budget. An incomplete review cannot alter the completed search.
        if ((tracing or getattr(self, "diagnostic_root_review", False))
                and self._last_root_scores
                and time.perf_counter() < review_deadline):
            self._deadline = review_deadline
            try:
                reviewed = self._review_root_preparations(
                    board, self._last_root_scores[:2])
            except _SearchTimeout:
                reviewed = None
            if reviewed is not None:
                self.root_review_trace = reviewed
                # The sampled risk is advisory: it is not a proven loss and
                # alpha-beta may have bounded other root candidates' scores.
        return best_move

    def _find_best_move(self, board, candidates, depth):
        """在指定深度下，用 Alpha-Beta 搜索当前最好的落子。"""
        best_move = None
        best_score = float("-inf")
        alpha = float("-inf")
        beta = float("inf")
        ordered = self._order_moves(board, candidates, self.player_id)
        if self._root_has_safe_move:
            ordered.sort(key=lambda move: move in self._root_forced_loss_moves)
        tracing = getattr(self, "trace_enabled", False)
        details = []
        scored = []

        for move in ordered:
            self._check_time()

            if move in self._root_forced_loss_moves and self._root_has_safe_move:
                score = self.FORCED_LOSS_SCORE
                reply = None
            else:
                row, col = move
                board[row][col] = self.player_id
                if tracing:
                    self._root_reply = None
                try:
                    score = self._minimax(
                        board, depth - 1,
                        float("-inf") if tracing else alpha, beta, False, move,
                        root_reply=tracing,
                    )
                finally:
                    board[row][col] = 0
                if tracing:
                    reply = self._root_reply

            if tracing:
                details.append({
                    "move": move,
                    "score": score,
                    "opponent_reply": reply,
                    "verified_forced_loss": (
                        move in self._root_forced_loss_moves
                        and self._root_has_safe_move
                    ),
                })
            scored.append((move, score))

            if score > best_score:
                best_score = score
                best_move = move
            alpha = max(alpha, best_score)

        if tracing:
            self._last_root_details = sorted(
                details, key=lambda item: item["score"], reverse=True
            )
        self._last_root_scores = sorted(scored, key=lambda item: item[1],
                                        reverse=True)
        return best_move, best_score

    def _is_preparation_move(self, board, move, player):
        """Include open or blocked K-2 builds, such as the historic (4,2)."""
        if self._creates_broken_k_minus_one_threat(board, move, player):
            return True
        return any(
            count >= max(2, self.win_length - 2) and open_ends > 0
            for count, open_ends in (
                self._line_info(board, move[0], move[1], dr, dc, player)
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1))
            )
        )

    def _review_root_preparations(self, board, top_moves):
        """Sample opponent preparation -> own response -> next threat.

        This is a soft, bounded comparison. It never labels a sampled line as
        forced loss, because quiet legal responses are not exhaustively tested.
        """
        opponent = 3 - self.player_id
        records = []
        for root_move, search_score in top_moves:
            self._check_time()
            row, col = root_move
            board[row][col] = self.player_id
            try:
                opponent_moves = self._generate_candidates(board)
                preparations = [
                    move for move in opponent_moves
                    if self._is_preparation_move(board, move, opponent)
                ]
                preparations = self._order_moves(
                    board, preparations, opponent)[:6]
                worst_residual = 0
                worst_preparation = None
                for preparation in preparations:
                    self._check_time()
                    pr, pc = preparation
                    board[pr][pc] = opponent
                    try:
                        following = self._generate_candidates(board)
                        # An immediate own win makes this preparation harmless.
                        if self._immediate_winning_moves(
                                board, following, self.player_id):
                            continue
                        next_threats = self._generate_forcing_moves(
                            board, following, opponent)
                        if not next_threats:
                            continue
                        defenses = set(next_threats)
                        defenses.update(self._order_moves(
                            board, following, self.player_id)[:2])
                        best_residual = len(next_threats)
                        for defense in sorted(defenses):
                            self._check_time()
                            dr, dc = defense
                            board[dr][dc] = self.player_id
                            try:
                                if self._would_win_for_player(
                                        board, defense, self.player_id):
                                    residual = 0
                                else:
                                    after = self._generate_candidates(board)
                                    residual = len(self._generate_forcing_moves(
                                        board, after, opponent))
                            finally:
                                board[dr][dc] = 0
                            best_residual = min(best_residual, residual)
                            if best_residual == 0:
                                break
                        if best_residual > worst_residual:
                            worst_residual = best_residual
                            worst_preparation = preparation
                    finally:
                        board[pr][pc] = 0
                records.append({"move": root_move,
                                "search_score": search_score,
                                "residual_threats": min(3, worst_residual),
                                "opponent_preparation": worst_preparation,
                                "preparations_checked": preparations})
            finally:
                board[row][col] = 0
        return records

    def _minimax(self, board, depth, alpha, beta, maximizing, last_move,
                 quiescence_depth=0, root_reply=False,
                 preparation_chain=False):
        """Minimax 搜索；alpha-beta 条件用于剪掉不可能更优的分支。"""
        self._check_time()

        last_player = self.player_id if not maximizing else 3 - self.player_id
        if last_move is not None:
            row, col = last_move
            if self._would_win_for_player(board, (row, col), last_player):
                depth_bonus = max(0, depth)
                return (self.TERMINAL_SCORE + depth_bonus
                        if last_player == self.player_id
                        else -self.TERMINAL_SCORE - depth_bonus)

        opponent = 3 - self.player_id
        player_to_move = self.player_id if maximizing else opponent
        stand_pat = None
        next_quiescence_depth = quiescence_depth
        preparation_moves = set()
        if depth <= 0:
            stand_pat = self._evaluate_board(board)
            tactical_candidates = self._generate_candidates(board)
            wins = self._immediate_winning_moves(
                board, tactical_candidates, player_to_move
            )
            # 搜索边界上已经有一步胜法时，不能让静态评分掩盖确切胜局。
            if wins:
                if root_reply:
                    self._root_reply = wins[0]
                return (self.TERMINAL_SCORE + quiescence_depth
                        if player_to_move == self.player_id
                        else -self.TERMINAL_SCORE - quiescence_depth)
            # A forced threat chain can arrive at the quiescence boundary:
            # opponent threat -> mandatory block -> a second threat with two
            # distinct winning cells. One reply cannot cover both cells.
            opponent_wins = self._immediate_winning_moves(
                board, tactical_candidates, 3 - player_to_move
            )
            if len(opponent_wins) >= 2:
                return (-self.TERMINAL_SCORE - quiescence_depth
                        if player_to_move == self.player_id
                        else self.TERMINAL_SCORE + quiescence_depth)
            if quiescence_depth >= (3 if preparation_chain else 2):
                return stand_pat
            moves, must_respond = self._generate_tactical_moves(
                board, tactical_candidates, player_to_move
            )
            # At the first search boundary, inspect a small number of quiet
            # preparations as well as already-forcing moves. This permits
            # opponent preparation -> our response -> another threat to be
            # seen without extending ordinary moves at every boundary.
            if (quiescence_depth == 0 and not must_respond
                    and player_to_move != self.player_id):
                preparations = [
                    move for move in tactical_candidates
                    if self._is_preparation_move(board, move, player_to_move)
                    and move not in moves
                ]
                preparations = self._order_moves(
                    board, preparations, player_to_move)[:2]
                preparation_moves = set(preparations)
                moves = list(dict.fromkeys(moves + preparations))
            if not moves:
                return stand_pat
            if not must_respond and len(moves) > 4:
                moves = self._order_moves(
                    board, moves, player_to_move)[:4]
            next_quiescence_depth += 1
        else:
            moves = self._generate_candidates(board)
            must_respond = False
        if not moves:
            return 0

        ordered = self._order_moves(board, moves, player_to_move)

        if maximizing:
            value = float("-inf") if must_respond or stand_pat is None else stand_pat
            alpha = max(alpha, value)
            if alpha >= beta:
                return value
            for move in ordered:
                row, col = move
                board[row][col] = self.player_id
                try:
                    child_score = self._minimax(
                        board, depth - 1, alpha, beta, False,
                        move, next_quiescence_depth,
                        preparation_chain=(preparation_chain
                                           or move in preparation_moves))
                finally:
                    board[row][col] = 0
                value = max(value, child_score)
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return value

        value = float("inf") if must_respond or stand_pat is None else stand_pat
        beta = min(beta, value)
        if alpha >= beta:
            return value
        for move in ordered:
            row, col = move
            board[row][col] = opponent
            try:
                child_score = self._minimax(
                    board, depth - 1, alpha, beta, True,
                    move, next_quiescence_depth,
                    preparation_chain=(preparation_chain
                                       or move in preparation_moves),
                )
            finally:
                board[row][col] = 0
            if child_score < value:
                value = child_score
                if root_reply:
                    self._root_reply = move
            beta = min(beta, value)
            if alpha >= beta:
                break
        return value

    def _evaluate_board(self, board):
        """用同一套棋型分类，对每条横、竖、斜线计分。"""
        board_key = self._board_key(board)
        if board_key in self._board_eval_cache:
            return self._board_eval_cache[board_key]
        own_patterns = opponent_patterns = 0
        own_wins, opponent_wins = set(), set()
        opponent = 3 - self.player_id

        for coords in self._line_coords:
            self._check_time()
            line = [board[r][c] for r, c in coords]
            score, points = self._line_features(line, self.player_id)
            own_patterns += score
            own_wins.update(coords[index] for index in points)
            score, points = self._line_features(line, opponent)
            opponent_patterns += score
            opponent_wins.update(coords[index] for index in points)
        total = (int((own_patterns + 100_000 * len(own_wins))
                     * self.BOARD_ATTACK_WEIGHT)
                 - int((opponent_patterns + 100_000 * len(opponent_wins))
                       * self.BOARD_DEFENSE_WEIGHT))

        self._board_eval_cache[board_key] = total
        return total

    def _build_line_coords(self):
        """Each row, column and diagonal appears exactly once."""
        n = self.board_size
        lines = []
        for row in range(n):
            lines.append(tuple((row, col) for col in range(n)))
        for col in range(n):
            lines.append(tuple((row, col) for row in range(n)))
        for start in range(n):
            lines.append(tuple((start + i, i) for i in range(n - start)))
            if start:
                lines.append(tuple((i, start + i) for i in range(n - start)))
        for start in range(n):
            lines.append(tuple((start + i, n - 1 - i)
                               for i in range(n - start)))
            if start:
                lines.append(tuple((i, n - 1 - start - i)
                                   for i in range(n - start)))
        return tuple(lines)

    def _score_pattern(self, count, open_ends, broken=False):
        """为局面评估和候选落点评估共用棋型分值。"""
        if count >= self.win_length:
            return self.TERMINAL_SCORE
        if count == self.win_length - 1:
            if broken:
                return 100_000
            return 200_000 if open_ends == 2 else 50_000 if open_ends == 1 else 0
        if count == max(2, self.win_length - 2):
            if broken:
                return 8_000
            return 20_000 if open_ends == 2 else 5_000 if open_ends == 1 else 0
        if count == 2:
            return 1_000 if open_ends == 2 else 200 if open_ends == 1 else 0
        if count == 1 and open_ends:
            return 10
        return 0

    def _line_features(self, line, player):
        """Return lesser pattern score and distinct one-move winning cells."""
        key = (tuple(line), player)
        cache = getattr(self, "_line_feature_cache", None)
        if cache is not None and key in cache:
            return cache[key]
        opponent = 3 - player
        total = 0
        winning_points = set()
        seen_broken = set()

        # 连续棋段只按完整棋段计分一次，并根据两端空位区分活棋、冲棋。
        index = 0
        while index < len(line):
            if line[index] != player:
                index += 1
                continue
            start = index
            while index < len(line) and line[index] == player:
                index += 1
            end = index - 1
            open_ends = int(start > 0 and line[start - 1] == 0)
            open_ends += int(index < len(line) and line[index] == 0)
            count = end - start + 1
            if count < self.win_length - 1:
                total += self._score_pattern(count, open_ends)

        # 断点棋型（如 XXX.X）不属于连续棋段，单独扫描 K 长窗口。
        for start in range(len(line) - self.win_length + 1):
            window = line[start:start + self.win_length]
            if opponent in window:
                continue
            count = window.count(player)
            if count < 2 or count >= self.win_length:
                continue
            if count == self.win_length - 1:
                winning_points.add(start + window.index(0))
                continue
            longest_run = current_run = 0
            for cell in window:
                if cell == player:
                    current_run += 1
                    longest_run = max(longest_run, current_run)
                else:
                    current_run = 0
            signature = tuple(start + offset for offset, cell
                              in enumerate(window) if cell == player)
            if longest_run < count and signature not in seen_broken:
                seen_broken.add(signature)
                total += self._score_pattern(count, 0, broken=True)
        result = (total, frozenset(winning_points))
        if cache is not None:
            cache[key] = result
        return result

    def _order_moves(self, board, moves, player_to_move):
        """从当前行棋方视角排序，优先搜索其高价值进攻/防守着法。"""
        return sorted(
            moves,
            key=lambda move: self._evaluate_move(board, move, player_to_move),
            reverse=True,
        )

    def _time_exceeded(self):
        return time.perf_counter() >= getattr(self, "_deadline", float("inf"))

    def _check_time(self):
        if self._time_exceeded():
            raise _SearchTimeout

    @staticmethod
    def _copy_board(board):
        """复制棋盘，搜索模拟不会修改裁判传入的原始 board。"""
        return [row[:] for row in board]

    def _generate_candidates(self, board):
        """只生成已有棋子附近的空位置，避免搜索整个棋盘。"""
        board_key = self._board_key(board)
        if board_key in self._candidate_cache:
            return list(self._candidate_cache[board_key])
        stones = [
            (r, c)
            for r in range(self.board_size)
            for c in range(self.board_size)
            if board[r][c] != 0
        ]

        # 小棋盘的状态空间本身不大，使用全部空位更可靠，
        # 避免邻域剪枝漏掉全局关键防守点。
        if self.board_size <= 7 or self.win_length >= self.board_size - 1:
            result = [
                (r, c)
                for r in range(self.board_size)
                for c in range(self.board_size)
                if board[r][c] == 0
            ]
            self._candidate_cache[board_key] = tuple(result)
            return result

        if not stones:
            center = self.board_size // 2
            result = [(center, center)]
            self._candidate_cache[board_key] = tuple(result)
            return result

        # 优先使用一格邻域，避免开局出现跳到远处的着法。
        candidates = self._nearby_empty_cells(board, stones, radius=1)

        # 中后期如果一格范围内候选太少，再动态扩展到两格。
        minimum_candidates = max(6, self.board_size // 2)
        if len(candidates) < minimum_candidates:
            candidates = self._nearby_empty_cells(board, stones, radius=2)
        else:
            # 一格邻域会漏掉断点 K-1 威胁的落点（例如已有棋子相隔一空，
            # 需要在距最近棋子两格处落子，形成 XXX.X）。只把能形成此类
            # 威胁的两格邻域空位补入，避免把整个扩展邻域都交给搜索。
            extended = self._nearby_empty_cells(board, stones, radius=2)
            for move in sorted(extended.difference(candidates)):
                if self._time_exceeded():
                    break
                if (self._creates_broken_k_minus_one_threat(
                        board, move, self.player_id
                    ) or self._creates_broken_k_minus_one_threat(
                        board, move, 3 - self.player_id
                    ) or self._creates_double_ended_k_minus_one_threat(
                        board, move, self.player_id
                    ) or self._creates_double_ended_k_minus_one_threat(
                        board, move, 3 - self.player_id
                    )):
                    candidates.add(move)

        result = sorted(candidates)
        self._candidate_cache[board_key] = tuple(result)
        return result

    def _nearby_empty_cells(self, board, stones, radius):
        """根据当前棋盘动态生成指定邻域内的空位。"""
        candidates = set()
        for row, col in stones:
            for dr in range(-radius, radius + 1):
                for dc in range(-radius, radius + 1):
                    r, c = row + dr, col + dc
                    if (0 <= r < self.board_size
                            and 0 <= c < self.board_size
                            and board[r][c] == 0):
                        candidates.add((r, c))
        return candidates

    def _evaluate_move(self, board, move, player_to_move=None):
        """用当前行棋方的棋型收益和防守价值评价一个候选位置。"""
        if player_to_move is None:
            player_to_move = self.player_id
        board_key = self._board_key(board)
        cache_key = (board_key, move, player_to_move)
        if cache_key in self._move_eval_cache:
            return self._move_eval_cache[cache_key]
        self._check_time()
        row, col = move
        opponent = 3 - player_to_move
        # Use the same line features as whole-board evaluation. A blocking
        # move is valued by the opponent's lost potential at this point.
        attack, single_new_win_point = self._local_move_delta(
            board, move, player_to_move, report_single_threat=True)
        if single_new_win_point:
            # A threat with just one winning cell is forcing but can be
            # neutralized by one reply; do not rank it like an open four.
            attack -= self.BLOCKABLE_SINGLE_THREAT_DISCOUNT
        defense = self._local_move_delta(board, move, opponent)
        center = self.board_size // 2
        distance = abs(row - center) + abs(col - center)
        # 中心偏好随棋局推进衰减，只作为开局和同分局面的轻量 tie-break。
        center_bonus = int(
            max(0, self.board_size - distance)
            * getattr(self, "_center_weight", 1.0)
        )
        result = (
            int(attack * self.ATTACK_WEIGHT)
            + int(defense * self.DEFENSE_WEIGHT)
            + center_bonus
        )
        self._move_eval_cache[cache_key] = result
        return result

    def _local_move_delta(self, board, move, player,
                          report_single_threat=False):
        before_score = after_score = 0
        before_wins, after_wins = set(), set()
        for line_id, offset in self._cell_lines[move]:
            coords = self._line_coords[line_id]
            line = [board[r][c] for r, c in coords]
            score, points = self._line_features(line, player)
            before_score += score
            before_wins.update(coords[index] for index in points)
            line[offset] = player
            score, points = self._line_features(line, player)
            after_score += score
            after_wins.update(coords[index] for index in points)
        delta = (after_score - before_score
                 + 100_000 * (len(after_wins) - len(before_wins)))
        if report_single_threat:
            return delta, len(before_wins) == 0 and len(after_wins) == 1
        return delta

    @staticmethod
    def _board_key(board):
        return tuple(tuple(row) for row in board)

    def _connection_score(self, board, row, col, player):
        """鼓励在己方棋子附近连续发展，避免被对手隔开的远跳。"""
        neighboring_own = 0
        neighboring_opponent = 0
        opponent = 3 - player

        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                r, c = row + dr, col + dc
                if not (0 <= r < self.board_size and 0 <= c < self.board_size):
                    continue
                if board[r][c] == player:
                    neighboring_own += 1
                elif board[r][c] == opponent:
                    neighboring_opponent += 1

        # 权重使用 K 缩放，不依赖固定五连规则。
        return (
            neighboring_own * self.win_length * 2_000
            - neighboring_opponent * self.win_length * 200
        )

    def _line_info(self, board, row, col, dr, dc, player):
        """返回某方向连续棋子数量和开放端数量。"""
        forward = self._count_direction(board, row, col, dr, dc, player)
        backward = self._count_direction(board, row, col, -dr, -dc, player)
        count = 1 + forward + backward

        front_r = row + (forward + 1) * dr
        front_c = col + (forward + 1) * dc
        back_r = row - (backward + 1) * dr
        back_c = col - (backward + 1) * dc
        open_ends = int(self._is_empty(board, front_r, front_c))
        open_ends += int(self._is_empty(board, back_r, back_c))
        return count, open_ends

    def _is_empty(self, board, row, col):
        return (
            0 <= row < self.board_size
            and 0 <= col < self.board_size
            and board[row][col] == 0
        )

    def _would_win(self, board, move):
        """模拟自己落子，判断该位置是否能形成 win_length 连子。"""
        return self._would_win_for_player(board, move, self.player_id)

    def _would_win_for_player(self, board, move, player):
        """检查空位是否能形成胜局，无需修改或复制传入棋盘。"""
        row, col = move
        directions = ((0, 1), (1, 0), (1, 1), (1, -1))
        for dr, dc in directions:
            count = 1 + self._count_direction(
                board, row, col, dr, dc, player
            ) + self._count_direction(board, row, col, -dr, -dc, player)
            if count >= self.win_length:
                return True
        return False

    def _immediate_winning_moves(self, board, candidates, player):
        """列出指定棋色当前所有的一步胜点。"""
        return [
            move for move in candidates
            if self._would_win_for_player(board, move, player)
        ]

    def _generate_tactical_moves(self, board, candidates, player_to_move):
        """边界仅延伸胜点、威胁应对和已识别的强制进攻着法。"""
        own_wins = self._immediate_winning_moves(
            board, candidates, player_to_move
        )
        if own_wins:
            return own_wins, True

        opponent_wins = self._immediate_winning_moves(
            board, candidates, 3 - player_to_move
        )
        own_forcing_moves = self._generate_forcing_moves(
            board, candidates, player_to_move
        )
        if opponent_wins:
            # 同时搜索封堵点和己方强制反击，后续层判断各分支是否能救回局面。
            return list(dict.fromkeys(opponent_wins + own_forcing_moves)), True

        opponent_forks = self._find_double_ended_threats(
            board, candidates, 3 - player_to_move
        )
        if opponent_forks:
            responses, _ = self._rank_double_ended_responses(
                board, opponent_forks
            )
            # 对手下一着可形成两个独立的即时胜点；已确认的双端
            # 叉点仍必须应对，可用己方强制反击作为替代。
            return list(dict.fromkeys(
                responses + own_forcing_moves
            )), True

        opponent_forcing_moves = self._generate_forcing_moves(
            board, candidates, 3 - player_to_move
        )
        if opponent_forcing_moves:
            # 对手尚未有一步胜点，但下一着可形成 K-1 威胁或双活三时，
            # 已识别的防守起点和己方强制进攻进入边界搜索。
            return list(dict.fromkeys(
                opponent_forcing_moves + own_forcing_moves
            )), True

        return own_forcing_moves, False

    def _creates_double_ended_k_minus_one_threat(self, board, move, player):
        """判断落子后是否形成两端均开放的 K-1 连子。"""
        return any(
            count == self.win_length - 1 and open_ends == 2
            for count, open_ends in (
                self._line_info(board, move[0], move[1], dr, dc, player)
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1))
            )
        )

    def _find_double_ended_threats(self, board, candidates, player):
        """返回能形成双端开放 K-1 的落点及其两个一步胜点。"""
        threats = {}
        for move in candidates:
            self._check_time()
            row, col = move
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                count, open_ends = self._line_info(
                    board, row, col, dr, dc, player
                )
                if count != self.win_length - 1 or open_ends != 2:
                    continue

                forward = self._count_direction(
                    board, row, col, dr, dc, player
                )
                backward = self._count_direction(
                    board, row, col, -dr, -dc, player
                )
                endpoints = {
                    (row + (forward + 1) * dr,
                     col + (forward + 1) * dc),
                    (row - (backward + 1) * dr,
                     col - (backward + 1) * dc),
                }
                endpoints = {
                    point for point in endpoints
                    if self._is_empty(board, point[0], point[1])
                }
                if len(endpoints) == 2:
                    threats.setdefault(move, set()).update(endpoints)

        return [
            (move, tuple(sorted(endpoints)))
            for move, endpoints in sorted(threats.items())
        ]

    def _rank_double_ended_responses(self, board, threats):
        """优先返回能拆除最多双端威胁的落点，避免只堵住某一条威胁。"""
        responses = set()
        for threat_move, winning_points in threats:
            responses.add(threat_move)
            responses.update(winning_points)
        if not responses:
            return [], set()

        remaining = {
            move: sum(
                move != threat_move and move not in winning_points
                for threat_move, winning_points in threats
            )
            for move in responses
        }
        minimum_remaining = min(remaining.values())
        best_responses = {
            move for move, count in remaining.items()
            if count == minimum_remaining
        }
        ordered_responses = sorted(
            responses,
            key=lambda move: (
                remaining[move],
                -self._evaluate_move(board, move),
                move,
            ),
        )
        return ordered_responses, best_responses

    def _find_root_forced_loss_moves(self, board, candidates, opponent_forks):
        """验证我方落子后，对手能否制造两个胜点且我方无立即反胜。"""
        if not opponent_forks:
            return set()

        opponent = 3 - self.player_id
        trial = self._copy_board(board)
        forced_losses = set()
        for move in candidates:
            self._check_time()
            row, col = move
            trial[row][col] = self.player_id
            live_forks = []
            for threat_move, endpoints in opponent_forks:
                self._check_time()
                tr, tc = threat_move
                if trial[tr][tc] != 0:
                    continue
                trial[tr][tc] = opponent
                winning_points = 0
                for point in endpoints:
                    pr, pc = point
                    if (trial[pr][pc] == 0 and self._would_win_for_player(
                            trial, point, opponent)):
                        winning_points += 1
                        if winning_points >= 2:
                            break
                trial[tr][tc] = 0
                if winning_points >= 2:
                    live_forks.append(threat_move)

            if live_forks:
                # 自己若能在对手制造双胜点后先连成 K 子，该分支不是必败。
                own_wins = {
                    (r, c)
                    for r in range(self.board_size)
                    for c in range(self.board_size)
                    if trial[r][c] == 0
                    and self._would_win_for_player(
                        trial, (r, c), self.player_id
                    )
                }
                if any(
                    not (own_wins - {threat_move})
                    for threat_move in live_forks
                ):
                    forced_losses.add(move)
            trial[row][col] = 0

        return forced_losses

    def _generate_forcing_moves(self, board, candidates, player):
        """列出能形成 K-1 连子威胁或双活三的候选落点。"""
        forcing_moves = []
        for move in candidates:
            self._check_time()
            creates_contiguous_k_minus_one_threat = any(
                count >= self.win_length - 1 and open_ends > 0
                for count, open_ends in (
                    self._line_info(board, move[0], move[1], dr, dc, player)
                    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1))
                )
            )
            if (creates_contiguous_k_minus_one_threat
                    or self._creates_broken_k_minus_one_threat(
                        board, move, player
                    )
                    or self._creates_double_open_three(board, move, player)):
                forcing_moves.append(move)
        return forcing_moves

    def _creates_broken_k_minus_one_threat(self, board, move, player):
        """检查落子后是否形成带一个缺口的 K-1 连威胁（如 XXX.X）。"""
        opponent = 3 - player
        row, col = move
        k = self.win_length
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            line = []
            for offset in range(1 - k, k):
                r, c = row + offset * dr, col + offset * dc
                if offset == 0:
                    line.append(player)
                elif 0 <= r < self.board_size and 0 <= c < self.board_size:
                    line.append(board[r][c])
                else:
                    line.append(opponent)
            if line.count(player) < k - 1:
                continue
            for start in range(k):
                window = line[start:start + k]
                # With K-1 stones, an interior empty cell is exactly a
                # broken threat; an empty endpoint is a continuous run.
                if (window[0] == player and window[-1] == player
                        and window.count(player) == k - 1
                        and 0 in window[1:-1]):
                    return True
        return False

    def _creates_double_open_three(self, board, move, player):
        """识别同一着同时形成两个方向活三的进攻分叉。"""
        if self.win_length < 4:
            return False
        row, col = move
        open_three_directions = 0
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            count, open_ends = self._line_info(
                board, row, col, dr, dc, player
            )
            if count == self.win_length - 2 and open_ends == 2:
                open_three_directions += 1
                if open_three_directions >= 2:
                    return True
        return False

    def _count_direction(self, board, row, col, dr, dc, player):
        """沿一个方向统计连续的指定玩家棋子数量。"""
        count = 0
        r, c = row + dr, col + dc

        while (0 <= r < self.board_size
               and 0 <= c < self.board_size
               and board[r][c] == player):
            count += 1
            r += dr
            c += dc

        return count
