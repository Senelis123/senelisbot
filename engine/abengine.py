"""Alpha-beta engine: material + piece-square evaluation, MVV-LVA ordering, quiescence,
and optionally the trained net's value blended into the leaf evaluation.

Centipawn scores, from the side to move's point of view. The net's value is [-1,1] and is
scaled by NET_CP when blended.
"""
import chess

VAL = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500,
       chess.QUEEN: 900, chess.KING: 0}
MATE = 100000
NET_CP = 400.0

# Simplified evaluation-function tables (Chess Programming Wiki), white's point of view,
# index 0 = a1. Read top-down as printed there (a8..h1) and flipped here.
PAWN = [
    0,  0,  0,  0,  0,  0,  0,  0,
   50, 50, 50, 50, 50, 50, 50, 50,
   10, 10, 20, 30, 30, 20, 10, 10,
    5,  5, 10, 25, 25, 10,  5,  5,
    0,  0,  0, 20, 20,  0,  0,  0,
    5, -5,-10,  0,  0,-10, -5,  5,
    5, 10, 10,-20,-20, 10, 10,  5,
    0,  0,  0,  0,  0,  0,  0,  0]
KNIGHT = [
  -50,-40,-30,-30,-30,-30,-40,-50,
  -40,-20,  0,  0,  0,  0,-20,-40,
  -30,  0, 10, 15, 15, 10,  0,-30,
  -30,  5, 15, 20, 20, 15,  5,-30,
  -30,  0, 15, 20, 20, 15,  0,-30,
  -30,  5, 10, 15, 15, 10,  5,-30,
  -40,-20,  0,  5,  5,  0,-20,-40,
  -50,-40,-30,-30,-30,-30,-40,-50]
BISHOP = [
  -20,-10,-10,-10,-10,-10,-10,-20,
  -10,  0,  0,  0,  0,  0,  0,-10,
  -10,  0,  5, 10, 10,  5,  0,-10,
  -10,  5,  5, 10, 10,  5,  5,-10,
  -10,  0, 10, 10, 10, 10,  0,-10,
  -10, 10, 10, 10, 10, 10, 10,-10,
  -10,  5,  0,  0,  0,  0,  5,-10,
  -20,-10,-10,-10,-10,-10,-10,-20]
ROOK = [
    0,  0,  0,  0,  0,  0,  0,  0,
    5, 10, 10, 10, 10, 10, 10,  5,
   -5,  0,  0,  0,  0,  0,  0, -5,
   -5,  0,  0,  0,  0,  0,  0, -5,
   -5,  0,  0,  0,  0,  0,  0, -5,
   -5,  0,  0,  0,  0,  0,  0, -5,
   -5,  0,  0,  0,  0,  0,  0, -5,
    0,  0,  0,  5,  5,  0,  0,  0]
QUEEN = [
  -20,-10,-10, -5, -5,-10,-10,-20,
  -10,  0,  0,  0,  0,  0,  0,-10,
  -10,  0,  5,  5,  5,  5,  0,-10,
   -5,  0,  5,  5,  5,  5,  0, -5,
    0,  0,  5,  5,  5,  5,  0, -5,
  -10,  5,  5,  5,  5,  5,  0,-10,
  -10,  0,  5,  0,  0,  0,  0,-10,
  -20,-10,-10, -5, -5,-10,-10,-20]
KING_MID = [
  -30,-40,-40,-50,-50,-40,-40,-30,
  -30,-40,-40,-50,-50,-40,-40,-30,
  -30,-40,-40,-50,-50,-40,-40,-30,
  -30,-40,-40,-50,-50,-40,-40,-30,
  -20,-30,-30,-40,-40,-30,-30,-20,
  -10,-20,-20,-20,-20,-20,-20,-10,
   20, 20,  0,  0,  0,  0, 20, 20,
   20, 30, 10,  0,  0, 10, 30, 20]
PST = {chess.PAWN: PAWN, chess.KNIGHT: KNIGHT, chess.BISHOP: BISHOP,
       chess.ROOK: ROOK, chess.QUEEN: QUEEN, chess.KING: KING_MID}


def pst_eval(board):
    """Centipawns from the side to move's point of view."""
    score = 0
    for sq, piece in board.piece_map().items():
        v = VAL[piece.piece_type]
        t = PST[piece.piece_type]
        idx = chess.square_mirror(sq) if piece.color == chess.WHITE else sq
        s = v + t[idx]
        score += s if piece.color == chess.WHITE else -s
    return score if board.turn == chess.WHITE else -score


FILE_A = 0x0101010101010101
FILE_H = 0x8080808080808080

# passed-pawn masks, precomputed: squares ahead on this and adjacent files
_PASSED = {}
for _c in (chess.WHITE, chess.BLACK):
    for _sq in range(64):
        _f, _r = chess.square_file(_sq), chess.square_rank(_sq)
        m = 0
        for _ff in (_f - 1, _f, _f + 1):
            if 0 <= _ff <= 7:
                rng = range(_r + 1, 8) if _c == chess.WHITE else range(0, _r)
                for _rr in rng:
                    m |= 1 << chess.square(_ff, _rr)
        _PASSED[(_c, _sq)] = m


_SHIELD = {}
for _c in (chess.WHITE, chess.BLACK):
    for _sq in range(64):
        _f, _r = chess.square_file(_sq), chess.square_rank(_sq)
        m = 0
        rr = _r + 1 if _c == chess.WHITE else _r - 1
        if 0 <= rr <= 7:
            for _ff in (_f - 1, _f, _f + 1):
                if 0 <= _ff <= 7:
                    m |= 1 << chess.square(_ff, rr)
        _SHIELD[(_c, _sq)] = m


def pst_eval_v2(board):
    """PST evaluation plus cheap positional terms (bishop pair, doubled/isolated/passed pawns,
    rook on an open file, king pawn shield). Centipawns, side to move POV. Bitboard-based."""
    score = 0
    pm = board.piece_map()
    for sq, piece in pm.items():
        v = VAL[piece.piece_type]
        t = PST[piece.piece_type]
        idx = chess.square_mirror(sq) if piece.color == chess.WHITE else sq
        sc = v + t[idx]
        score += sc if piece.color == chess.WHITE else -sc
    for color, sign in ((chess.WHITE, 1), (chess.BLACK, -1)):
        own = int(board.pieces(chess.PAWN, color))
        enemy = int(board.pieces(chess.PAWN, not color))
        if len(board.pieces(chess.BISHOP, color)) >= 2:
            score += sign * 30
        for f in range(8):
            fm = (own >> f) & FILE_A
            n = fm.bit_count()
            if n > 1:
                score -= sign * 15 * (n - 1)
            if n:
                left = (own >> (f - 1)) & FILE_A if f > 0 else 0
                right = (own >> (f + 1)) & FILE_A if f < 7 else 0
                if not left and not right:
                    score -= sign * 12
        bb = own
        while bb:
            lsb = bb & -bb
            sq = lsb.bit_length() - 1
            bb ^= lsb
            if not (enemy & _PASSED[(color, sq)]):
                r = chess.square_rank(sq)
                score += sign * (10 + 6 * (r if color == chess.WHITE else 7 - r))
        rbb = int(board.pieces(chess.ROOK, color))
        while rbb:
            lsb = rbb & -rbb
            sq = lsb.bit_length() - 1
            rbb ^= lsb
            if not (own >> chess.square_file(sq)) & FILE_A:
                score += sign * 15
        ksq = board.king(color)
        if ksq is not None:
            score += sign * 8 * ((int(board.pieces(chess.PAWN, color)) & _SHIELD[(color, ksq)]).bit_count())
    return score if board.turn == chess.WHITE else -score


class StopSearch(Exception):
    pass


class ABEngine:
    """Negamax alpha-beta with quiescence; optional net value blended at the leaves."""

    def __init__(self, depth=3, net=None, net_weight=0.0, qdepth=4, max_q=12, eval_fn="v1",
                 policy_net=None, use_tt=True, rep_aware=True):
        self.rep_aware = rep_aware
        self.use_tt = use_tt
        self.policy_net = policy_net
        self.eval_fn = eval_fn
        self.depth = depth
        self.net = net
        self.net_weight = net_weight
        self.qdepth = qdepth
        self.max_q = max_q
        self.nodes = 0
        self._buf = None
        self.killers = [() for _ in range(64)]
        self.deadline = None
        self.tt = {}
        self.tt_max = 150000

    # ---- evaluation ----
    def leaf_eval(self, board):
        if self.eval_fn == "pesto3":
            import pesto3
            e = pesto3.pesto3_eval(board)
        elif self.eval_fn == "pesto":
            import pesto
            e = pesto.pesto_eval(board)
        elif self.eval_fn == "v2":
            e = pst_eval_v2(board)
        else:
            e = pst_eval(board)
        if self.net is not None and self.net_weight > 0:
            import nnet, numpy as np
            v = float(self.net.value(nnet.encode_board(board)[None, :])[0])
            e = (1.0 - self.net_weight) * e + self.net_weight * (v * NET_CP)
        return e

    # ---- move ordering ----
    def order(self, board, moves, ply=0):
        killers = self.killers[ply] if ply < len(self.killers) else ()
        def key(m):
            if board.is_capture(m):
                victim = board.piece_at(m.to_square)
                attacker = board.piece_at(m.from_square)
                vv = VAL[victim.piece_type] if victim else VAL[chess.PAWN]
                av = VAL[attacker.piece_type] if attacker else 0
                return -10000 + vv * 10 - av
            if m.promotion:
                return -9000
            if m in killers:
                return -8000
            return 0
        return sorted(moves, key=key)

    def qsearch(self, board, alpha, beta, qdepth):
        self.nodes += 1
        stand = self.leaf_eval(board)
        if stand >= beta:
            return beta
        if stand > alpha:
            alpha = stand
        if qdepth <= 0:
            return alpha
        caps = [m for m in board.generate_pseudo_legal_moves()
                if m.promotion or board.is_capture(m)]
        caps = [m for m in caps if board.is_legal(m)]
        if not caps:
            return alpha
        # delta pruning: a capture that cannot lift the score past alpha is not worth a node
        caps = [m for m in caps if VAL[(board.piece_at(m.to_square).piece_type if board.piece_at(m.to_square) else chess.PAWN)] + 200 + stand >= alpha]
        if not caps:
            return alpha
        caps = self.order(board, caps)[: self.max_q]
        for m in caps:
            board.push(m)
            try:
                score = -self.qsearch(board, -beta, -alpha, qdepth - 1)
            finally:
                board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def negamax(self, board, depth, alpha, beta, ply=0):
        self.nodes += 1
        if self.rep_aware and ply > 0 and board.is_repetition(2):
            return 0
        key = board._transposition_key() if self.use_tt else None
        hit = self.tt.get(key) if self.use_tt else None
        if hit is not None and hit[0] >= depth and ply > 0:
            hdepth, hscore, hflag, _hmove = hit
            if hflag == 0:
                return hscore
            if hflag == 1 and hscore >= beta:
                return hscore
            if hflag == 2 and hscore <= alpha:
                return hscore
        if self.deadline is not None and (self.nodes & 511) == 0:
            import time as _t
            if _t.time() > self.deadline:
                raise StopSearch()
        moves = list(board.generate_pseudo_legal_moves())
        if not moves:
            return (-MATE + ply) if board.is_check() else 0
        if depth <= 0:
            return self.qsearch(board, alpha, beta, self.qdepth)
        alpha_orig = alpha
        in_check = board.is_check()
        # null-move pruning: if passing still beats beta, the position is good enough
        if (depth >= 3 and not in_check and beta < MATE - 100 and ply > 0):
            board.push(chess.Move.null())
            try:
                v = -self.negamax(board, depth - 3, -beta, -beta + 1, ply + 1)
            finally:
                board.pop()
            if v >= beta:
                return beta
        moves = self.order(board, moves, ply)
        best = -MATE - 1
        first = True
        legal = 0
        for m in moves:
            board.push(m)
            try:
                if board.was_into_check():
                    continue
                legal += 1
                if first:
                    score = -self.negamax(board, depth - 1, -beta, -alpha, ply + 1)
                    first = False
                else:
                    score = -self.negamax(board, depth - 1, -alpha - 1, -alpha, ply + 1)
                    if alpha < score < beta:
                        score = -self.negamax(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if alpha >= beta:
                if not board.is_capture(m) and ply < len(self.killers):
                    k = self.killers[ply]
                    if m not in k:
                        self.killers[ply] = (m, k[0] if k else None)
                break
        if legal == 0:
            return (-MATE + ply) if board.is_check() else 0
        return best

    def best_move_timed(self, board, budget_s=0.1, max_depth=8):
        """Iterative deepening inside a wall-clock budget: the app's thinking levels map to it."""
        import time
        t0 = time.time()
        self.killers = [() for _ in range(64)]
        best, bestv, reached = None, 0, 0
        for d in range(1, max_depth + 1):
            self.depth = d
            self.deadline = t0 + budget_s
            try:
                mv, v = self.best_move(board)
            except StopSearch:
                break
            if mv is not None:
                best, bestv, reached = mv, v, d
            if time.time() > t0 + budget_s * 0.6:
                break
        self.deadline = None
        self.last_depth = reached
        return best, bestv

    def root_order(self, board):
        """Root move ordering: the learned policy first (one forward per move, cheap),
        captures next, then everything else."""
        moves = list(board.legal_moves)
        ordered = self.order(board, moves)
        if self.policy_net is None:
            return ordered
        import nnet
        import numpy as np
        logits = self.policy_net.policy_logits(nnet.encode_board(board)[None, :])[0]
        rank = {nnet.move_index(m): float(logits[nnet.move_index(m)]) for m in moves}
        # captures keep their priority; the policy orders the quiet moves
        caps = [m for m in ordered if board.is_capture(m) or m.promotion]
        quiets = sorted([m for m in ordered if not (board.is_capture(m) or m.promotion)],
                        key=lambda m: -rank.get(nnet.move_index(m), -1e9))
        return caps + quiets

    def best_move(self, board):
        self.nodes = 0
        self.tt = {}
        best, bestv = None, -MATE - 1
        alpha, beta = -MATE - 1, MATE + 1
        for m in self.root_order(board):
            board.push(m)
            try:
                v = -self.negamax(board, self.depth - 1, -beta, -alpha, 1)
            finally:
                board.pop()
            if v > bestv:
                bestv, best = v, m
            if v > alpha:
                alpha = v
        return best, bestv
