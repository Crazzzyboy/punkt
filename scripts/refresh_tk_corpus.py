#!/usr/bin/env python3
"""Refresh a pinned TK RF snapshot from fixed public sources; never uploads contracts."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.tk_corpus import DEFAULT_PATH, corpus_status, load_corpus, refresh_corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_PATH)
    parser.add_argument('--status', action='store_true', help='Read the installed snapshot without network access')
    parser.add_argument('--as-of', help='Assessment date YYYY-MM-DD; default Europe/Moscow today')
    arguments = parser.parse_args()
    try:
        corpus = load_corpus(arguments.output) if arguments.status else refresh_corpus(arguments.output, as_of=arguments.as_of)
        print(json.dumps(corpus_status(corpus, arguments.as_of), ensure_ascii=False, indent=2))
    except (ValueError, OSError):
        print('Не удалось проверить или обновить ТК РФ. Предыдущий снимок сохранён.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
