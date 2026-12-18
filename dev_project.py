"""Compatibility entry point for the active DevMode project."""
from tools.dev_project import main
import sys

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv)>1 else "source")
