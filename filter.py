#!/usr/bin/env python3
"""
Stream-filter a Lichess PGN dump into moves-only text, one game per line.

Usage (streams straight from the web, nothing big hits disk):
  curl -sL https://database.lichess.org/standard/lichess_db_standard_rated_2026-10.pgn.zst \
    | zstd -dc --long=31 \
    | python3 filter.py --out train.txt --val-out val.txt --max-games 3000000

Output line format:
  [2150 2080 1-0] 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 ...
  (white elo, black elo, result, then moves in SAN)

Notes:
  - Header filtering is regex/bytes only (no python-chess), so it runs at
    roughly disk/decompression speed.
  - Stops as soon as --max-games is reached; curl/zstd get SIGPIPE and exit.
"""

import argparse
import re
import sys
import time

HEADER_RE = re.compile(rb'^\[(\w+) "(.*)"\]\s*$')
COMMENT_RE = re.compile(rb"\{[^}]*\}")
MOVENUM_RE = re.compile(rb"^\d+\.+$")
RESULTS = {b"1-0", b"0-1", b"1/2-1/2", b"*"}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True, help="training output file")
    p.add_argument("--val-out", default=None, help="optional validation output file")
    p.add_argument(
        "--val-every",
        type=int,
        default=300,
        help="send every Nth kept game to val (default 300 -> ~10k val per 3M)",
    )
    p.add_argument(
        "--min-elo", type=int, default=1800, help="both players must be >= this"
    )
    p.add_argument(
        "--min-base",
        type=int,
        default=180,
        help="min base time in seconds (180 = drop bullet)",
    )
    p.add_argument("--min-plies", type=int, default=20, help="min half-moves")
    p.add_argument(
        "--max-games",
        type=int,
        default=0,
        help="stop after keeping N games (0 = no limit)",
    )
    p.add_argument(
        "--no-prefix", action="store_true", help="omit the [elo elo result] prefix"
    )
    p.add_argument(
        "--report-every",
        type=int,
        default=500_000,
        help="progress interval (games scanned)",
    )
    return p.parse_args()


def headers_ok(h, args):
    # Only standard games starting from the normal position
    if h.get(b"Variant", b"Standard") != b"Standard" or b"FEN" in h:
        return False
    # Finished normally (drops time forfeits, abandons, rules infractions)
    if h.get(b"Termination") != b"Normal":
        return False
    if h.get(b"Result") not in (b"1-0", b"0-1", b"1/2-1/2"):
        return False
    try:
        if int(h[b"WhiteElo"]) < args.min_elo or int(h[b"BlackElo"]) < args.min_elo:
            return False
    except (KeyError, ValueError):  # missing or "?"
        return False
    tc = h.get(b"TimeControl", b"-")
    if tc != b"-":  # "-" = correspondence; keep it
        try:
            if int(tc.split(b"+")[0]) < args.min_base:
                return False
        except ValueError:
            return False
    return True


def clean_moves(movetext):
    """Strip comments/clock/eval, move numbers, annotations, result -> list of SAN moves."""
    s = COMMENT_RE.sub(b" ", movetext)
    moves = []
    for tok in s.split():
        if tok in RESULTS or MOVENUM_RE.match(tok) or tok.startswith(b"$"):
            continue
        # tokens like "12.Nf3" (no space after number) -- split off the number
        if tok[:1].isdigit() and b"." in tok:
            tok = tok.rsplit(b".", 1)[1]
            if not tok:
                continue
        tok = tok.rstrip(b"?!")
        if tok:
            moves.append(tok)
    return moves


def format_game(h, moves, prefix):
    parts = []
    for i, m in enumerate(moves):
        if i % 2 == 0:
            parts.append(b"%d.%s" % (i // 2 + 1, m))
        else:
            parts.append(m)
    line = b" ".join(parts)
    if prefix:
        line = b"[%s %s %s] " % (h[b"WhiteElo"], h[b"BlackElo"], h[b"Result"]) + line
    return line + b"\n"


def main():
    args = parse_args()
    out = open(args.out, "wb", buffering=1 << 20)
    val = open(args.val_out, "wb", buffering=1 << 20) if args.val_out else None

    scanned = kept = 0
    t0 = time.time()
    headers = {}
    movetext = []
    in_moves = False

    def finish_game():
        nonlocal scanned, kept
        scanned += 1
        if headers_ok(headers, args):
            moves = clean_moves(b" ".join(movetext))
            if len(moves) >= args.min_plies:
                kept += 1
                line = format_game(headers, moves, not args.no_prefix)
                if val is not None and kept % args.val_every == 0:
                    val.write(line)
                else:
                    out.write(line)
        if scanned % args.report_every == 0:
            dt = time.time() - t0
            print(
                f"scanned {scanned:,}  kept {kept:,}  ({kept / scanned:.1%})  "
                f"{scanned / dt:,.0f} games/s",
                file=sys.stderr,
                flush=True,
            )

    stdin = sys.stdin.buffer
    try:
        for line in stdin:
            if line.startswith(b"["):
                if in_moves:  # new game started without a trailing blank line
                    finish_game()
                    headers, movetext, in_moves = {}, [], False
                    if args.max_games and kept >= args.max_games:
                        break
                m = HEADER_RE.match(line)
                if m:
                    headers[m.group(1)] = m.group(2)
            elif line.strip() == b"":
                if in_moves:
                    finish_game()
                    headers, movetext, in_moves = {}, [], False
                    if args.max_games and kept >= args.max_games:
                        break
            else:
                in_moves = True
                movetext.append(line.strip())
        else:
            if in_moves:
                finish_game()
    except BrokenPipeError:
        pass
    finally:
        out.close()
        if val:
            val.close()
        dt = time.time() - t0
        rate = kept / scanned if scanned else 0
        print(
            f"DONE  scanned {scanned:,}  kept {kept:,}  ({rate:.1%})  in {dt / 60:.1f} min",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
