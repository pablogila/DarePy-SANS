"""Compare proposed configuration values and confirm in GUI or console."""
import json
import os
from pprint import pformat
import sys


def confirm_changes(title, distance, changes):
    sections = [f"Detector distance: {distance:g} m"]
    for label, current, proposed in changes:
        sections.append(f"{label}\nCurrent: {pformat(current, width=65)}\nProposed: {pformat(proposed, width=65)}")
    message = "\n\n".join(sections) + "\n\nSave these changes to the configuration?"
    if os.environ.get('DAREPY_GUI_RUNNER') == '1':
        payload = json.dumps({'title': title, 'message': message})
        print("\nDAREPY_GUI_CONFIRM=" + payload, flush=True)
        return sys.stdin.readline().strip().lower() in ('y', 'yes')
    print(message)
    while True:
        answer = input("Save changes? (y/n): ").strip().lower()
        if answer in ('y', 'yes', 'n', 'no'):
            return answer in ('y', 'yes')
        print("Please answer y or n.")
