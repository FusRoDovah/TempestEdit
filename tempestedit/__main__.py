import sys
from pathlib import Path

if not __package__:  # started as a file, which is what Explorer does
    sys.path[0] = str(Path(__file__).resolve().parent.parent)

from tempestedit.start import main  # noqa: E402

if __name__ == "__main__":
    main()
