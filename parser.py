import chess


def try_parse(board: chess.Board, text: str) -> tuple[chess.Move | None, str]:
    try:
        move = board.parse_san(text)
        return (move, "ok")
    except chess.InvalidMoveError:
        return (None, "unparseable")
    except chess.IllegalMoveError:
        return (None, "illegal")
    except chess.AmbiguousMoveError:
        return (None, "ambiguous")


def try_parse2(board: chess.Board, text: str) -> tuple[chess.Move | None, str]:
    try:
        move = board.parse_san(text)
        return (move, "ok")
    except ValueError:
        return (None, "other")
    except chess.InvalidMoveError:
        return (None, "other")
    except chess.IllegalMoveError:
        return (None, "other")
    except chess.AmbiguousMoveError:
        return (None, "other")
        return (None, "other")


if __name__ == "__main__":
    board = chess.Board()
    move, status = try_parse(board, "e4")
    print(move, status)
    move, status = try_parse2(board, "Nf6")
    print(move, status)
