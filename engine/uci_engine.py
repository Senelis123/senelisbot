#!/usr/bin/env python3
"""UCI wrapper around our alpha-beta engine, so lichess-bot (or any GUI) can play it.

Protocol: standard UCI. Search is iterative deepening inside a per-move time budget derived from
the clock we are given. Evaluation: PeSTO tables + standard quiescence (the shipping config).
"""
import sys
import chess
import abengine

NAME = "SenelisEngine 0.1"
AUTHOR = "Senelis123"


def log(*a):
    pass


class UCI:
    def __init__(self):
        self.engine = abengine.ABEngine(depth=4, eval_fn="pesto", qdepth=4, max_q=10, use_tt=False)
        self.board = chess.Board()
        self.budget = 0.5

    def go(self, params):
        # budget: prefer movetime, else a fraction of the remaining clock
        budget = None
        if "movetime" in params:
            budget = int(params["movetime"]) / 1000.0
        else:
            times = [int(params[k]) / 1000.0 for k in ("wtime", "btime") if k in params]
            if times:
                left = min(times)
                inc = int(params.get("winc", params.get("binc", 0))) / 1000.0
                # bullet-safe: a small share of what is left plus most of the increment,
                # capped so a single move can never eat the clock
                # A longer game gets a bigger per-move cap. In this engine depth is worth more
                # than anything else (it reaches only ~3 plies in a middlegame at 1.5s), so at
                # 180s+ it may spend up to 3s a move; the left/50 and left*0.08 terms still
                # shrink the budget as the clock drops, so it cannot flag.
                base = max(times)
                cap = 1.5 if base < 120 else 3.0
                budget = max(0.03, min(left / 50.0 + inc * 0.5, left * 0.08, cap))
        # A search that raises must never kill the game: the bot is unattended for hours, so
        # fall back to a legal move and say so on stderr.
        mv = None
        try:
            if "depth" in params:
                self.engine.depth = int(params["depth"])
                mv, _ = self.engine.best_move(self.board)
            else:
                budget = budget if budget else 0.5
                mv, _ = self.engine.best_move_timed(self.board, budget_s=budget)
        except Exception as exc:
            import traceback
            traceback.print_exc(file=sys.stderr)
            sys.stderr.write(f"search failed, playing a legal move: {exc}\n")
            sys.stderr.flush()
            mv = None
        if mv is None or mv not in self.board.legal_moves:
            mv = next(iter(self.board.legal_moves), None)
        sys.stdout.write(f"bestmove {mv.uci() if mv else '0000'}\n")
        sys.stdout.flush()

    def loop(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            cmd = parts[0]
            if cmd == "uci":
                print(f"id name {NAME}", flush=True)
                print(f"id author {AUTHOR}", flush=True)
                print("uciok", flush=True)
            elif cmd == "isready":
                print("readyok", flush=True)
            elif cmd == "ucinewgame":
                self.board = chess.Board()
                self.engine.tt = {}
            elif cmd == "position":
                rest = parts[1:]
                if rest and rest[0] == "startpos":
                    self.board = chess.Board()
                    rest = rest[2:] if len(rest) > 1 and rest[1] == "moves" else []
                elif rest and rest[0] == "fen":
                    idx = rest.index("moves") if "moves" in rest else len(rest)
                    self.board = chess.Board(" ".join(rest[1:idx]))
                    rest = rest[idx + 1:] if idx < len(rest) else []
                else:
                    rest = []
                for u in rest:
                    try:
                        self.board.push_uci(u)
                    except Exception:
                        pass
            elif cmd == "go":
                params = {}
                i = 1
                while i < len(parts) - 1:
                    params[parts[i]] = parts[i + 1]
                    i += 2
                self.go(params)
            elif cmd == "quit":
                break


if __name__ == "__main__":
    UCI().loop()
