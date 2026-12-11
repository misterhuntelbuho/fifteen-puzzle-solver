"""15-puzzle optimal solver for make.fun bounty
u-kiencx-15-puzzle-speed-sprint-optimal-solvers-least-c9e282ea

Reads the boards from the single .in file in $MAKEFUN_INPUT_DIR (or /input),
writes one answer line per board to $MAKEFUN_OUTPUT_DIR/<id>.out (or /output).

Answer per board: the canonical shortest move sequence (first in the order
D, L, R, U among all shortest sequences), an empty line if already solved,
or "unsolvable".

Method: IDA* with Manhattan distance + linear conflicts, both maintained
incrementally. Moves are tried in D, L, R, U order and the search stops at
the first solution at the optimal bound, which yields the canonical sequence.
Solvability is decided by permutation parity (inversions + blank row).
"""

import os
import sys

# Goal positions: tile t belongs at index t-1. MD[t*16+p] = Manhattan distance.
MD = [0] * 256
for _t in range(1, 16):
    _g = _t - 1
    _gr, _gc = _g >> 2, _g & 3
    for _p in range(16):
        MD[_t * 16 + _p] = abs((_p >> 2) - _gr) + abs((_p & 3) - _gc)

ROW = [p >> 2 for p in range(16)]
COL = [p & 3 for p in range(16)]

# Moves per blank position, in canonical order D, L, R, U.
# Each entry: (new_blank, letter, reverse_letter, rows_affected, cols_affected)
MOVES = []
for _p in range(16):
    _r, _c = _p >> 2, _p & 3
    _m = []
    if _r < 3:  # blank moves Down
        _nb = _p + 4
        _m.append((_nb, 'D', 'U', (_r, _r + 1), (_c,)))
    if _c > 0:  # blank moves Left
        _nb = _p - 1
        _m.append((_nb, 'L', 'R', (_r,), (_c - 1, _c)))
    if _c < 3:  # blank moves Right
        _nb = _p + 1
        _m.append((_nb, 'R', 'L', (_r,), (_c, _c + 1)))
    if _r > 0:  # blank moves Up
        _nb = _p - 4
        _m.append((_nb, 'U', 'D', (_r - 1, _r), (_c,)))
    MOVES.append(tuple(_m))

# Goal tiles per row / column (ascending = goal order along the line).
ROW_GOAL = [frozenset(range(4 * r + 1, min(4 * r + 5, 16))) for r in range(4)]
COL_GOAL = [frozenset({c + 1, c + 5, c + 9, c + 13} - {16}) for c in range(4)]

_row_lc_cache = [-1] * 65536
_col_lc_cache = [-1] * 65536


def _line_lc(pack, goal, cache):
    """Conflicting pairs in one packed line (4 nibbles)."""
    v = cache[pack]
    if v >= 0:
        return v
    a = pack & 15
    b = (pack >> 4) & 15
    c = (pack >> 8) & 15
    d = (pack >> 12) & 15
    # subsequence of tiles that belong to this line, in line order
    s0 = a if a in goal else -1
    s1 = b if b in goal else -1
    s2 = c if c in goal else -1
    s3 = d if d in goal else -1
    n = 0
    if s0 >= 0:
        if s1 >= 0 and s1 < s0:
            n += 1
        if s2 >= 0 and s2 < s0:
            n += 1
        if s3 >= 0 and s3 < s0:
            n += 1
    if s1 >= 0:
        if s2 >= 0 and s2 < s1:
            n += 1
        if s3 >= 0 and s3 < s1:
            n += 1
    if s2 >= 0 and s3 >= 0 and s3 < s2:
        n += 1
    cache[pack] = n
    return n


def _pack_row(b, r):
    i = r * 4
    return b[i] | (b[i + 1] << 4) | (b[i + 2] << 8) | (b[i + 3] << 12)


def _pack_col(b, c):
    return b[c] | (b[c + 4] << 4) | (b[c + 8] << 8) | (b[c + 12] << 12)


def _total_lc(b):
    s = 0
    for r in range(4):
        s += _line_lc(_pack_row(b, r), ROW_GOAL[r], _row_lc_cache)
    for c in range(4):
        s += _line_lc(_pack_col(b, c), COL_GOAL[c], _col_lc_cache)
    return s


def _solvable(b):
    inv = 0
    for i in range(16):
        bi = b[i]
        if bi:
            for j in range(i + 1, 16):
                bj = b[j]
                if bj and bj < bi:
                    inv += 1
    blank_row_from_bottom = 3 - (b.index(0) >> 2)  # 0-based from bottom
    # solvable iff (inversions + blank row from bottom, 0-based) is even
    return ((inv + blank_row_from_bottom) & 1) == 0


def solve_board(board):
    """board: list of 16 ints. Returns move string, '' if solved, None if unsolvable."""
    b = list(board)
    if not _solvable(b):
        return None
    z = b.index(0)
    md = 0
    for p in range(16):
        t = b[p]
        if t:
            md += MD[t * 16 + p]
    if md == 0:
        return ''
    lc = _total_lc(b)
    path = []
    sys.setrecursionlimit(10000)
    # Locals bound once for the hot loop.
    _lc = _line_lc
    _pr = _pack_row
    _pc = _pack_col
    _rlc = _row_lc_cache
    _clc = _col_lc_cache
    _rg = ROW_GOAL
    _cg = COL_GOAL
    _mdt = MD
    _moves = MOVES

    # Iterative-deepening DFS. Returns -1 when solved, else the minimum
    # f-value that exceeded the bound.
    def dfs(g, bound, z, md, lc, prev_rev):
        f = g + md + (lc << 1)
        if f > bound:
            return f
        if md == 0:
            return -1
        best = 1 << 30
        for nb, letter, rev, rows, cols in _moves[z]:
            if letter == prev_rev:
                continue
            t = b[nb]
            # old LC contributions of the affected lines
            old = 0
            for r in rows:
                old += _lc(_pr(b, r), _rg[r], _rlc)
            for c in cols:
                old += _lc(_pc(b, c), _cg[c], _clc)
            # apply the swap (blank z <-> tile at nb)
            b[z] = t
            b[nb] = 0
            md2 = md + _mdt[t * 16 + z] - _mdt[t * 16 + nb]
            new = 0
            for r in rows:
                new += _lc(_pr(b, r), _rg[r], _rlc)
            for c in cols:
                new += _lc(_pc(b, c), _cg[c], _clc)
            path.append(letter)
            r = dfs(g + 1, bound, nb, md2, lc - old + new, rev)
            if r == -1:
                return -1
            if r < best:
                best = r
            path.pop()
            b[nb] = t
            b[z] = 0
        return best

    bound = md + (lc << 1)
    while True:
        r = dfs(0, bound, z, md, lc, '')
        if r == -1:
            return ''.join(path)
        bound = r


def main():
    in_dir = os.environ.get('MAKEFUN_INPUT_DIR', '/input')
    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR', '/output')
    if len(sys.argv) >= 3:
        in_path, out_path = sys.argv[1], sys.argv[2]
    else:
        names = [n for n in os.listdir(in_dir) if n.endswith('.in')]
        names.sort()
        in_path = os.path.join(in_dir, names[0])
        stem = names[0][:-3]
        out_path = os.path.join(out_dir, stem + '.out')
    with open(in_path, 'r') as fh:
        nums = list(map(int, fh.read().split()))
    t = nums[0]
    boards = []
    idx = 1
    for _ in range(t):
        boards.append(tuple(nums[idx:idx + 16]))
        idx += 16
    cache = {}
    out_lines = []
    for bd in boards:
        ans = cache.get(bd)
        if ans is None:
            ans = solve_board(bd)
            cache[bd] = ans
        out_lines.append('' if ans == '' else (ans if ans is not None else 'unsolvable'))
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    with open(out_path, 'w') as fh:
        fh.write('\n'.join(out_lines))
        if out_lines:
            fh.write('\n')


if __name__ == '__main__':
    main()
