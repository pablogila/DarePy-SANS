"""Run a GUI-launched script with console input requests forwarded to its parent.

Only the GUI uses this wrapper. Running caller scripts directly is unchanged.
"""
import builtins
import json
import os
import runpy
import sys

INPUT_PREFIX = "DAREPY_GUI_INPUT="


def gui_input(prompt=""):
    print("\n" + INPUT_PREFIX + json.dumps(str(prompt)), flush=True)
    answer = sys.stdin.readline()
    if answer == "":
        raise EOFError("The GUI input connection was closed")
    return answer.rstrip("\r\n")


def main():
    script, *arguments = sys.argv[1:]
    sys.argv = [script, *arguments]
    os.environ["DAREPY_GUI_RUNNER"] = "1"
    builtins.input = gui_input
    runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
