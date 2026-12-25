# Urheber: Tristan Glas, © 2026
"""Einstieg des fertigen Programms."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from myzel.__main__ import main
    sys.exit(main())
